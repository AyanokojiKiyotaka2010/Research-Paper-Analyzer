"""
Orchestrates Stage 3 for one idea: fingerprint -> retrieve -> rank -> compare ->
verdict -> ledger. Runs as a background task (see routers/ideas.py); the
NoveltyCheck row's status advances so the frontend can poll.

A failure in any stage sets status=failed with a readable message instead of
leaving the check stuck. Partial failures that still leave something
meaningful (a source down, the LLM running out of quota mid-comparison) do
NOT fail the check: they flow into the verdict as caveats and lower confidence.
"""
import asyncio
import logging
import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.novelty import CheckStatus, NoveltyCandidate, NoveltyCheck
from app.services import embedding_service
from app.services.audit import log_action
from app.services.novelty import comparison, fingerprint as fingerprint_service, ranking, retrieval, verdict
from app.services.novelty.types import Candidate, Fingerprint, SourceReport

settings = get_settings()
log = logging.getLogger(__name__)


def _set_status(db: Session, check: NoveltyCheck, status: CheckStatus) -> None:
    check.status = status.value
    db.commit()


def _persist_candidates(db: Session, check: NoveltyCheck, candidates: list[Candidate]) -> list[NoveltyCandidate]:
    rows = []
    for rank, c in enumerate(candidates, start=1):
        row = NoveltyCandidate(
            check_id=check.id, rank=rank, title=c.title, authors=c.authors, year=c.year, url=c.url,
            arxiv_id=c.arxiv_id, doi=c.doi, semantic_scholar_id=c.semantic_scholar_id,
            corpus_paper_id=c.corpus_paper_id, sources=c.sources, abstract=c.abstract,
            evidence_level=c.evidence_level, lexical_score=c.lexical_score,
            embedding_score=c.embedding_score, combined_score=c.combined_score,
        )
        db.add(row)
        rows.append(row)
    db.commit()
    return rows


def _write_comparisons(db: Session, candidates: list[Candidate], rows: list[NoveltyCandidate]) -> None:
    for c, row in zip(candidates, rows):
        row.compared, row.relation, row.confidence = c.compared, c.relation, c.confidence
        row.mapping, row.differences, row.evidence_quote = c.mapping, c.differences, c.evidence_quote
        row.quote_verified, row.verification_hint, row.comparison_note = c.quote_verified, c.verification_hint, c.comparison_note
    db.commit()


def _embed_idea(fp: Fingerprint) -> list[float] | None:
    try:
        return embedding_service.embed_text(fp.focus_text())
    except Exception as exc:  # noqa: BLE001 — model download/load problems; degrade to lexical ranking
        log.warning("Could not embed the idea: %s", exc)
        return None


async def run_novelty_check(check_id: uuid.UUID, db: Session) -> None:
    check = db.get(NoveltyCheck, check_id)
    if check is None:
        return  # deleted before the background task ran

    try:
        # ---- 3.1 fingerprint
        _set_status(db, check, CheckStatus.fingerprinting)
        fp = await fingerprint_service.fingerprint_idea(check.idea_text)
        check.fingerprint = fp.to_dict()
        db.commit()

        # ---- 3.2 retrieval (arXiv and Semantic Scholar concurrently, then the corpus)
        _set_status(db, check, CheckStatus.retrieving)
        idea_vec = _embed_idea(fp)
        (arxiv_hits, arxiv_report), (s2_hits, s2_report) = await asyncio.gather(
            retrieval.search_arxiv_source(fp.search_queries),
            retrieval.search_semantic_scholar_source(fp.search_queries),
        )
        corpus_hits, corpus_report = retrieval.search_corpus(
            db, check.owner_id, idea_vec, settings.novelty_corpus_blocks
        )
        reports: list[SourceReport] = [arxiv_report, s2_report, corpus_report]
        check.sources_report = [r.to_dict() for r in reports]
        db.commit()

        # ---- 3.3 merge, score, keep the top N
        _set_status(db, check, CheckStatus.ranking)
        merged = ranking.merge_candidates(corpus_hits + arxiv_hits + s2_hits)
        for cand in merged:
            ranking.finalize_evidence(cand)
        embedding_ok = ranking.score_candidates(merged, ranking.fingerprint_terms(fp), idea_vec)
        top = ranking.rank_and_filter(merged, settings.novelty_top_n)
        rows = _persist_candidates(db, check, top)

        # ---- 3.4 LLM comparison
        outcome = comparison.ComparisonOutcome()
        if top:
            _set_status(db, check, CheckStatus.comparing)
            outcome = await comparison.compare_candidates(check.idea_text, fp, top)
            _write_comparisons(db, top, rows)

        # ---- 3.5 graded verdict, 3.6 ledger
        result = verdict.aggregate(top, reports, embedding_ok, outcome.stopped_reason)
        check.overall_verdict, check.confidence = result.verdict, result.confidence
        check.summary, check.verification_notes = result.summary, result.notes
        check.status = CheckStatus.complete.value
        check.completed_at = datetime.now(timezone.utc)
        db.commit()
        log_action(
            db, user_id=check.owner_id, action_type="idea_checked", target_id=str(check.id),
            extra_data={
                "verdict": result.verdict, "confidence": result.confidence,
                "sources": [{"name": r.name, "status": r.status} for r in reports],
                "candidates": len(top),
            },
        )

    except Exception as exc:  # noqa: BLE001 — top-level catch is intentional: record the failure on the row
        log.exception("Novelty check %s failed", check_id)
        db.rollback()
        check = db.get(NoveltyCheck, check_id)
        if check is not None:
            check.status, check.error_message = CheckStatus.failed.value, str(exc)[:1000]
            db.commit()
