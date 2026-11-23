"""Phase 2/3: paper endpoints — ingest kickoff, ownership isolation, detail, graphs, delete."""
import uuid

from app.models.claim import Claim, ClaimDependency
from app.models.paper import IngestStatus, Paper, PaperSourceType
from app.models.reference import Reference
from app.models.structural_block import BlockType, StructuralBlock


def _seed_complete_paper(db, owner_id):
    paper = Paper(
        owner_id=uuid.UUID(owner_id),
        source_type=PaperSourceType.arxiv,
        source_identifier="2401.00001",
        title="Seeded Paper",
        authors=["A. Author"],
        abstract="An abstract.",
        published_year=2024,
        status=IngestStatus.complete,
    )
    db.add(paper)
    db.flush()
    b1 = StructuralBlock(paper_id=paper.id, block_type=BlockType.theorem, sequence=0, title="Theorem 1", content="T1")
    b2 = StructuralBlock(paper_id=paper.id, block_type=BlockType.result, sequence=1, title=None, content="R1")
    db.add_all([b1, b2])
    db.flush()
    c1 = Claim(paper_id=paper.id, source_block_id=b1.id, statement="Gaps are bounded")
    c2 = Claim(paper_id=paper.id, source_block_id=b2.id, statement="Bound is tight")
    db.add_all([c1, c2])
    db.flush()
    db.add(ClaimDependency(claim_id=c2.id, depends_on_claim_id=c1.id))
    db.add(Reference(paper_id=paper.id, title="Ref One", year=2019, field="Mathematics", resolved_via="crossref"))
    db.commit()
    return paper


def test_ingest_arxiv_creates_pending_paper(client, make_user):
    headers, _, _ = make_user()
    r = client.post("/papers/ingest/arxiv", json={"arxiv_id": "https://arxiv.org/abs/1706.03762v5"}, headers=headers)
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "pending"
    assert body["source_identifier"] == "1706.03762v5"


def test_ingest_arxiv_rejects_bad_id(client, make_user):
    headers, _, _ = make_user()
    r = client.post("/papers/ingest/arxiv", json={"arxiv_id": "not an id"}, headers=headers)
    assert r.status_code == 400


def test_ingest_doi_creates_pending_paper(client, make_user):
    headers, _, _ = make_user()
    r = client.post("/papers/ingest/doi", json={"doi": "10.1000/xyz123"}, headers=headers)
    assert r.status_code == 202
    assert r.json()["source_type"] == "doi"


def test_upload_accepts_pdf_and_stores_file(client, make_user, tmp_path, monkeypatch):
    from app.routers import papers as papers_router

    monkeypatch.setattr(papers_router.settings, "upload_dir", str(tmp_path))
    headers, _, _ = make_user()
    r = client.post(
        "/papers/ingest/upload",
        files={"file": ("paper.pdf", b"%PDF-1.4 fake", "application/pdf")},
        headers=headers,
    )
    assert r.status_code == 202, r.text
    assert (tmp_path / f"{r.json()['id']}.pdf").read_bytes() == b"%PDF-1.4 fake"


def test_upload_rejects_non_pdf_and_oversize(client, make_user, tmp_path, monkeypatch):
    from app.routers import papers as papers_router

    monkeypatch.setattr(papers_router.settings, "upload_dir", str(tmp_path))
    headers, _, _ = make_user()
    bad_type = client.post("/papers/ingest/upload", files={"file": ("a.txt", b"hi", "text/plain")}, headers=headers)
    assert bad_type.status_code == 400

    monkeypatch.setattr(papers_router, "_MAX_UPLOAD_BYTES", 10)
    too_big = client.post(
        "/papers/ingest/upload", files={"file": ("big.pdf", b"x" * 50, "application/pdf")}, headers=headers
    )
    assert too_big.status_code == 413


def test_list_and_detail_return_seeded_data(client, make_user, db):
    headers, _, user_id = make_user()
    paper = _seed_complete_paper(db, user_id)

    listing = client.get("/papers", headers=headers)
    assert [p["id"] for p in listing.json()] == [str(paper.id)]

    detail = client.get(f"/papers/{paper.id}", headers=headers).json()
    assert detail["title"] == "Seeded Paper"
    assert [b["sequence"] for b in detail["blocks"]] == [0, 1]
    assert len(detail["claims"]) == 2
    dependent = next(c for c in detail["claims"] if c["statement"] == "Bound is tight")
    assert len(dependent["depends_on"]) == 1
    assert detail["references"][0]["title"] == "Ref One"


def test_users_cannot_see_each_others_papers(client, make_user, db):
    headers_a, _, user_a = make_user()
    headers_b, _, _ = make_user()
    paper = _seed_complete_paper(db, user_a)

    assert client.get("/papers", headers=headers_b).json() == []
    for path in ("", "/graph/dependencies", "/graph/references"):
        assert client.get(f"/papers/{paper.id}{path}", headers=headers_b).status_code == 404
    assert client.delete(f"/papers/{paper.id}", headers=headers_b).status_code == 404
    # owner is unaffected
    assert client.get(f"/papers/{paper.id}", headers=headers_a).status_code == 200


def test_graph_endpoints(client, make_user, db):
    headers, _, user_id = make_user()
    paper = _seed_complete_paper(db, user_id)

    dep = client.get(f"/papers/{paper.id}/graph/dependencies", headers=headers).json()
    assert len(dep["nodes"]) == 2 and len(dep["edges"]) == 1
    edge = dep["edges"][0]
    by_id = {n["id"]: n for n in dep["nodes"]}
    assert by_id[edge["source"]]["data"]["statement"] == "Gaps are bounded"  # supporting claim
    assert by_id[edge["target"]]["data"]["statement"] == "Bound is tight"    # dependent claim

    refs = client.get(f"/papers/{paper.id}/graph/references", headers=headers).json()
    assert [n["kind"] for n in refs["nodes"]] == ["paper", "reference"]
    assert refs["edges"][0]["kind"] == "cites"


def test_delete_paper_removes_it_and_its_file(client, make_user, db, tmp_path):
    headers, _, user_id = make_user()
    paper = _seed_complete_paper(db, user_id)
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(b"pdf")
    paper.pdf_path = str(pdf)
    db.commit()

    assert client.delete(f"/papers/{paper.id}", headers=headers).status_code == 204
    assert not pdf.exists()
    assert client.get(f"/papers/{paper.id}", headers=headers).status_code == 404
