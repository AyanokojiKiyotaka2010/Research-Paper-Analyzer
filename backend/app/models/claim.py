import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class Claim(Base):
    """
    A formal claim extracted from a structural block (typically a
    Theorem/Lemma/Result block) — {statement, depends_on, proves} from
    Stage 2.3. The dependency graph itself is stored as edges in
    ClaimDependency below, so "what feeds what" is queryable without
    parsing JSON blobs.
    """
    __tablename__ = "claims"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    paper_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("papers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    source_block_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        ForeignKey("structural_blocks.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    # the claim in the LLM's own concise restatement, not a verbatim quote

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class ClaimDependency(Base):
    """
    Directed edge in the claim dependency graph: `claim_id` depends on
    `depends_on_claim_id` (e.g. a Theorem depends on a Definition, a
    Result depends on a Theorem). This is what Stage 2.6's dependency
    graph view renders.
    """
    __tablename__ = "claim_dependencies"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    claim_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("claims.id", ondelete="CASCADE"), nullable=False, index=True
    )
    depends_on_claim_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("claims.id", ondelete="CASCADE"), nullable=False, index=True
    )
