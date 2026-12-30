"""Retrieve bounded evidence and turn it into an explicitly cited research brief."""
from concurrent.futures import ThreadPoolExecutor
import json
import logging
import re
from urllib.parse import quote

import requests

from .research_sources import (
    CROSSREF_API, WIKIPEDIA_API, DOI_PATTERN, SOURCE_LIMIT, SourceProviderError,
    clean_text, get_json,
)

logger = logging.getLogger(__name__)
BRIEF_DISCLAIMER = (
    "Citations link to retrieved Wikipedia introductions and available scholarly abstracts, "
    "not an independent fact-check or full-text literature review. Text marked as model "
    "knowledge is not supported by retrieved evidence. Verify important claims in original sources."
)
BRIEF_SCHEMA = {
    "type": "json_schema",
    "json_schema": {
        "name": "folio_research_answer",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "sections": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "paragraphs": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "text": {"type": "string"},
                                        "source_ids": {"type": "array", "items": {"type": "integer"}},
                                    },
                                    "required": ["text", "source_ids"],
                                    "additionalProperties": False,
                                },
                            },
                        },
                        "required": ["title", "paragraphs"],
                        "additionalProperties": False,
                    },
                },
            },
            "required": ["sections"],
            "additionalProperties": False,
        },
    },
}
STRICT_MODELS = {"openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b", "meta-models/muse-spark-open"}
UNTRUSTED_LINK = re.compile(r"https?://|www\.|doi\s*:|10\.\d{4,9}/|\[[^\]]*\]\([^)]*\)|\[\d+\]|<[^>]*>", re.I)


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
    sources, warnings = [], []
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [(name, pool.submit(fn, topic)) for name, fn in (
            ("Wikipedia", wikipedia_evidence), ("Crossref", crossref_evidence),
        )]
        for name, job in jobs:
            try:
                sources.extend(job.result())
            except (requests.RequestException, ValueError, SourceProviderError) as exc:
                logger.warning("Research evidence provider %s failed (%s)", name, type(exc).__name__)
                warnings.append(f"{name} evidence retrieval was temporarily unavailable.")
    sources = [{"id": index + 1, **source} for index, source in enumerate(sources)]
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


def normalize_brief(raw, allowed_ids):
    """Retain safe bounded prose with real evidence IDs; drop unsupported references."""
    payload = {}
    if isinstance(raw, str) and len(raw) <= 25_000:
        try:
            text = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw.strip(), flags=re.I)
            parsed = json.loads(text)
            if isinstance(parsed, dict):
                payload = parsed
        except (ValueError, TypeError):
            pass
    sections = []
    discarded = 0
    items = payload.get("sections")
    if not isinstance(items, list):
        return [], 0
    for section in items[:8]:
        if not isinstance(section, dict) or not isinstance(section.get("title"), str) or not isinstance(section.get("paragraphs"), list):
            discarded += 1
            continue
        title = " ".join(section["title"].split())
        if len(title) > 140 or UNTRUSTED_LINK.search(title):
            discarded += 1
            continue
        paragraphs = []
        for entry in section["paragraphs"][:8]:
            if not isinstance(entry, dict) or not isinstance(entry.get("text"), str) or not isinstance(entry.get("source_ids"), list):
                discarded += 1
                continue
            text = " ".join(entry["text"].split())
            declared_ids = entry["source_ids"]
            ids = list(dict.fromkeys(ref for ref in declared_ids if type(ref) is int and ref in allowed_ids))[:4]
            # Empty citations explicitly indicate unsourced model knowledge, not retrieved evidence.
            # Never silently turn a fabricated or metadata-only citation into a valid one.
            if not 3 <= len(text) <= 1500 or (declared_ids and not ids) or UNTRUSTED_LINK.search(text):
                discarded += 1
                continue
            paragraphs.append({"text": text, "source_ids": ids})
        if paragraphs:
            sections.append({"title": title, "paragraphs": paragraphs})
    if discarded:
        logger.info("Research brief normalization discarded %d unsupported paragraphs", discarded)
    return sections, discarded


def to_markdown(sections):
    return "\n\n".join(
        (f"### {section['title']}\n\n" if section["title"] else "") + "\n\n".join(
            p["text"] + (" " + " ".join(f"[{source}]" for source in p["source_ids"]) if p["source_ids"] else " (Model knowledge; not sourced.)")
            for p in section["paragraphs"]
        )
        for section in sections
    )
