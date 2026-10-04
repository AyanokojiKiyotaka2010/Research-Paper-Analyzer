"""
Single reusable logging utility. Every future service (ingestion,
novelty-check, recheck/monitoring) should call log_action() instead of
reinventing logging — this is what makes audit_log double as the
personal research ledger for free.

Usage:
    from app.services.audit import log_action
    log_action(db, user_id=user.id, action_type="paper_ingested", target_id=str(paper.id))
"""
import uuid

from sqlalchemy.orm import Session

from app.models.audit_log import AuditLog


def log_action(
    db: Session,
    *,
    user_id: uuid.UUID,
    action_type: str,
    target_id: str | None = None,
    extra_data: dict | None = None,
) -> AuditLog:
    entry = AuditLog(
        user_id=user_id,
        action_type=action_type,
        target_id=target_id,
        extra_data=extra_data,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry
