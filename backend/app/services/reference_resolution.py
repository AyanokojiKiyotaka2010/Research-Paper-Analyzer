"""
Stage 2.4 — resolves each bibliography entry GROBID extracted against
CrossRef (by DOI if present, else by title search) and falls back to
Semantic Scholar if CrossRef has no match. Returns enough metadata to
give the reference graph semantic content (title/abstract/year/field),
not just citation counts.
"""
import httpx

from app.services.sources import crossref_client, semantic_scholar_client
from app.services.tei_parser import TeiReference


class ResolvedReference:
    def __init__(
        self,
        raw_citation_text: str,
        title: str | None = None,
        authors: str | None = None,
        year: int | None = None,
        doi: str | None = None,
        abstract: str | None = None,
        field: str | None = None,
        resolved_via: str | None = None,
    ):
        self.raw_citation_text = raw_citation_text
        self.title = title
        self.authors = authors
        self.year = year
        self.doi = doi
        self.abstract = abstract
        self.field = field
        self.resolved_via = resolved_via


async def resolve_reference(ref: TeiReference) -> ResolvedReference:
    """
    Best-effort resolution. Never raises — an unresolved reference just
    gets resolved_via=None and keeps whatever GROBID extracted directly,
    since a single bad reference shouldn't fail the whole paper's ingestion.
    """
    # Try CrossRef by DOI first — cheapest and most reliable when we have one
    if ref.doi:
        try:
            meta = await crossref_client.resolve_doi(ref.doi)
            return ResolvedReference(
                raw_citation_text=ref.raw_text,
                title=meta.title or ref.title,
                authors=", ".join(meta.authors) if meta.authors else ", ".join(ref.authors),
                year=meta.published_year or ref.year,
                doi=meta.doi,
                abstract=meta.abstract,
                resolved_via="crossref",
            )
        except httpx.HTTPStatusError:
            pass  # fall through to title search

    # Try CrossRef by title search
    if ref.title:
        try:
            results = await crossref_client.search_by_title(ref.title, limit=1)
            if results:
                meta = results[0]
                return ResolvedReference(
                    raw_citation_text=ref.raw_text,
                    title=meta.title or ref.title,
                    authors=", ".join(meta.authors) if meta.authors else ", ".join(ref.authors),
                    year=meta.published_year or ref.year,
                    doi=meta.doi,
                    abstract=meta.abstract,
                    resolved_via="crossref",
                )
        except httpx.HTTPStatusError:
            pass

        # Fall back to Semantic Scholar by title search
        try:
            results = await semantic_scholar_client.search_by_title(ref.title, limit=1)
            if results:
                meta = results[0]
                return ResolvedReference(
                    raw_citation_text=ref.raw_text,
                    title=meta.title or ref.title,
                    authors=", ".join(meta.authors) if meta.authors else ", ".join(ref.authors),
                    year=meta.year or ref.year,
                    doi=meta.doi,
                    abstract=meta.abstract,
                    field=meta.field,
                    resolved_via="semantic_scholar",
                )
        except httpx.HTTPStatusError:
            pass

    # Nothing resolved — keep what GROBID gave us
    return ResolvedReference(
        raw_citation_text=ref.raw_text,
        title=ref.title,
        authors=", ".join(ref.authors) if ref.authors else None,
        year=ref.year,
        doi=ref.doi,
        resolved_via=None,
    )
