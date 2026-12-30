"""Bounded search of real metadata. We do not retrieve or verify article claims."""

import html
import json
import logging
import re
import time
from urllib.parse import quote

import requests
from django.utils.html import strip_tags

logger = logging.getLogger(__name__)
WIKIPEDIA_API = "https://en.wikipedia.org/w/api.php"
CROSSREF_API = "https://api.crossref.org/works"
SOURCE_LIMIT = 5
MAX_RESPONSE_BYTES = 512 * 1024
SOURCE_DISCLAIMER = (
    "Search metadata is retrieved from Wikipedia and Crossref. These are links to real "
    "records, not verified claims or a quality assessment. Read the original material, "
    "check its relevance and reliability, and verify facts before citing. A DOI does not guarantee peer review."
)

USER_AGENT = "FolioResearchDesk/1.0 (https://github.com/niishaparashar/folio)"
DOI_PATTERN = re.compile(r"10\.\d{4,9}/[^\s\x00-\x1f\x7f]+", re.IGNORECASE)


class SourceProviderError(Exception):
    pass


def clean_text(value, max_length):
    if not isinstance(value, str):
        return ""
    # Metadata may contain HTML/XML tags (e.g. italicized paper titles). Never
    # return provider markup. Do not accept URLs from arbitrary provider fields.
    return " ".join(strip_tags(html.unescape(value)).split())[:max_length]


def get_json(url, params):
    # URLs are fixed provider constants, not user input. Do not follow redirects.
    if url not in (WIKIPEDIA_API, CROSSREF_API):
        raise SourceProviderError("Unexpected provider")
    started = time.monotonic()
    body = bytearray()
    with requests.get(
        url,
        params=params,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=(3, 4),
        allow_redirects=False,
        stream=True,
    ) as response:
        if response.status_code != 200:
            raise SourceProviderError("Provider unavailable")
        for chunk in response.iter_content(chunk_size=8192):
            if len(body) + len(chunk) > MAX_RESPONSE_BYTES or time.monotonic() - started > 7:
                raise SourceProviderError("Provider response exceeded limits")
            body.extend(chunk)
    payload = json.loads(body)
    if not isinstance(payload, dict):
        raise SourceProviderError("Invalid provider response")
    return payload


def wikipedia_sources(topic):
    # https://www.mediawiki.org/wiki/API:Search
    payload = get_json(WIKIPEDIA_API, {
        "action": "query",
        "list": "search",
        "srsearch": topic,
        "srnamespace": 0,
        "srlimit": SOURCE_LIMIT,
        "srprop": "wordcount",
        "format": "json",
        "formatversion": 2,
    })
    query = payload.get("query")
    data = query.get("search") if isinstance(query, dict) else None
    if not isinstance(data, list):
        raise SourceProviderError("Invalid Wikipedia response")
    sources = []
    seen = set()
    for item in data[:SOURCE_LIMIT]:
        if not isinstance(item, dict):
            continue
        title = clean_text(item.get("title"), 300)
        page_id = item.get("pageid")
        if not title or type(page_id) is not int or page_id <= 0 or page_id in seen:
            continue
        seen.add(page_id)
        sources.append({
            "title": title,
            "url": f"https://en.wikipedia.org/?curid={page_id}",
            "provider": "Wikipedia",
            "kind": "Background",
            "description": "Encyclopedia article. A starting point for further reading.",
        })
    return sources


def crossref_sources(topic):
    # https://www.crossref.org/documentation/retrieve-metadata/rest-api/
    payload = get_json(CROSSREF_API, {
        "query.bibliographic": topic,
        "rows": SOURCE_LIMIT,
        "select": "DOI,title,published,container-title,type",
    })
    message = payload.get("message")
    data = message.get("items") if isinstance(message, dict) else None
    if not isinstance(data, list):
        raise SourceProviderError("Invalid Crossref response")

    sources = []
    seen = set()
    for item in data[:SOURCE_LIMIT]:
        if not isinstance(item, dict):
            continue
        titles = item.get("title")
        title = clean_text(titles[0], 300) if isinstance(titles, list) and titles else ""
        doi = item.get("DOI")
        if (
            not title or not isinstance(doi, str) or len(doi) > 500
            or not DOI_PATTERN.fullmatch(doi) or doi.casefold() in seen
        ):
            continue
        seen.add(doi.casefold())
        containers = item.get("container-title")
        container = clean_text(containers[0], 160) if isinstance(containers, list) and containers else ""
        work_type = clean_text(item.get("type"), 50).replace("-", " ")
        published = item.get("published")
        date_parts = published.get("date-parts") if isinstance(published, dict) else None
        first_date = date_parts[0] if isinstance(date_parts, list) and date_parts else None
        year = first_date[0] if isinstance(first_date, list) and first_date else None
        year_text = str(year) if type(year) is int and 1000 <= year <= 9999 else ""
        description = " · ".join(part for part in (container, year_text, work_type) if part)
        sources.append({
            "title": title,
            "url": f"https://doi.org/{quote(doi, safe='/')}",
            "provider": "Crossref",
            "kind": "Scholarly metadata",
            "description": description or "Publication metadata deposited with Crossref.",
        })
    return sources


def search_sources(topic):
    sources = []
    warnings = []
    successful_providers = 0
    for name, provider in (("Wikipedia", wikipedia_sources), ("Crossref", crossref_sources)):
        try:
            sources.extend(provider(topic))
            successful_providers += 1
        except (requests.RequestException, ValueError, SourceProviderError) as exc:
            logger.warning("Research source provider %s failed (%s)", name, type(exc).__name__)
            warnings.append(f"{name} search is temporarily unavailable.")
    if successful_providers == 0:
        raise SourceProviderError("Source providers are unavailable")
    return {"topic": topic, "sources": sources, "warnings": warnings, "disclaimer": SOURCE_DISCLAIMER}
