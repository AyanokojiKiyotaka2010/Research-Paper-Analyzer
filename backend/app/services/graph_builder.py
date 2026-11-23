"""
Stage 2.6 — builds the node/edge JSON the frontend graph views render.
Reads only data Stage 2 already stored (claims, dependencies, references);
no new extraction and no external calls happen here.
"""
import uuid

from sqlalchemy.orm import Session

from app.models.claim import Claim, ClaimDependency
from app.models.paper import Paper
from app.models.reference import Reference
from app.models.structural_block import StructuralBlock
from app.schemas.graph import GraphEdge, GraphNode, GraphOut

_LABEL_MAX = 80
_ABSTRACT_MAX = 600


def _short(text: str | None, limit: int) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _enum_value(value) -> str:
    return getattr(value, "value", str(value))


def build_dependency_graph(db: Session, paper_id: uuid.UUID) -> GraphOut:
    """
    Nodes are claims. An edge points from the claim that is depended on to
    the claim that depends on it, so arrows read in proof order
    (supporting claim -> claim it supports).
    """
    claims = db.query(Claim).filter(Claim.paper_id == paper_id).all()
    if not claims:
        return GraphOut()

    blocks = {
        b.id: b
        for b in db.query(StructuralBlock).filter(StructuralBlock.paper_id == paper_id).all()
    }
    claim_ids = {c.id for c in claims}

    nodes = []
    for claim in claims:
        block = blocks.get(claim.source_block_id)
        nodes.append(
            GraphNode(
                id=str(claim.id),
                label=_short(claim.statement, _LABEL_MAX),
                kind="claim",
                data={
                    "statement": claim.statement,
                    "block_type": _enum_value(block.block_type) if block else "other",
                    "block_title": block.title if block else None,
                    "block_sequence": block.sequence if block else None,
                },
            )
        )

    deps = db.query(ClaimDependency).filter(ClaimDependency.claim_id.in_(claim_ids)).all()
    edges = [
        GraphEdge(
            id=str(dep.id),
            source=str(dep.depends_on_claim_id),
            target=str(dep.claim_id),
            kind="supports",
        )
        for dep in deps
        if dep.depends_on_claim_id in claim_ids
    ]
    return GraphOut(nodes=nodes, edges=edges)


def build_reference_graph(db: Session, paper: Paper) -> GraphOut:
    """
    Depth-1 citation graph: this paper at the center, one node per stored
    reference. Deeper levels would need extra Semantic Scholar calls per
    reference, which Stage 2.4 deliberately avoids (free rate limits).
    """
    center_id = f"paper:{paper.id}"
    nodes = [
        GraphNode(
            id=center_id,
            label=_short(paper.title or "This paper", _LABEL_MAX),
            kind="paper",
            data={
                "title": paper.title,
                "year": paper.published_year,
                "field": paper.field,
            },
        )
    ]
    edges = []

    refs = db.query(Reference).filter(Reference.paper_id == paper.id).all()
    for ref in refs:
        label = ref.title or _short(ref.raw_citation_text, 60) or "(unresolved reference)"
        nodes.append(
            GraphNode(
                id=str(ref.id),
                label=_short(label, _LABEL_MAX),
                kind="reference",
                data={
                    "title": ref.title,
                    "authors": ref.authors,
                    "year": ref.year,
                    "doi": ref.doi,
                    "field": ref.field,
                    "abstract": _short(ref.abstract, _ABSTRACT_MAX) if ref.abstract else None,
                    "resolved_via": ref.resolved_via,
                },
            )
        )
        edges.append(
            GraphEdge(id=f"{center_id}->{ref.id}", source=center_id, target=str(ref.id), kind="cites")
        )
    return GraphOut(nodes=nodes, edges=edges)
