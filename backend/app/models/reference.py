import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class Reference(Base):
    """
    One citation edge: `paper_id` --cites--> some external work.
    The cited work is NOT necessarily itself a Paper row — per Stage 2.4,
    we fetch metadata (title/abstract/year) for references via
    CrossRef/Semantic Scholar but don't recursively ingest full papers,
    to stay within free rate limits. If a reference is later ingested
    as its own Paper (e.g. the user explicitly adds it), cited_paper_id
    can be backfilled to link the two.
    """
    __tablename__ = "references"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    paper_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("papers.id", ondelete="CASCADE"), nullable=False, index=True
    )
    cited_paper_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("papers.id", ondelete="SET NULL"), nullable=True, index=True
    )

    raw_citation_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    # the bibliography entry as GROBID extracted it, before resolution

    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    authors: Mapped[str | None] = mapped_column(Text, nullable=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    doi: Mapped[str | None] = mapped_column(String(255), nullable=True)
    abstract: Mapped[str | None] = mapped_column(Text, nullable=True)
    field: Mapped[str | None] = mapped_column(String(100), nullable=True)

    resolved_via: Mapped[str | None] = mapped_column(String(50), nullable=True)
    # "crossref" / "semantic_scholar" / null if unresolved

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
