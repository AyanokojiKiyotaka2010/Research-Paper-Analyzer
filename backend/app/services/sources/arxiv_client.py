"""
arXiv API client (Stage 2.1). Free, no API key required.
Docs: https://info.arxiv.org/help/api/user-manual.html
"""
import re
from dataclasses import dataclass

import feedparser
import httpx

from app.core.config import get_settings

settings = get_settings()

# New-style ids (2401.12345, 2401.12345v2) and old-style ids used by pre-2007
# papers (math/0211159, math.NT/0309302v1).
_ARXIV_ID_RE = re.compile(r"(\d{4}\.\d{4,5}(?:v\d+)?|[a-z\-]+(?:\.[A-Z]{2})?/\d{7}(?:v\d+)?)")


@dataclass
class ArxivMetadata:
    arxiv_id: str
    title: str
    authors: list[str]
    abstract: str
    published_year: int | None
    primary_category: str | None
    pdf_url: str


def extract_arxiv_id(raw: str) -> str:
    """
    Accepts a bare id ('2401.12345'), a versioned id ('2401.12345v2'),
    or a full arxiv.org URL, and returns the bare/versioned id.
    """
    match = _ARXIV_ID_RE.search(raw)
    if not match:
        raise ValueError(f"Could not extract an arXiv ID from: {raw!r}")
    return match.group(1)


async def fetch_arxiv_metadata(arxiv_id: str) -> ArxivMetadata:
    """
    Queries the arXiv API for a single paper's metadata. Raises
    ValueError if no matching paper is found.
    """
    clean_id = extract_arxiv_id(arxiv_id)
    params = {"id_list": clean_id}

    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        resp = await client.get(settings.arxiv_api_base, params=params)
        resp.raise_for_status()

    feed = feedparser.parse(resp.text)
    if not feed.entries:
        raise ValueError(f"No arXiv paper found for id: {clean_id}")

    entry = feed.entries[0]

    pdf_url = next(
        (link.href for link in entry.links if getattr(link, "title", None) == "pdf"),
        entry.id.replace("abs", "pdf"),
    )

    published_year = None
    if getattr(entry, "published_parsed", None):
        published_year = entry.published_parsed.tm_year

    primary_category = getattr(entry, "arxiv_primary_category", {}).get("term")

    return ArxivMetadata(
        arxiv_id=clean_id,
        title=entry.title.replace("\n", " ").strip(),
        authors=[a.name for a in entry.authors],
        abstract=entry.summary.replace("\n", " ").strip(),
        published_year=published_year,
        primary_category=primary_category,
        pdf_url=pdf_url,
    )


async def download_arxiv_pdf(pdf_url: str, destination_path: str) -> None:
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        resp = await client.get(pdf_url)
        resp.raise_for_status()

    with open(destination_path, "wb") as f:
        f.write(resp.content)


_QUERY_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "via", "using", "use", "its",
    "are", "was", "were", "has", "have", "than", "then", "over", "under", "between", "their",
}


def build_arxiv_query(text: str, max_terms: int = 4) -> str:
    """
    Turns free text into a safe arXiv `all:` query: letters/digits/hyphens only
    (so nothing in an LLM-written query can inject arXiv query syntax), stopwords
    dropped, de-duplicated, and capped. Terms are ANDed, so fewer terms = broader.
    """
    terms: list[str] = []
    for word in re.findall(r"[A-Za-z0-9][A-Za-z0-9\-]+", text):
        lowered = word.lower()
        if len(lowered) < 3 or lowered in _QUERY_STOPWORDS or lowered in terms:
            continue
        terms.append(lowered)
    terms = terms[:max_terms]
    if not terms:
        raise ValueError(f"No usable search terms in: {text!r}")
    return " AND ".join(f"all:{t}" for t in terms)


async def search_arxiv(query: str, max_results: int = 15, *, max_terms: int = 4) -> list[ArxivMetadata]:
    """
    Keyword search (Stage 3.2) — used by the novelty-check pipeline, not
    ingestion, but lives here since it's the same API/parsing logic.
    """
    params = {
        "search_query": build_arxiv_query(query, max_terms=max_terms),
        "start": 0,
        "max_results": max_results,
    }

    async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
        resp = await client.get(settings.arxiv_api_base, params=params)
        resp.raise_for_status()

    feed = feedparser.parse(resp.text)
    results = []
    for entry in feed.entries:
        arxiv_id = entry.id.split("/abs/")[-1]
        pdf_url = next(
            (link.href for link in entry.links if getattr(link, "title", None) == "pdf"),
            entry.id.replace("abs", "pdf"),
        )
        published_year = None
        if getattr(entry, "published_parsed", None):
            published_year = entry.published_parsed.tm_year
        results.append(
            ArxivMetadata(
                arxiv_id=arxiv_id,
                title=entry.title.replace("\n", " ").strip(),
                authors=[a.name for a in entry.authors],
                abstract=entry.summary.replace("\n", " ").strip(),
                published_year=published_year,
                primary_category=getattr(entry, "arxiv_primary_category", {}).get("term"),
                pdf_url=pdf_url,
            )
        )
    return results
