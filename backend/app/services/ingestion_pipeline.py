"""
Orchestrates Stage 2 end-to-end for one paper: fetch -> parse ->
structural decomposition -> reference resolution -> embedding -> storage.

Runs as a FastAPI background task (see app.routers.papers) — the HTTP
request that kicks off ingestion returns immediately with a Paper row
in "pending" status; this function updates that row's status as it
progresses, so the frontend can poll and show live progress instead of
blocking on a 30s-2min request.

Each stage is wrapped so a failure anywhere sets status=failed with an
error_message, rather than leaving the paper stuck in an intermediate
status forever with no explanation.
"""
import os
import uuid

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.claim import Claim, ClaimDependency
from app.models.embedding import BlockEmbedding
from app.models.paper import IngestStatus, Paper, PaperSourceType
from app.models.reference import Reference
from app.models.structural_block import BlockType, StructuralBlock
from app.services import embedding_service, grobid_client, pdf_fallback, structural_decomposition
from app.services.audit import log_action
from app.services.reference_resolution import resolve_reference
from app.services.sources import arxiv_client, crossref_client
from app.services.tei_parser import TeiSection, parse_tei

settings = get_settings()

# Only these block types plausibly contain extractable formal claims —
# skip calling the LLM on introduction/proof/discussion/etc. to conserve
# the free-tier rate limit (per Stage 3.3's "don't waste LLM calls" principle).
_CLAIM_BEARING_TYPES = {"theorem", "lemma", "result"}


def _set_status(db: Session, paper: Paper, status: IngestStatus, error: str | None = None) -> None:
    paper.status = status
    if error is not None:
        paper.error_message = error
    db.commit()


async def run_ingestion(paper_id: uuid.UUID, db: Session) -> None:
    paper = db.get(Paper, paper_id)
    if paper is None:
        return  # paper was deleted before the background task ran

    try:
        await _fetch_stage(db, paper)
        tei_document = await _parse_stage(db, paper)
        tagged_blocks = await _decompose_stage(db, paper, tei_document)
        await _reference_stage(db, paper, tei_document)
        await _embedding_stage(db, paper, tagged_blocks)

        _set_status(db, paper, IngestStatus.complete)
        log_action(db, user_id=paper.owner_id, action_type="paper_ingested", target_id=str(paper.id))

    except Exception as exc:  # noqa: BLE001 — top-level catch is intentional here
        _set_status(db, paper, IngestStatus.failed, error=str(exc)[:1000])


async def _fetch_stage(db: Session, paper: Paper) -> None:
    _set_status(db, paper, IngestStatus.fetching)

    os.makedirs(settings.upload_dir, exist_ok=True)

    if paper.source_type == PaperSourceType.arxiv:
        meta = await arxiv_client.fetch_arxiv_metadata(paper.source_identifier)
        paper.title = meta.title
        paper.authors = meta.authors
        paper.abstract = meta.abstract
        paper.published_year = meta.published_year
        paper.field = meta.primary_category

        pdf_path = os.path.join(settings.upload_dir, f"{paper.id}.pdf")
        await arxiv_client.download_arxiv_pdf(meta.pdf_url, pdf_path)
        paper.pdf_path = pdf_path

    elif paper.source_type == PaperSourceType.doi:
        meta = await crossref_client.resolve_doi(paper.source_identifier)
        paper.title = meta.title
        paper.authors = meta.authors
        paper.abstract = meta.abstract
        paper.published_year = meta.published_year
        # Note: CrossRef doesn't reliably provide a PDF URL (often paywalled) —
        # a DOI-sourced paper may have no pdf_path, and structural
        # decomposition falls back to abstract-only if so (handled in
        # _parse_stage below).

    elif paper.source_type == PaperSourceType.upload:
        pass  # pdf_path was already set by the router when the file was saved

    db.commit()


async def _parse_stage(db: Session, paper: Paper):
    _set_status(db, paper, IngestStatus.parsing)

    if not paper.pdf_path or not os.path.exists(paper.pdf_path):
        # No PDF available (e.g. DOI with no accessible full text) — build
        # a minimal single-section "document" from just the abstract, so
        # the rest of the pipeline has something to work with.
        from app.services.tei_parser import TeiDocument
        return TeiDocument(
            title=paper.title,
            abstract=paper.abstract,
            authors=paper.authors or [],
            sections=[TeiSection(heading="Abstract", text=paper.abstract or "", sequence=0)]
            if paper.abstract
            else [],
            references=[],
        )

    try:
        tei_xml = await grobid_client.parse_pdf_to_tei(paper.pdf_path)
        paper.raw_tei_xml = tei_xml
        db.commit()
        return parse_tei(tei_xml)
    except grobid_client.GrobidUnavailableError:
        # Fallback: PyMuPDF raw text, wrapped as a single untyped section.
        # Weaker structural decomposition results, but ingestion still
        # completes instead of hard-failing because a Docker container
        # wasn't running.
        from app.services.tei_parser import TeiDocument
        raw_text = pdf_fallback.extract_raw_text(paper.pdf_path)
        return TeiDocument(
            title=paper.title,
            abstract=paper.abstract,
            authors=paper.authors or [],
            sections=[TeiSection(heading=None, text=raw_text, sequence=0)] if raw_text else [],
            references=[],
        )


async def _decompose_stage(db: Session, paper: Paper, tei_document):
    _set_status(db, paper, IngestStatus.decomposing)

    if not tei_document.sections:
        return []

    tagged_blocks = await structural_decomposition.tag_sections(tei_document.sections)

    # Persist structural blocks
    block_rows: dict[int, StructuralBlock] = {}
    for block in tagged_blocks:
        row = StructuralBlock(
            paper_id=paper.id,
            block_type=BlockType(block.block_type),
            sequence=block.sequence,
            title=block.title,
            content=block.content,
        )
        db.add(row)
        block_rows[block.sequence] = row
    db.commit()
    for row in block_rows.values():
        db.refresh(row)

    # Extract claims only from claim-bearing block types
    claim_rows_by_summary: dict[str, Claim] = {}
    pending_dependencies: list[tuple[Claim, list[str]]] = []

    for block in tagged_blocks:
        if block.block_type not in _CLAIM_BEARING_TYPES:
            continue
        extracted = await structural_decomposition.extract_claims(block)
        for claim in extracted:
            row = Claim(
                paper_id=paper.id,
                source_block_id=block_rows[block.sequence].id,
                statement=claim.statement,
            )
            db.add(row)
            db.flush()
            claim_rows_by_summary[claim.statement] = row
            pending_dependencies.append((row, claim.depends_on_summaries))

    db.commit()

    # Best-effort dependency linking: match depends_on_summaries against
    # other claims extracted from THIS paper by substring similarity. This
    # is intentionally simple — cross-paper dependency resolution and
    # fuzzy matching are out of scope for initial ingestion and can be
    # improved later without a schema change.
    for claim_row, summaries in pending_dependencies:
        for summary in summaries:
            for statement, candidate in claim_rows_by_summary.items():
                if candidate.id == claim_row.id:
                    continue
                if summary.lower() in statement.lower() or statement.lower() in summary.lower():
                    db.add(ClaimDependency(claim_id=claim_row.id, depends_on_claim_id=candidate.id))
    db.commit()

    return tagged_blocks


async def _reference_stage(db: Session, paper: Paper, tei_document) -> None:
    for tei_ref in tei_document.references:
        resolved = await resolve_reference(tei_ref)
        db.add(
            Reference(
                paper_id=paper.id,
                raw_citation_text=resolved.raw_citation_text,
                title=resolved.title,
                authors=resolved.authors,
                year=resolved.year,
                doi=resolved.doi,
                abstract=resolved.abstract,
                field=resolved.field,
                resolved_via=resolved.resolved_via,
            )
        )
    db.commit()


async def _embedding_stage(db: Session, paper: Paper, tagged_blocks) -> None:
    _set_status(db, paper, IngestStatus.embedding)

    if not tagged_blocks:
        return

    blocks = (
        db.query(StructuralBlock)
        .filter(StructuralBlock.paper_id == paper.id)
        .order_by(StructuralBlock.sequence)
        .all()
    )
    if not blocks:
        return

    vectors = embedding_service.embed_batch([b.content for b in blocks])
    for block, vector in zip(blocks, vectors):
        db.add(BlockEmbedding(block_id=block.id, embedding=vector))
    db.commit()
