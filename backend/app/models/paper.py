import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class PaperSourceType(str, enum.Enum):
    arxiv = "arxiv"
    doi = "doi"
    upload = "upload"


class IngestStatus(str, enum.Enum):
    pending = "pending"
    fetching = "fetching"
    parsing = "parsing"
    decomposing = "decomposing"
    embedding = "embedding"
    complete = "complete"
    failed = "failed"


class Paper(Base):
    """
    A single ingested paper. One row exists as soon as ingestion is
    kicked off (status=pending) — fields below fill in as the pipeline
    (fetch -> parse -> decompose -> embed) progresses, so the frontend
    can poll /papers/{id} and show live status instead of a black box.
    """
    __tablename__ = "papers"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    owner_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )

    source_type: Mapped[PaperSourceType] = mapped_column(
        Enum(PaperSourceType, name="paper_source_type"), nullable=False
    )
    source_identifier: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # arXiv ID, DOI, or original uploaded filename — whatever was given at ingest time

    title: Mapped[str | None] = mapped_column(Text, nullable=True)
    authors: Mapped[list | None] = mapped_column(JSONB, nullable=True)  # list[str]
    abstract: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    field: Mapped[str | None] = mapped_column(String(100), nullable=True)
    # best-effort category/field, e.g. arXiv's "math.NT" — used for reference-graph
    # color-coding in Stage 2.6 and for scoping novelty-check retrieval later

    pdf_path: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # where the raw PDF is stored on disk/bucket, if we have one

    raw_tei_xml: Mapped[str | None] = mapped_column(Text, nullable=True)
    # GROBID's full TEI output, kept for re-parsing/debugging without re-fetching

    status: Mapped[IngestStatus] = mapped_column(
        Enum(IngestStatus, name="ingest_status"), default=IngestStatus.pending, nullable=False
    )
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
