import enum
import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class CheckStatus(str, enum.Enum):
    pending = "pending"
    fingerprinting = "fingerprinting"
    retrieving = "retrieving"
    ranking = "ranking"
    comparing = "comparing"
    complete = "complete"
    failed = "failed"


class Verdict(str, enum.Enum):
    """
    The four graded outcomes from the pipeline doc (Stage 3.5), plus
    INCONCLUSIVE for when the check could not actually examine anything
    (every source failed, or no comparison succeeded). Reporting
    NO_OVERLAP_FOUND in that situation would be a false reassurance.
    """
    CONFIRMED_OVERLAP = "CONFIRMED_OVERLAP"
    RESULT_OVERLAP_METHOD_DIFFERS = "RESULT_OVERLAP_METHOD_DIFFERS"
    PARTIAL_OVERLAP = "PARTIAL_OVERLAP"
    NO_OVERLAP_FOUND = "NO_OVERLAP_FOUND"
    INCONCLUSIVE = "INCONCLUSIVE"


# Status/verdict/confidence are stored as plain strings (validated in Python)
# rather than database enums, so adding a value later never needs an ALTER TYPE.

class NoveltyCheck(Base):
    """
    One idea check — and, because every check is stored with its date, idea
    text, verdict and sources, this table IS the personal research ledger
    (Stage 3.6). Fields fill in as the pipeline advances so the frontend can
    poll and show progress.
    """
    __tablename__ = "novelty_checks"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    owner_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    idea_text: Mapped[str] = mapped_column(Text, nullable=False)
    fingerprint: Mapped[dict | None] = mapped_column(JSONB, nullable=True)

    status: Mapped[str] = mapped_column(String(20), default=CheckStatus.pending.value, nullable=False, index=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    overall_verdict: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    confidence: Mapped[str | None] = mapped_column(String(20), nullable=True)  # low | moderate | high
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_notes: Mapped[list | None] = mapped_column(JSONB, nullable=True)  # "what would change this verdict"
    sources_report: Mapped[list | None] = mapped_column(JSONB, nullable=True)  # which sources were searched, and how it went

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NoveltyCandidate(Base):
    """A paper that was compared against the idea, with the comparison outcome."""
    __tablename__ = "novelty_candidates"

    id: Mapped[uuid.UUID] = mapped_column(PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    check_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("novelty_checks.id", ondelete="CASCADE"), nullable=False, index=True
    )
    rank: Mapped[int] = mapped_column(Integer, nullable=False)

    title: Mapped[str] = mapped_column(Text, nullable=False)
    authors: Mapped[list | None] = mapped_column(JSONB, nullable=True)
    year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    arxiv_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    doi: Mapped[str | None] = mapped_column(String(255), nullable=True)
    semantic_scholar_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    corpus_paper_id: Mapped[uuid.UUID | None] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("papers.id", ondelete="SET NULL"), nullable=True
    )
    sources: Mapped[list | None] = mapped_column(JSONB, nullable=True)  # ["arxiv", "semantic_scholar", "corpus"]
    abstract: Mapped[str | None] = mapped_column(Text, nullable=True)

    # What the comparison could actually see: "abstract_only" or "corpus_full_text".
    evidence_level: Mapped[str] = mapped_column(String(30), nullable=False, default="abstract_only")
    lexical_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    embedding_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    combined_score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)

    compared: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    relation: Mapped[str | None] = mapped_column(String(40), nullable=True)
    confidence: Mapped[str | None] = mapped_column(String(20), nullable=True)
    mapping: Mapped[str | None] = mapped_column(Text, nullable=True)
    differences: Mapped[str | None] = mapped_column(Text, nullable=True)
    evidence_quote: Mapped[str | None] = mapped_column(Text, nullable=True)
    quote_verified: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    verification_hint: Mapped[str | None] = mapped_column(Text, nullable=True)
    comparison_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    # why a candidate was not compared, or why a claimed relation was downgraded

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
