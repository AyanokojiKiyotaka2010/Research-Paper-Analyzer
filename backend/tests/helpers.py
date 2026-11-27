"""Small builders shared by the novelty tests."""
import uuid

from app.models.embedding import BlockEmbedding
from app.models.paper import IngestStatus, Paper, PaperSourceType
from app.models.structural_block import BlockType, StructuralBlock

EMBED_DIM = 384


def vec(*pairs: tuple[int, float]) -> list[float]:
    """A 384-d vector that is zero except at the given (index, value) pairs."""
    v = [0.0] * EMBED_DIM
    for index, value in pairs:
        v[index] = value
    return v


def make_paper(db, owner_id, *, title="A corpus paper", status=IngestStatus.complete,
               source_type=PaperSourceType.arxiv, source_identifier="2401.00001",
               abstract="An abstract about primes.", authors=None, year=2024) -> Paper:
    paper = Paper(
        id=uuid.uuid4(), owner_id=owner_id, source_type=source_type, source_identifier=source_identifier,
        title=title, abstract=abstract, authors=authors or ["A. Author"], published_year=year, status=status,
    )
    db.add(paper)
    db.commit()
    return paper


def add_block(db, paper, sequence, text, vector, block_type=BlockType.theorem, title=None) -> StructuralBlock:
    block = StructuralBlock(paper_id=paper.id, block_type=block_type, sequence=sequence, title=title, content=text)
    db.add(block)
    db.flush()
    db.add(BlockEmbedding(block_id=block.id, embedding=vector))
    db.commit()
    return block
