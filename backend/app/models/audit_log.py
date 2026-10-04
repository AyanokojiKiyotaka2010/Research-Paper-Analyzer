import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PG_UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.session import Base


class AuditLog(Base):
    """
    Generic action log. Every paper ingest, idea check, and future action
    writes one row here via app.services.audit.log_action(). This table
    doubles as the personal research ledger referenced in Stage 3.6/4 of
    the pipeline — designed generically now so no migration is needed
    when Novelty-Check and Recheck/Monitoring land later.
    """
    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action_type: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    # e.g. "user_registered", "paper_ingested", "idea_checked", "idea_watch_added"
    target_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    # free-form id of whatever the action acted on (paper id, idea id, etc.)
    extra_data: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
