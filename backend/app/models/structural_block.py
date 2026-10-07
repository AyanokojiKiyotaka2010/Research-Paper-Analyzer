import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class BlockType(str, enum.Enum):
    abstract = "abstract"
    introduction = "introduction"
    definition = "definition"
    theorem = "theorem"
    lemma = "lemma"
    proof = "proof"
    result = "result"
    discussion = "discussion"
    reference_list = "reference_list"
    other = "other"


class StructuralBlock(Base):
    """
    One segment of a paper's structural decomposition (Stage 2.3):
    Abstract, a specific Theorem, its Proof, etc. LLM-tagged by type.
    Order within the paper is preserved via `sequence`, so the original
    reading order can be reconstructed regardless of insertion order.
    """
    __tablename__ = "structural_blocks"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    paper_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("papers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    block_type: Mapped[BlockType] = mapped_column(Enum(BlockType, name="block_type"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    # position within the paper, 0-indexed — for reconstructing reading order

    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    # e.g. "Theorem 3.2" if the paper labels it, else null
    content: Mapped[str] = mapped_column(Text, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
