"""
CrossRef API client. Free, no API key required.
Docs: https://api.crossref.org/swagger-ui/index.html
"""
from dataclasses import dataclass

import httpx

from app.core.config import get_settings

settings = get_settings()


@dataclass
class CrossrefMetadata:
    doi: str
    title: str | None
    authors: list[str]
    abstract: str | None
    published_year: int | None


def _parse_work(work: dict) -> CrossrefMetadata:
    authors = []
    for author in work.get("author", []):
        given = author.get("given", "")
        family = author.get("family", "")
        name = f"{given} {family}".strip()
        if name:
            authors.append(name)

    title_list = work.get("title", [])
    title = title_list[0] if title_list else None

    year = None
    date_parts = work.get("published", {}).get("date-parts", [[None]])
    if date_parts and date_parts[0]:
        year = date_parts[0][0]

    # CrossRef's "abstract" field, when present, is JATS XML — strip tags
    # crudely rather than pulling in a full XML parser for this one field.
    abstract = work.get("abstract")
    if abstract:
        import re
        abstract = re.sub(r"<[^>]+>", "", abstract).strip()

    return CrossrefMetadata(
        doi=work["DOI"],
        title=title,
        authors=authors,
        abstract=abstract,
        published_year=year,
    )


async def resolve_doi(doi: str) -> CrossrefMetadata:
    """Raises httpx.HTTPStatusError (404) if the DOI isn't found."""
    url = f"{settings.crossref_api_base}/works/{doi}"
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(url)
        resp.raise_for_status()

    data = resp.json()
    return _parse_work(data["message"])


async def search_by_title(title: str, limit: int = 5) -> list[CrossrefMetadata]:
    """
    Used for reference resolution (Stage 2.4) when a bibliography entry
    has a title but no DOI — search CrossRef and take the best match.
    """
    url = f"{settings.crossref_api_base}/works"
    params = {"query.bibliographic": title, "rows": limit}

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.get(url, params=params)
        resp.raise_for_status()

    data = resp.json()
    items = data.get("message", {}).get("items", [])
    return [_parse_work(item) for item in items]
