"""
Semantic Scholar API client. Free, unauthenticated use is rate-limited
but functional; an optional free API key (settings.semantic_scholar_api_key)
raises the limit substantially.
Docs: https://api.semanticscholar.org/api-docs/graph
"""
from dataclasses import dataclass

import httpx

from app.core.config import get_settings

settings = get_settings()

_FIELDS = "title,abstract,year,authors,externalIds,fieldsOfStudy"


@dataclass
class SemanticScholarMetadata:
    paper_id: str
    title: str | None
    authors: list[str]
    abstract: str | None
    year: int | None
    doi: str | None
    field: str | None
    arxiv_id: str | None = None


def _headers() -> dict:
    if settings.semantic_scholar_api_key:
        return {"x-api-key": settings.semantic_scholar_api_key}
    return {}


def _parse_paper(data: dict) -> SemanticScholarMetadata:
    authors = [a.get("name", "") for a in data.get("authors", []) if a.get("name")]
    fields = data.get("fieldsOfStudy") or []

    return SemanticScholarMetadata(
        paper_id=data["paperId"],
        title=data.get("title"),
        authors=authors,
        abstract=data.get("abstract"),
        year=data.get("year"),
        doi=(data.get("externalIds") or {}).get("DOI"),
        field=fields[0] if fields else None,
        arxiv_id=(data.get("externalIds") or {}).get("ArXiv"),
    )


async def search_by_title(title: str, limit: int = 5) -> list[SemanticScholarMetadata]:
    """Used for reference resolution (Stage 2.4) as a CrossRef fallback."""
    url = f"{settings.semantic_scholar_api_base}/paper/search"
    params = {"query": title, "limit": limit, "fields": _FIELDS}

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(url, params=params, headers=_headers())
        resp.raise_for_status()

    data = resp.json()
    return [_parse_paper(p) for p in data.get("data", [])]


async def search(query: str, limit: int = 15) -> list[SemanticScholarMetadata]:
    """Full-text search for novelty-check retrieval (Stage 3.2)."""
    return await search_by_title(query, limit=limit)
