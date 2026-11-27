import asyncio
import uuid
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.models.claim import Claim
from app.models.paper import IngestStatus, PaperSourceType
from app.models.structural_block import BlockType
from app.services.novelty import retrieval
from app.services.sources.arxiv_client import ArxivMetadata, build_arxiv_query
from app.services.sources.semantic_scholar_client import SemanticScholarMetadata
from helpers import add_block, make_paper, vec

ARXIV = "app.services.sources.arxiv_client.search_arxiv"
S2 = "app.services.sources.semantic_scholar_client.search"


@pytest.fixture(autouse=True)
def no_delays(monkeypatch):
    monkeypatch.setattr(retrieval.settings, "arxiv_delay_seconds", 0.0)


def arxiv_hit(i=1, **kw):
    base = dict(arxiv_id=f"2401.0000{i}v2", title=f"Arxiv paper {i}", authors=["A"], abstract=f"abstract {i}",
                published_year=2024, primary_category="math.NT", pdf_url="http://x")
    base.update(kw)
    return ArxivMetadata(**base)


def s2_hit(i=1, **kw):
    base = dict(paper_id=f"s2-{i}", title=f"S2 paper {i}", authors=["B"], abstract=None, year=2020, doi=None, field=None, arxiv_id=None)
    base.update(kw)
    return SemanticScholarMetadata(**base)


def status_error(code):
    return httpx.HTTPStatusError(str(code), request=httpx.Request("GET", "http://x"), response=httpx.Response(code))


# ----------------------------------------------------------- arXiv queries
def test_arxiv_query_is_sanitized_and_capped():
    q = build_arxiv_query('Geometric "sums" (of) prime-gaps; ANDNOT all:evil OR 1=1', max_terms=4)
    assert q == "all:geometric AND all:sums AND all:prime-gaps AND all:andnot"
    assert '"' not in q and "(" not in q and ";" not in q and "=" not in q


def test_arxiv_query_drops_stopwords_and_duplicates():
    assert build_arxiv_query("the prime and the Prime for gaps") == "all:prime AND all:gaps"


def test_arxiv_query_with_nothing_usable_raises():
    with pytest.raises(ValueError):
        build_arxiv_query("the of a")


# ------------------------------------------------------------ arXiv source
def test_arxiv_source_builds_candidates_and_normalizes_ids():
    with patch(ARXIV, AsyncMock(return_value=[arxiv_hit(1)])):
        cands, report = asyncio.run(retrieval.search_arxiv_source(["q1"]))
    assert report.status == "ok" and report.count == 1
    assert cands[0].arxiv_id == "2401.00001" and cands[0].url == "https://arxiv.org/abs/2401.00001"
    assert cands[0].sources == ["arxiv"]


def test_arxiv_source_retries_once_broader_when_a_query_finds_nothing():
    mock = AsyncMock(side_effect=[[], [arxiv_hit(1)]])
    with patch(ARXIV, mock):
        cands, report = asyncio.run(retrieval.search_arxiv_source(["very specific query"]))
    assert len(cands) == 1 and mock.call_count == 2
    assert mock.call_args_list[1].kwargs["max_terms"] == 2


def test_arxiv_source_reports_partial_and_total_failure():
    mock = AsyncMock(side_effect=[status_error(503), [arxiv_hit(1)]])
    with patch(ARXIV, mock):
        _, partial = asyncio.run(retrieval.search_arxiv_source(["q1", "q2"]))
    assert partial.status == "partial" and partial.queries_failed == 1 and "503" in partial.error

    with patch(ARXIV, AsyncMock(side_effect=OSError("network down"))):
        _, failed = asyncio.run(retrieval.search_arxiv_source(["q1", "q2"]))
    assert failed.status == "failed" and failed.count == 0 and "network down" in failed.error


# --------------------------------------------------------- Semantic Scholar
def test_s2_source_prefers_arxiv_then_doi_then_s2_urls_and_flags_missing_abstracts():
    hits = [s2_hit(1, arxiv_id="2401.00009v1"), s2_hit(2, doi="10.1/x"), s2_hit(3)]
    with patch(S2, AsyncMock(return_value=hits)):
        cands, report = asyncio.run(retrieval.search_semantic_scholar_source(["q"]))
    assert [c.url for c in cands] == ["https://arxiv.org/abs/2401.00009", "https://doi.org/10.1/x", "https://www.semanticscholar.org/paper/s2-3"]
    assert report.status == "ok" and cands[0].abstract is None


def test_s2_rate_limit_stops_remaining_queries_and_says_so():
    mock = AsyncMock(side_effect=[status_error(429)])
    with patch(S2, mock):
        cands, report = asyncio.run(retrieval.search_semantic_scholar_source(["q1", "q2", "q3"]))
    assert mock.call_count == 1 and cands == []
    assert report.status == "failed" and "rate limited" in report.error


def test_s2_other_errors_skip_just_that_query():
    mock = AsyncMock(side_effect=[status_error(500), [s2_hit(1)]])
    with patch(S2, mock):
        cands, report = asyncio.run(retrieval.search_semantic_scholar_source(["q1", "q2"]))
    assert len(cands) == 1 and report.status == "partial"


# ------------------------------------------------------------------- corpus
def test_corpus_search_ranks_by_similarity_and_builds_full_text_evidence(db):
    owner = uuid.uuid4()
    near = make_paper(db, owner, title="Near paper", source_identifier="2401.00010v1", abstract="About gaps.")
    far = make_paper(db, owner, title="Far paper", source_identifier="2401.00011")
    add_block(db, near, 0, "Theorem 1. Gaps between primes are bounded by a geometric sum.", vec((0, 1.0)), BlockType.theorem, "Theorem 1")
    add_block(db, near, 1, "An unrelated remark.", vec((5, 1.0)), BlockType.other)
    add_block(db, far, 0, "Something about knots.", vec((7, 1.0)))
    claim_block = add_block(db, far, 1, "Result.", vec((8, 1.0)))
    db.add(Claim(paper_id=far.id, source_block_id=claim_block.id, statement="Knots are fine"))
    db.commit()

    cands, report = retrieval.search_corpus(db, owner, vec((0, 1.0)), limit_blocks=10)
    assert report.status == "ok" and report.count == 2
    by_title = {c.title: c for c in cands}
    assert by_title["Near paper"].embedding_score == pytest.approx(1.0)
    assert by_title["Far paper"].embedding_score == pytest.approx(0.0)
    near_c = by_title["Near paper"]
    assert near_c.evidence_level == "corpus_full_text" and near_c.corpus_paper_id == near.id
    assert "Abstract: About gaps." in near_c.evidence_text and "bounded by a geometric sum" in near_c.evidence_text
    assert near_c.arxiv_id == "2401.00010" and near_c.url == "https://arxiv.org/abs/2401.00010"
    assert "Knots are fine" in by_title["Far paper"].evidence_text  # extracted claims are included
    assert near_c.sources == ["corpus"]


def test_corpus_search_only_ever_sees_the_owners_papers(db):
    mine, theirs = uuid.uuid4(), uuid.uuid4()
    my_paper = make_paper(db, mine, title="Mine")
    their_paper = make_paper(db, theirs, title="Theirs", source_identifier="2401.00099")
    add_block(db, my_paper, 0, "text", vec((0, 0.1)))
    add_block(db, their_paper, 0, "secret text", vec((0, 1.0)))  # a much better match, but not mine

    cands, _ = retrieval.search_corpus(db, mine, vec((0, 1.0)), limit_blocks=10)
    assert [c.title for c in cands] == ["Mine"]


def test_corpus_search_ignores_papers_that_are_not_fully_ingested(db):
    owner = uuid.uuid4()
    done = make_paper(db, owner, title="Done")
    half = make_paper(db, owner, title="Half-ingested", status=IngestStatus.embedding, source_identifier="2401.00020")
    add_block(db, done, 0, "text", vec((0, 1.0)))
    add_block(db, half, 0, "text", vec((0, 1.0)))
    cands, _ = retrieval.search_corpus(db, owner, vec((0, 1.0)), limit_blocks=10)
    assert [c.title for c in cands] == ["Done"]


def test_corpus_search_is_skipped_when_empty_or_without_embeddings(db):
    owner = uuid.uuid4()
    cands, report = retrieval.search_corpus(db, owner, vec((0, 1.0)), 10)
    assert cands == [] and report.status == "skipped" and "no ingested papers" in report.error

    paper = make_paper(db, owner)
    add_block(db, paper, 0, "text", vec((0, 1.0)))
    cands, report = retrieval.search_corpus(db, owner, None, 10)
    assert cands == [] and report.status == "skipped" and "embeddings are unavailable" in report.error


def test_corpus_doi_papers_link_to_doi(db):
    owner = uuid.uuid4()
    paper = make_paper(db, owner, source_type=PaperSourceType.doi, source_identifier="10.1000/abc")
    add_block(db, paper, 0, "text", vec((0, 1.0)))
    cands, _ = retrieval.search_corpus(db, owner, vec((0, 1.0)), 10)
    assert cands[0].doi == "10.1000/abc" and cands[0].url == "https://doi.org/10.1000/abc" and cands[0].arxiv_id is None
