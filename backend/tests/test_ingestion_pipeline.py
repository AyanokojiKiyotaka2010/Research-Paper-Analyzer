"""Stage 2 orchestration against a real (SQLite) session; external services mocked."""
import asyncio
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.audit_log import AuditLog
from app.models.claim import Claim, ClaimDependency
from app.models.embedding import BlockEmbedding
from app.models.paper import IngestStatus, Paper, PaperSourceType
from app.models.reference import Reference
from app.models.structural_block import BlockType, StructuralBlock
from app.services import grobid_client, ingestion_pipeline as pipeline
from app.services.sources.arxiv_client import ArxivMetadata
from app.services.sources.crossref_client import CrossrefMetadata
from app.services.structural_decomposition import ExtractedClaim, TaggedBlock
from test_tei_parser import SAMPLE as SAMPLE_TEI

P = "app.services.ingestion_pipeline"


def _paper(db, source_type=PaperSourceType.arxiv, **kw):
    paper = Paper(owner_id=uuid.uuid4(), source_type=source_type, source_identifier="1706.03762", status=IngestStatus.pending, **kw)
    db.add(paper)
    db.commit()
    return paper


def run(coro):
    return asyncio.run(coro)


# ---------- orchestration control flow ----------

def test_missing_paper_returns_silently(db):
    run(pipeline.run_ingestion(uuid.uuid4(), db))


def test_stage_failure_marks_paper_failed_with_message(db):
    paper = _paper(db)
    with patch(f"{P}._fetch_stage", AsyncMock(side_effect=RuntimeError("arXiv API down"))):
        run(pipeline.run_ingestion(paper.id, db))
    db.refresh(paper)
    assert paper.status == IngestStatus.failed and "arXiv API down" in paper.error_message


def test_success_marks_complete_and_writes_audit_row(db):
    paper = _paper(db)
    stages = {n: AsyncMock() for n in ("_fetch_stage", "_reference_stage", "_embedding_stage")}
    with patch(f"{P}._fetch_stage", stages["_fetch_stage"]), \
         patch(f"{P}._parse_stage", AsyncMock(return_value=MagicMock(sections=[]))), \
         patch(f"{P}._decompose_stage", AsyncMock(return_value=[])), \
         patch(f"{P}._reference_stage", stages["_reference_stage"]), \
         patch(f"{P}._embedding_stage", stages["_embedding_stage"]):
        run(pipeline.run_ingestion(paper.id, db))
    db.refresh(paper)
    assert paper.status == IngestStatus.complete
    assert db.query(AuditLog).filter_by(action_type="paper_ingested", target_id=str(paper.id)).count() == 1


# ---------- fetch stage ----------

def test_fetch_arxiv_populates_metadata_and_saves_pdf(db, tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline.settings, "upload_dir", str(tmp_path))
    paper = _paper(db)
    meta = ArxivMetadata("1706.03762", "Attention Is All You Need", ["A. Vaswani"], "Abstract text", 2017, "cs.CL", "http://x/pdf")

    async def fake_download(url, dest):
        open(dest, "wb").write(b"%PDF")

    with patch(f"{P}.arxiv_client.fetch_arxiv_metadata", AsyncMock(return_value=meta)), \
         patch(f"{P}.arxiv_client.download_arxiv_pdf", fake_download):
        run(pipeline._fetch_stage(db, paper))
    assert (paper.title, paper.published_year, paper.field) == ("Attention Is All You Need", 2017, "cs.CL")
    assert paper.pdf_path and open(paper.pdf_path, "rb").read() == b"%PDF"


def test_fetch_doi_populates_metadata_without_pdf(db, tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline.settings, "upload_dir", str(tmp_path))
    paper = _paper(db, PaperSourceType.doi)
    meta = CrossrefMetadata(doi="10.1/x", title="DOI Paper", authors=["B"], abstract="abs", published_year=2020)
    with patch(f"{P}.crossref_client.resolve_doi", AsyncMock(return_value=meta)):
        run(pipeline._fetch_stage(db, paper))
    assert paper.title == "DOI Paper" and paper.pdf_path is None


# ---------- parse stage ----------

def test_parse_without_pdf_falls_back_to_abstract_only(db):
    paper = _paper(db, title="T", abstract="Only an abstract.")
    doc = run(pipeline._parse_stage(db, paper))
    assert [s.text for s in doc.sections] == ["Only an abstract."] and doc.references == []


def test_parse_uses_grobid_and_stores_tei(db, tmp_path):
    pdf = tmp_path / "p.pdf"
    pdf.write_bytes(b"%PDF")
    paper = _paper(db, pdf_path=str(pdf))
    with patch(f"{P}.grobid_client.parse_pdf_to_tei", AsyncMock(return_value=SAMPLE_TEI)):
        doc = run(pipeline._parse_stage(db, paper))
    assert paper.raw_tei_xml == SAMPLE_TEI
    assert len(doc.sections) == 3 and len(doc.references) == 2


def test_parse_falls_back_to_pymupdf_when_grobid_is_down(db, tmp_path):
    pdf = tmp_path / "p.pdf"
    pdf.write_bytes(b"%PDF")
    paper = _paper(db, pdf_path=str(pdf))
    with patch(f"{P}.grobid_client.parse_pdf_to_tei", AsyncMock(side_effect=grobid_client.GrobidUnavailableError("down"))), \
         patch(f"{P}.pdf_fallback.extract_raw_text", return_value="raw pdf text"):
        doc = run(pipeline._parse_stage(db, paper))
    assert [s.text for s in doc.sections] == ["raw pdf text"] and doc.references == []


# ---------- decompose stage ----------

def test_decompose_persists_blocks_and_only_extracts_claims_from_claim_bearing_types(db):
    paper = _paper(db)
    tagged = [
        TaggedBlock("definition", "Def 1", "A prime gap is...", 0),
        TaggedBlock("theorem", "Theorem 1", "Gaps are bounded.", 1),
        TaggedBlock("proof", None, "Proof...", 2),
    ]
    extract = AsyncMock(return_value=[ExtractedClaim("Prime gaps are bounded", 1, [])])
    with patch(f"{P}.structural_decomposition.tag_sections", AsyncMock(return_value=tagged)), \
         patch(f"{P}.structural_decomposition.extract_claims_batch", extract):
        run(pipeline._decompose_stage(db, paper, MagicMock(sections=[object()])))
    assert extract.call_count == 1  # one batched call
    sent = extract.call_args.args[0]
    assert [b.block_type for b in sent] == ["theorem"]  # definition and proof are not sent
    assert db.query(StructuralBlock).filter_by(paper_id=paper.id).count() == 3
    assert db.query(Claim).filter_by(paper_id=paper.id).count() == 1


def test_decompose_links_dependencies_in_the_right_direction(db):
    paper = _paper(db)
    tagged = [TaggedBlock("theorem", "Theorem 1", "...", 0), TaggedBlock("theorem", "Theorem 2", "...", 1)]
    claims = [
        ExtractedClaim("prime gaps are bounded for large n", 0, []),
        ExtractedClaim("the bound improves asymptotically", 1, ["prime gaps are bounded"]),
    ]
    with patch(f"{P}.structural_decomposition.tag_sections", AsyncMock(return_value=tagged)), \
         patch(f"{P}.structural_decomposition.extract_claims_batch", AsyncMock(return_value=claims)):
        run(pipeline._decompose_stage(db, paper, MagicMock(sections=[object(), object()])))
    deps = db.query(ClaimDependency).all()
    assert len(deps) == 1
    first = db.query(Claim).filter(Claim.statement.like("%bounded for large%")).one()
    second = db.query(Claim).filter(Claim.statement.like("%improves%")).one()
    assert (deps[0].claim_id, deps[0].depends_on_claim_id) == (second.id, first.id)


def test_decompose_with_no_sections_is_a_noop(db):
    paper = _paper(db)
    assert run(pipeline._decompose_stage(db, paper, MagicMock(sections=[]))) == []


# ---------- embedding stage ----------

def test_embedding_stage_stores_one_vector_per_block(db):
    paper = _paper(db)
    db.add_all([StructuralBlock(paper_id=paper.id, block_type=BlockType.other, sequence=i, content=f"block {i}") for i in range(3)])
    db.commit()
    with patch(f"{P}.embedding_service.embed_batch", lambda texts: [[0.1] * 384 for _ in texts]):
        run(pipeline._embedding_stage(db, paper, [object()]))
    assert db.query(BlockEmbedding).count() == 3
    assert paper.status == IngestStatus.embedding


# ---------- the whole pipeline, external boundaries mocked ----------

def test_full_pipeline_end_to_end(db, tmp_path, monkeypatch):
    monkeypatch.setattr(pipeline.settings, "upload_dir", str(tmp_path))
    paper = _paper(db)
    meta = ArxivMetadata("1706.03762", "Sample Paper", ["Jane Doe"], "Abstract", 2024, "math.NT", "http://x/pdf")

    async def fake_download(url, dest):
        open(dest, "wb").write(b"%PDF")

    async def fake_gemini(prompt, **kw):
        if "extracting formal" in prompt:
            return [{"block_sequence": 1, "statement": "Gaps are bounded for large n", "depends_on_summaries": []}]
        return [{"block_type": "introduction", "title": None}, {"block_type": "theorem", "title": "Theorem 1"}, {"block_type": "other", "title": None}]

    hit = CrossrefMetadata(doi="10.1234/example.2019", title="On Prime Gaps", authors=["Alice Johnson"], abstract="abs", published_year=2019)
    cr = "app.services.reference_resolution.crossref_client"
    ss = "app.services.reference_resolution.semantic_scholar_client"

    with patch(f"{P}.arxiv_client.fetch_arxiv_metadata", AsyncMock(return_value=meta)), \
         patch(f"{P}.arxiv_client.download_arxiv_pdf", fake_download), \
         patch(f"{P}.grobid_client.parse_pdf_to_tei", AsyncMock(return_value=SAMPLE_TEI)), \
         patch("app.services.structural_decomposition.generate_json", fake_gemini), \
         patch(f"{cr}.resolve_doi", AsyncMock(return_value=hit)), \
         patch(f"{cr}.search_by_title", AsyncMock(return_value=[])), \
         patch(f"{ss}.search_by_title", AsyncMock(return_value=[])), \
         patch(f"{P}.embedding_service.embed_batch", lambda texts: [[0.0] * 384 for _ in texts]):
        run(pipeline.run_ingestion(paper.id, db))

    db.refresh(paper)
    assert paper.status == IngestStatus.complete, paper.error_message
    assert db.query(StructuralBlock).filter_by(paper_id=paper.id).count() == 3
    assert db.query(Claim).filter_by(paper_id=paper.id).count() == 1  # only the theorem block
    refs = db.query(Reference).filter_by(paper_id=paper.id).all()
    assert len(refs) == 2 and sorted(r.resolved_via or "none" for r in refs) == ["crossref", "none"]
    assert db.query(BlockEmbedding).count() == 3
