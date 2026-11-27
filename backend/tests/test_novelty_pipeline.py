"""Stage 3 end to end against a real (SQLite) session; only the network boundaries are faked."""
import asyncio
import re
import uuid
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.models.audit_log import AuditLog
from app.models.novelty import NoveltyCandidate, NoveltyCheck
from app.services import embedding_service
from app.services.llm.gemini_client import GeminiQuotaExhaustedError
from app.services.novelty import pipeline, retrieval
from app.services.sources.arxiv_client import ArxivMetadata
from app.services.sources.semantic_scholar_client import SemanticScholarMetadata
from app.models.structural_block import BlockType
from helpers import add_block, make_paper, vec

IDEA = "I want to bound prime gaps using a geometric summation over the gaps themselves, with a ratio parameter."
FP_REPLY = {
    "core_construct": "geometric summation over prime gaps", "target_domain": "prime distribution",
    "method_type": "analytic estimate", "key_parameters": ["gap", "ratio"],
    "search_queries": ["geometric summation prime gaps", "prime gap sums"],
}
OVERLAP_QUOTE = "geometric summation over prime gaps"


async def fake_gemini(prompt, **kw):
    """Answers the fingerprint prompt, and judges each <candidate> block by what its text says."""
    if "JSON array" not in prompt:
        return FP_REPLY
    out = []
    for cid, body in re.findall(r'<candidate id="(c\d+)">\n(.*?)\n</candidate>', prompt, re.S):
        if OVERLAP_QUOTE in body.lower():
            out.append({"candidate_id": cid, "relation": "CONFIRMED_OVERLAP", "confidence": "high", "mapping": "same construction",
                        "differences": "none", "evidence_quote": OVERLAP_QUOTE, "verification_hint": "Check Theorem 1"})
        else:
            out.append({"candidate_id": cid, "relation": "NO_OVERLAP_FOUND", "confidence": "moderate", "mapping": "unrelated",
                        "differences": "different topic", "evidence_quote": None, "verification_hint": "n/a"})
    return out


def arxiv_hits(*_a, **_k):
    return [
        ArxivMetadata("2301.00001v1", "Prime gaps via geometric sums", ["A"], f"We study a {OVERLAP_QUOTE} and prove bounded gaps.", 2023, "math.NT", "http://p"),
        ArxivMetadata("2301.00002v1", "Elliptic curves over finite fields", ["B"], "We count points on elliptic curves.", 2022, "math.NT", "http://p"),
    ]


def s2_hits(*_a, **_k):
    return [
        SemanticScholarMetadata("s2-1", "Prime gaps via geometric sums", ["A"], None, 2023, None, None, arxiv_id="2301.00001"),
        SemanticScholarMetadata("s2-2", "Random matrices and zeta zeros", ["C"], "Spectral statistics of random matrices.", 2019, None, None),
    ]


@pytest.fixture(autouse=True)
def stubs(monkeypatch):
    monkeypatch.setattr(retrieval.settings, "arxiv_delay_seconds", 0.0)
    monkeypatch.setattr(embedding_service, "embed_text", lambda text: vec((0, 1.0)))
    monkeypatch.setattr(embedding_service, "embed_batch", lambda texts: [vec((0, 1.0)) if "geometric" in t.lower() else vec((1, 1.0)) for t in texts])


def new_check(db, owner=None, text=IDEA):
    check = NoveltyCheck(owner_id=owner or uuid.uuid4(), idea_text=text, status="pending")
    db.add(check)
    db.commit()
    return check


def run(db, check, *, gemini=fake_gemini, arxiv=None, s2=None):
    arxiv = arxiv or AsyncMock(side_effect=arxiv_hits)
    s2 = s2 or AsyncMock(side_effect=s2_hits)
    with patch("app.services.novelty.fingerprint.generate_json", gemini), \
         patch("app.services.novelty.comparison.generate_json", gemini), \
         patch("app.services.sources.arxiv_client.search_arxiv", arxiv), \
         patch("app.services.sources.semantic_scholar_client.search", s2):
        asyncio.run(pipeline.run_novelty_check(check.id, db))
    db.refresh(check)
    return check


def candidates(db, check):
    return db.query(NoveltyCandidate).filter_by(check_id=check.id).order_by(NoveltyCandidate.rank).all()


def test_full_run_finds_the_overlap_and_records_everything(db):
    check = run(db, new_check(db))
    assert check.status == "complete", check.error_message
    assert check.fingerprint["core_construct"] == "geometric summation over prime gaps"

    # verdict: confirmed, but confidence is capped because only abstracts were seen
    assert check.overall_verdict == "CONFIRMED_OVERLAP" and check.confidence == "moderate"
    assert "Prime gaps via geometric sums" in check.summary
    assert any("abstract" in n for n in check.verification_notes)

    # the arXiv hit and the Semantic Scholar duplicate were merged into one candidate
    rows = candidates(db, check)
    assert len(rows) == 3
    top = rows[0]
    assert top.title == "Prime gaps via geometric sums" and sorted(top.sources) == ["arxiv", "semantic_scholar"]
    assert top.relation == "CONFIRMED_OVERLAP" and top.quote_verified is True and top.compared
    assert top.url == "https://arxiv.org/abs/2301.00001" and top.evidence_level == "abstract_only"
    assert [r.rank for r in rows] == [1, 2, 3]
    assert any(r.evidence_level == "title_only" for r in rows) is False  # S2 duplicate got its abstract from arXiv

    # sources report and ledger entry
    reports = {r["name"]: r for r in check.sources_report}
    assert reports["arxiv"]["status"] == "ok" and reports["semantic_scholar"]["status"] == "ok"
    assert reports["corpus"]["status"] == "skipped"
    assert check.completed_at is not None
    log = db.query(AuditLog).filter_by(action_type="idea_checked", target_id=str(check.id)).one()
    assert log.extra_data["verdict"] == "CONFIRMED_OVERLAP"


def test_corpus_paper_gives_full_text_evidence_and_allows_high_confidence(db):
    owner = uuid.uuid4()
    mine = make_paper(db, owner, title="My own earlier paper", source_identifier="2201.00001", abstract="Some abstract.")
    add_block(db, mine, 0, f"Theorem 1. We obtain a {OVERLAP_QUOTE} with explicit constants.", vec((0, 1.0)), BlockType.theorem, "Theorem 1")
    check = run(db, new_check(db, owner))
    assert check.status == "complete"
    corpus_row = next(r for r in candidates(db, check) if r.corpus_paper_id == mine.id)
    assert corpus_row.evidence_level == "corpus_full_text" and corpus_row.relation == "CONFIRMED_OVERLAP"
    assert corpus_row.confidence == "high" and corpus_row.quote_verified is True
    assert check.overall_verdict == "CONFIRMED_OVERLAP"
    assert {r["name"]: r["status"] for r in check.sources_report}["corpus"] == "ok"


def test_unrelated_idea_gets_a_caveated_no_overlap_never_high_confidence(db):
    async def all_unrelated(prompt, **kw):
        if "JSON array" not in prompt:
            return FP_REPLY
        return [{"candidate_id": cid, "relation": "NO_OVERLAP_FOUND", "confidence": "high", "mapping": "-", "differences": "-"}
                for cid in re.findall(r'<candidate id="(c\d+)">', prompt)]

    check = run(db, new_check(db), gemini=all_unrelated)
    assert check.status == "complete" and check.overall_verdict == "NO_OVERLAP_FOUND"
    assert check.confidence == "low"  # only 3 candidates compared; moderate needs 5+
    assert "does not establish that the idea is new" in check.summary


def test_a_failed_source_lowers_confidence_and_is_reported(db):
    async def all_unrelated(prompt, **kw):
        if "JSON array" not in prompt:
            return FP_REPLY
        return [{"candidate_id": cid, "relation": "NO_OVERLAP_FOUND", "confidence": "high"} for cid in re.findall(r'<candidate id="(c\d+)">', prompt)]

    down = AsyncMock(side_effect=httpx.HTTPStatusError("429", request=httpx.Request("GET", "http://x"), response=httpx.Response(429)))
    check = run(db, new_check(db), gemini=all_unrelated, s2=down)
    reports = {r["name"]: r for r in check.sources_report}
    assert reports["semantic_scholar"]["status"] == "failed" and "rate limited" in reports["semantic_scholar"]["error"]
    assert check.confidence == "low"
    assert any("semantic_scholar" in n and "could not be searched" in n for n in check.verification_notes)


def test_every_source_down_is_inconclusive_not_no_overlap(db):
    err = AsyncMock(side_effect=OSError("offline"))
    check = run(db, new_check(db), arxiv=err, s2=err)
    assert check.status == "complete" and check.overall_verdict == "INCONCLUSIVE"
    assert candidates(db, check) == []


def test_quota_running_out_mid_comparison_is_inconclusive_but_keeps_candidates(db):
    calls = {"n": 0}

    async def quota_after_fingerprint(prompt, **kw):
        calls["n"] += 1
        if "JSON array" not in prompt:
            return FP_REPLY
        raise GeminiQuotaExhaustedError("free-tier quota used up")

    check = run(db, new_check(db), gemini=quota_after_fingerprint)
    assert check.status == "complete" and check.overall_verdict == "INCONCLUSIVE" and check.confidence == "low"
    rows = candidates(db, check)
    assert len(rows) == 3 and not any(r.compared for r in rows)
    assert all("unavailable" in r.comparison_note for r in rows)
    assert "quota" in check.summary


def test_quota_exhausted_at_fingerprinting_fails_with_a_clear_message(db):
    async def no_quota(prompt, **kw):
        raise GeminiQuotaExhaustedError("Gemini free-tier quota is used up for: x")

    check = run(db, new_check(db), gemini=no_quota)
    assert check.status == "failed" and "quota is used up" in check.error_message
    assert check.overall_verdict is None


def test_garbled_fingerprint_fails_the_check(db):
    async def garbage(prompt, **kw):
        return {"nothing": "useful"}

    check = run(db, new_check(db), gemini=garbage)
    assert check.status == "failed" and "core_construct" in check.error_message


def test_embedding_model_failure_degrades_to_keyword_ranking_with_a_note(db, monkeypatch):
    def broken(*a, **k):
        raise OSError("cannot download model")

    monkeypatch.setattr(embedding_service, "embed_text", broken)
    monkeypatch.setattr(embedding_service, "embed_batch", broken)
    check = run(db, new_check(db))
    assert check.status == "complete" and check.overall_verdict == "CONFIRMED_OVERLAP"  # lexical ranking still surfaced it
    assert any("keyword overlap alone" in n for n in check.verification_notes)
    assert {r["name"]: r["status"] for r in check.sources_report}["corpus"] == "skipped"


def test_deleted_check_is_a_silent_noop(db):
    asyncio.run(pipeline.run_novelty_check(uuid.uuid4(), db))
