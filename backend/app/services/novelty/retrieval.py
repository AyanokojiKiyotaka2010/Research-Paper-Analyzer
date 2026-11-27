"""
Stage 3.2 — multi-source retrieval. Each source reports how it went (including
failures) because the verdict's caveats depend on which sources were actually
searched, not which ones were attempted.
"""
import asyncio
import logging
import uuid

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.claim import Claim
from app.models.embedding import BlockEmbedding
from app.models.paper import IngestStatus, Paper, PaperSourceType
from app.models.structural_block import StructuralBlock
from app.services.novelty.text_utils import clip, cosine, normalize_arxiv_id
from app.services.novelty.types import Candidate, SourceReport
from app.services.sources import arxiv_client, semantic_scholar_client

settings = get_settings()
log = logging.getLogger(__name__)


def _status(report: SourceReport) -> None:
    if report.queries_run and report.queries_failed == report.queries_run:
        report.status = "failed"
    elif report.queries_failed:
        report.status = "partial"
    else:
        report.status = "ok"


def _describe(exc: Exception) -> str:
    if isinstance(exc, httpx.HTTPStatusError):
        return f"HTTP {exc.response.status_code}"
    return f"{type(exc).__name__}: {str(exc)[:120]}"


async def search_arxiv_source(queries: list[str]) -> tuple[list[Candidate], SourceReport]:
    report = SourceReport("arxiv")
    found: list[Candidate] = []
    for i, query in enumerate(queries):
        if i and settings.arxiv_delay_seconds:
            await asyncio.sleep(settings.arxiv_delay_seconds)  # arXiv asks for ~3s between requests
        report.queries_run += 1
        try:
            results = await arxiv_client.search_arxiv(query, max_results=settings.novelty_arxiv_results_per_query)
            if not results:  # ANDed terms can be too strict; retry once, broader
                await asyncio.sleep(settings.arxiv_delay_seconds)
                results = await arxiv_client.search_arxiv(
                    query, max_results=settings.novelty_arxiv_results_per_query, max_terms=2
                )
        except Exception as exc:  # noqa: BLE001 — network, parsing, bad query: all just "this query failed"
            report.queries_failed += 1
            report.error = _describe(exc)
            continue
        for r in results:
            arxiv_id = normalize_arxiv_id(r.arxiv_id)
            found.append(
                Candidate(
                    title=r.title, authors=r.authors, year=r.published_year,
                    url=f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else None,
                    arxiv_id=arxiv_id, abstract=r.abstract, sources=["arxiv"],
                )
            )
    report.count = len(found)
    _status(report)
    return found, report


async def search_semantic_scholar_source(queries: list[str]) -> tuple[list[Candidate], SourceReport]:
    report = SourceReport("semantic_scholar")
    found: list[Candidate] = []
    for query in queries:
        report.queries_run += 1
        try:
            results = await semantic_scholar_client.search(query, limit=settings.novelty_s2_results_per_query)
        except Exception as exc:  # noqa: BLE001
            report.queries_failed += 1
            report.error = _describe(exc)
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 429:
                report.error += " (rate limited; remaining queries skipped)"
                report.queries_failed += len(queries) - report.queries_run  # the rest never ran
                report.queries_run = len(queries)
                break
            continue
        for r in results:
            arxiv_id = normalize_arxiv_id(r.arxiv_id)
            url = (
                f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id
                else f"https://doi.org/{r.doi}" if r.doi
                else f"https://www.semanticscholar.org/paper/{r.paper_id}"
            )
            found.append(
                Candidate(
                    title=r.title or "(untitled)", authors=r.authors, year=r.year, url=url,
                    arxiv_id=arxiv_id, doi=r.doi, semantic_scholar_id=r.paper_id,
                    abstract=r.abstract, sources=["semantic_scholar"],
                )
            )
    report.count = len(found)
    _status(report)
    return found, report


def search_corpus(
    db: Session, owner_id: uuid.UUID, idea_vec: list[float] | None, limit_blocks: int
) -> tuple[list[Candidate], SourceReport]:
    """
    Embedding search over the user's own ingested papers (only theirs). On
    Postgres the nearest-neighbour search runs in pgvector; on SQLite (used by
    tests and quick local experiments) it falls back to a brute-force cosine in
    Python. Blocks are grouped into one candidate per paper, carrying the
    matching sections and extracted claims as full-text evidence.
    """
    report = SourceReport("corpus")
    owned = db.query(Paper).filter(Paper.owner_id == owner_id, Paper.status == IngestStatus.complete)
    total = owned.count()
    if total == 0:
        report.status, report.error = "skipped", "your corpus has no ingested papers yet"
        return [], report
    if idea_vec is None:
        report.status, report.error = "skipped", "embeddings are unavailable, so the corpus could not be searched"
        return [], report

    base = (
        db.query(StructuralBlock, Paper)
        .join(BlockEmbedding, BlockEmbedding.block_id == StructuralBlock.id)
        .join(Paper, Paper.id == StructuralBlock.paper_id)
        .filter(Paper.owner_id == owner_id, Paper.status == IngestStatus.complete)
    )
    if db.get_bind().dialect.name == "postgresql":
        distance = BlockEmbedding.embedding.cosine_distance(idea_vec)
        rows = [
            (block, paper, 1.0 - float(dist))
            for block, paper, dist in base.add_columns(distance).order_by(distance).limit(limit_blocks)
        ]
    else:
        scored = []
        for block, paper in base.all():
            emb = db.query(BlockEmbedding).filter(BlockEmbedding.block_id == block.id).one().embedding
            scored.append((block, paper, cosine(idea_vec, [float(x) for x in emb])))
        rows = sorted(scored, key=lambda r: r[2], reverse=True)[:limit_blocks]

    by_paper: dict[uuid.UUID, dict] = {}
    for block, paper, sim in rows:
        entry = by_paper.setdefault(paper.id, {"paper": paper, "best": sim, "blocks": []})
        entry["best"] = max(entry["best"], sim)
        entry["blocks"].append((sim, block))

    candidates = []
    for entry in by_paper.values():
        paper = entry["paper"]
        blocks = [b for _, b in sorted(entry["blocks"], key=lambda r: r[0], reverse=True)[:3]]
        claims = db.query(Claim).filter(Claim.paper_id == paper.id).limit(15).all()

        parts = [f"Title: {paper.title or paper.source_identifier}"]
        if paper.abstract:
            parts.append(f"Abstract: {clip(paper.abstract, 1500)}")
        for block in sorted(blocks, key=lambda b: b.sequence):
            label = getattr(block.block_type, "value", block.block_type)
            parts.append(f"Section [{label}{' · ' + block.title if block.title else ''}]: {clip(block.content, 1500)}")
        if claims:
            parts.append("Extracted claims:\n" + "\n".join(f"- {c.statement}" for c in claims))

        arxiv_id = normalize_arxiv_id(paper.source_identifier) if paper.source_type == PaperSourceType.arxiv else None
        doi = paper.source_identifier if paper.source_type == PaperSourceType.doi else None
        candidates.append(
            Candidate(
                title=paper.title or paper.source_identifier or "(untitled paper)",
                authors=paper.authors or [], year=paper.published_year,
                url=f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else (f"https://doi.org/{doi}" if doi else None),
                arxiv_id=arxiv_id, doi=doi, corpus_paper_id=paper.id, sources=["corpus"],
                abstract=paper.abstract, evidence_text="\n".join(parts)[:6000],
                evidence_level="corpus_full_text", embedding_score=max(0.0, min(1.0, entry["best"])),
            )
        )
    report.count = len(candidates)
    return candidates, report
