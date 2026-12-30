"""Retrieve bounded evidence and link citations in free-form research answers."""
from concurrent.futures import ThreadPoolExecutor
import logging
import re
from urllib.parse import quote

import requests

from .research_sources import (
    CROSSREF_API, WIKIPEDIA_API, DOI_PATTERN, SOURCE_LIMIT, SourceProviderError,
    clean_text, get_json, search_query, relevant_sources,
)

logger = logging.getLogger(__name__)
ANSWER_DISCLAIMER = (
    "AI-generated research answer. Numbered citations link to retrieved excerpts, not a full-text "
    "review or independent fact-check. Uncited information is model knowledge; verify important claims."
)
CITATION_MARKER = re.compile(r"\[\[source:(\d{1,3})\]\]")


def wikipedia_evidence(topic):
    """Search and retrieve the introductory extract in one bounded MediaWiki call."""
    response = get_json(WIKIPEDIA_API, {
        "action": "query", "generator": "search", "gsrsearch": topic,
        "gsrnamespace": 0, "gsrlimit": SOURCE_LIMIT,
        "prop": "extracts", "exintro": 1, "explaintext": 1,
        "exchars": 1200, "exlimit": SOURCE_LIMIT, "format": "json", "formatversion": 2,
    })
    query = response.get("query")
    records = query.get("pages", []) if isinstance(query, dict) else []
    if not isinstance(records, list):
        raise SourceProviderError("Invalid Wikipedia extracts response")
    sources, seen = [], set()
    for item in sorted(
        (r for r in records if isinstance(r, dict)),
        key=lambda r: r.get("index") if type(r.get("index")) is int else 999,
    )[:SOURCE_LIMIT]:
        title = clean_text(item.get("title"), 300)
        page_id = item.get("pageid")
        if not title or type(page_id) is not int or page_id <= 0 or page_id in seen:
            continue
        seen.add(page_id)
        evidence = clean_text(item.get("extract"), 1600)
        sources.append({
            "title": title, "url": f"https://en.wikipedia.org/?curid={page_id}",
            "provider": "Wikipedia", "kind": "Encyclopedia introduction",
            "description": "Background encyclopedia article.",
            "evidence": evidence,
        })
    return sources


def crossref_evidence(topic):
    """Retrieve actual abstracts when deposited, otherwise only a reading-list record."""
    response = get_json(CROSSREF_API, {
        "query.bibliographic": topic, "rows": SOURCE_LIMIT,
        "select": "DOI,title,published,container-title,type,abstract",
    })
    message = response.get("message")
    records = message.get("items") if isinstance(message, dict) else None
    if not isinstance(records, list):
        raise SourceProviderError("Invalid Crossref response")
    sources, seen = [], set()
    for item in records[:SOURCE_LIMIT]:
        if not isinstance(item, dict):
            continue
        titles = item.get("title")
        title = clean_text(titles[0], 300) if isinstance(titles, list) and titles else ""
        doi = item.get("DOI")
        if not title or not isinstance(doi, str) or len(doi) > 500 or not DOI_PATTERN.fullmatch(doi) or doi.casefold() in seen:
            continue
        seen.add(doi.casefold())
        containers = item.get("container-title")
        container = clean_text(containers[0], 160) if isinstance(containers, list) and containers else ""
        published = item.get("published")
        date_parts = published.get("date-parts") if isinstance(published, dict) else None
        first_date = date_parts[0] if isinstance(date_parts, list) and date_parts else None
        year = first_date[0] if isinstance(first_date, list) and first_date else None
        year = str(year) if type(year) is int and 1000 <= year <= 9999 else ""
        work_type = clean_text(item.get("type"), 50).replace("-", " ")
        evidence = clean_text(item.get("abstract"), 1600)
        sources.append({
            "title": title, "url": f"https://doi.org/{quote(doi, safe='/')}",
            "provider": "Crossref", "kind": "Scholarly abstract" if evidence else "Scholarly metadata",
            "description": " · ".join(part for part in (container, year, work_type) if part) or "Crossref publication record.",
            "evidence": evidence,
        })
    return sources


def collect_evidence(topic):
    """Resolve both fixed providers concurrently. Never fetch model/user-supplied URLs."""
    query = search_query(topic)
    sources, warnings = [], []
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [(name, pool.submit(fn, query)) for name, fn in (
            ("Wikipedia", wikipedia_evidence), ("Crossref", crossref_evidence),
        )]
        for name, job in jobs:
            try:
                sources.extend(job.result())
            except (requests.RequestException, ValueError, SourceProviderError) as exc:
                logger.warning("Research evidence provider %s failed (%s)", name, type(exc).__name__)
                warnings.append(f"{name} evidence retrieval was temporarily unavailable.")
    sources = [{"id": index + 1, **source} for index, source in enumerate(relevant_sources(sources, query))]
    return sources, warnings


def model_evidence(sources):
    """Only send actual excerpts, never pretend that publication metadata supports facts."""
    return [
        {"id": source["id"], "title": source["title"], "kind": source["kind"], "context": source["description"], "excerpt": source["evidence"]}
        for source in sources if len(source.get("evidence", "")) >= 50
    ][:8]


def public_sources(sources):
    """Expose real links and provenance, not raw potentially copyrighted abstracts."""
    permitted = {item["id"] for item in model_evidence(sources)}
    return [
        {**{key: source[key] for key in ("id", "title", "url", "provider", "kind", "description")},
         "evidence_available": source["id"] in permitted}
        for source in sources
    ]


def format_answer(raw, sources):
    """Keep the model's free-form answer; resolve only explicit known source markers."""
    if not isinstance(raw, str) or not raw.strip():
        return "", []
    # Evidence IDs are generated by our retrieval code, not by the model.
    available = {source["id"]: source for source in public_sources(sources) if source["evidence_available"]}
    cited = {}

    def link(match):
        source_id = int(match.group(1))
        source = available.get(source_id)
        if not source:
            return ""
        cited[source_id] = source
        return f"[{source_id}](<{source['url']}>)"

    # A bad citation can never discard the surrounding answer.
    content = CITATION_MARKER.sub(link, raw).strip()
    return content, list(cited.values())
