import asyncio
from unittest.mock import AsyncMock, patch

import httpx

from app.services.reference_resolution import resolve_reference
from app.services.sources.crossref_client import CrossrefMetadata
from app.services.sources.semantic_scholar_client import SemanticScholarMetadata
from app.services.tei_parser import TeiReference

CR = "app.services.reference_resolution.crossref_client"
SS = "app.services.reference_resolution.semantic_scholar_client"

CROSSREF_HIT = CrossrefMetadata(doi="10.1/x", title="Some Paper", authors=["A Smith"], abstract="abc", published_year=2020)
S2_HIT = SemanticScholarMetadata(paper_id="p1", title="Third Paper", authors=["C Lee"], abstract="xyz", year=2021, doi=None, field="Mathematics")


def _run(ref):
    return asyncio.run(resolve_reference(ref))


def test_doi_resolves_via_crossref():
    ref = TeiReference(raw_text="raw", title="Some Paper", authors=["A Smith"], year=2020, doi="10.1/x")
    with patch(f"{CR}.resolve_doi", AsyncMock(return_value=CROSSREF_HIT)):
        out = _run(ref)
    assert out.resolved_via == "crossref" and out.abstract == "abc"


def test_title_search_via_crossref_when_no_doi():
    ref = TeiReference(raw_text="raw", title="Another", authors=[], year=2018, doi=None)
    with patch(f"{CR}.search_by_title", AsyncMock(return_value=[CROSSREF_HIT])):
        assert _run(ref).resolved_via == "crossref"


def test_falls_back_to_semantic_scholar():
    ref = TeiReference(raw_text="raw", title="Third Paper", authors=[], year=2021, doi=None)
    with patch(f"{CR}.search_by_title", AsyncMock(return_value=[])), patch(f"{SS}.search_by_title", AsyncMock(return_value=[S2_HIT])):
        out = _run(ref)
    assert out.resolved_via == "semantic_scholar" and out.field == "Mathematics"


def test_total_failure_keeps_extracted_data_and_never_raises():
    ref = TeiReference(raw_text="raw", title="Nonexistent", authors=["D Unknown"], year=2099, doi=None)
    with patch(f"{CR}.search_by_title", AsyncMock(return_value=[])), patch(f"{SS}.search_by_title", AsyncMock(return_value=[])):
        out = _run(ref)
    assert out.resolved_via is None and out.title == "Nonexistent" and out.authors == "D Unknown"


def test_http_404_on_doi_falls_through():
    async def not_found(*a, **k):
        raise httpx.HTTPStatusError("404", request=None, response=httpx.Response(404))

    ref = TeiReference(raw_text="raw", title="Bad Doi", authors=[], year=None, doi="10.9/broken")
    with patch(f"{CR}.resolve_doi", not_found), patch(f"{CR}.search_by_title", AsyncMock(return_value=[])), patch(f"{SS}.search_by_title", AsyncMock(return_value=[])):
        assert _run(ref).resolved_via is None
