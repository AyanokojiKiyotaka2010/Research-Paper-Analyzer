import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.deps import get_current_user
from app.db.session import SessionLocal, get_db
from app.models.novelty import CheckStatus, NoveltyCandidate, NoveltyCheck
from app.models.user import User
from app.schemas.novelty import (
    CandidateOut, NoveltyCheckCreate, NoveltyCheckDetailOut, NoveltyCheckListItem, NoveltyCheckOut,
)
from app.services.audit import log_action
from app.services.novelty.pipeline import run_novelty_check

router = APIRouter(prefix="/ideas", tags=["ideas"])

_IN_PROGRESS = [s.value for s in CheckStatus if s not in (CheckStatus.complete, CheckStatus.failed)]
# A check that has not moved for this long is assumed dead (e.g. the server restarted mid-run)
# and no longer blocks starting a new one.
_STALE_AFTER = timedelta(minutes=30)
_VERDICTS = {"CONFIRMED_OVERLAP", "RESULT_OVERLAP_METHOD_DIFFERS", "PARTIAL_OVERLAP", "NO_OVERLAP_FOUND", "INCONCLUSIVE"}


def _run_check_in_background(check_id: uuid.UUID) -> None:
    """Fresh DB session: the request-scoped one is closed once the response is sent."""
    import asyncio

    db = SessionLocal()
    try:
        asyncio.run(run_novelty_check(check_id, db))
    finally:
        db.close()


def _get_owned(db: Session, check_id: uuid.UUID, user: User) -> NoveltyCheck:
    check = db.get(NoveltyCheck, check_id)
    if check is None or check.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Check not found")
    return check


@router.post("/check", response_model=NoveltyCheckOut, status_code=status.HTTP_202_ACCEPTED)
def start_check(
    payload: NoveltyCheckCreate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    cutoff = datetime.now(timezone.utc) - _STALE_AFTER
    running = (
        db.query(NoveltyCheck)
        .filter(NoveltyCheck.owner_id == user.id, NoveltyCheck.status.in_(_IN_PROGRESS), NoveltyCheck.updated_at > cutoff)
        .count()
    )
    if running:
        # Each check spends several calls from a small free-tier Gemini quota.
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A novelty check is already running. Wait for it to finish before starting another.",
        )

    check = NoveltyCheck(owner_id=user.id, idea_text=payload.idea_text.strip(), status=CheckStatus.pending.value)
    db.add(check)
    db.commit()
    db.refresh(check)

    log_action(db, user_id=user.id, action_type="idea_check_started", target_id=str(check.id))
    background_tasks.add_task(_run_check_in_background, check.id)
    return check


@router.get("/checks", response_model=list[NoveltyCheckListItem])
def list_checks(
    since: date | None = Query(None, description="only checks created on/after this date"),
    until: date | None = Query(None, description="only checks created on/before this date"),
    verdict: str | None = Query(None),
    q: str | None = Query(None, max_length=200, description="text to look for in the idea"),
    limit: int = Query(50, ge=1, le=200),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    """The personal research ledger: everything you have checked, filterable."""
    if verdict is not None and verdict not in _VERDICTS:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"verdict must be one of {sorted(_VERDICTS)}")

    query = db.query(NoveltyCheck).filter(NoveltyCheck.owner_id == user.id)
    if since:
        query = query.filter(NoveltyCheck.created_at >= datetime.combine(since, datetime.min.time(), tzinfo=timezone.utc))
    if until:
        query = query.filter(NoveltyCheck.created_at < datetime.combine(until + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc))
    if verdict:
        query = query.filter(NoveltyCheck.overall_verdict == verdict)
    if q:
        query = query.filter(NoveltyCheck.idea_text.icontains(q, autoescape=True))

    return [
        NoveltyCheckListItem(
            id=c.id,
            idea_preview=" ".join(c.idea_text.split())[:200],
            status=c.status,
            overall_verdict=c.overall_verdict,
            confidence=c.confidence,
            created_at=c.created_at,
        )
        for c in query.order_by(NoveltyCheck.created_at.desc()).limit(limit).all()
    ]


@router.get("/checks/{check_id}", response_model=NoveltyCheckDetailOut)
def get_check(check_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check = _get_owned(db, check_id, user)
    candidates = (
        db.query(NoveltyCandidate).filter(NoveltyCandidate.check_id == check.id).order_by(NoveltyCandidate.rank).all()
    )
    return NoveltyCheckDetailOut(
        **NoveltyCheckOut.model_validate(check).model_dump(),
        candidates=[CandidateOut.model_validate(c) for c in candidates],
    )


@router.delete("/checks/{check_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_check(check_id: uuid.UUID, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    check = _get_owned(db, check_id, user)
    db.delete(check)
    db.commit()
    log_action(db, user_id=user.id, action_type="idea_check_deleted", target_id=str(check_id))
    return None
