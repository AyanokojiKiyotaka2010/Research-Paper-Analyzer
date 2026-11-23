import uuid

from app.models.claim import Claim, ClaimDependency
from app.models.reference import Reference
from app.models.structural_block import BlockType, StructuralBlock
from app.services.graph_builder import build_dependency_graph, build_reference_graph


class FakePaper:
    def __init__(self):
        self.id = uuid.uuid4()
        self.title = "A Paper on Prime Gaps " * 8
        self.published_year = 2024
        self.field = "math.NT"


def test_empty_paper_gives_empty_graph(db):
    g = build_dependency_graph(db, uuid.uuid4())
    assert g.nodes == [] and g.edges == []


def test_dependency_graph_direction_truncation_and_orphan_filtering(db):
    paper = FakePaper()
    b1 = StructuralBlock(paper_id=paper.id, block_type=BlockType.theorem, sequence=0, title="Theorem 1", content="x")
    b2 = StructuralBlock(paper_id=paper.id, block_type=BlockType.result, sequence=1, title=None, content="y")
    db.add_all([b1, b2])
    db.flush()
    c1 = Claim(paper_id=paper.id, source_block_id=b1.id, statement="Prime gaps are bounded for all large n " * 3)
    c2 = Claim(paper_id=paper.id, source_block_id=b2.id, statement="The bound improves")
    db.add_all([c1, c2])
    db.flush()
    db.add(ClaimDependency(claim_id=c2.id, depends_on_claim_id=c1.id))
    db.add(ClaimDependency(claim_id=c2.id, depends_on_claim_id=uuid.uuid4()))  # points outside the paper
    db.commit()

    g = build_dependency_graph(db, paper.id)
    assert len(g.nodes) == 2 and len(g.edges) == 1
    assert (g.edges[0].source, g.edges[0].target) == (str(c1.id), str(c2.id))
    n1 = next(n for n in g.nodes if n.id == str(c1.id))
    assert n1.data["block_type"] == "theorem" and n1.data["block_title"] == "Theorem 1"
    assert len(n1.label) <= 80 < len(n1.data["statement"])


def test_reference_graph(db):
    paper = FakePaper()
    db.add_all(
        [
            Reference(paper_id=paper.id, title="On Prime Gaps", year=2019, doi="10.1/x", abstract="a " * 500, resolved_via="crossref"),
            Reference(paper_id=paper.id, raw_citation_text="Unknown, 2099. Mystery paper.", resolved_via=None),
        ]
    )
    db.commit()
    g = build_reference_graph(db, paper)
    assert g.nodes[0].kind == "paper" and len(g.nodes) == 3 and len(g.edges) == 2
    assert all(e.source == f"paper:{paper.id}" and e.kind == "cites" for e in g.edges)
    assert len(next(n for n in g.nodes if n.data.get("doi")).data["abstract"]) <= 600
    assert "Mystery" in next(n for n in g.nodes if n.kind == "reference" and n.data["resolved_via"] is None).label
