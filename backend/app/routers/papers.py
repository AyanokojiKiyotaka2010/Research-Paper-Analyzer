import os
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.deps import get_current_user
from app.db.session import SessionLocal, get_db
from app.models.claim import Claim, ClaimDependency
from app.models.paper import IngestStatus, Paper, PaperSourceType
from app.models.reference import Reference
from app.models.structural_block import StructuralBlock
from app.models.user import User
from app.schemas.graph import GraphOut
from app.schemas.paper import (
    ClaimOut,
    IngestArxivRequest,
    IngestDoiRequest,
    PaperDetailOut,
    PaperListItem,
    PaperOut,
    ReferenceOut,
    StructuralBlockOut,
)
from app.services.audit import log_action
from app.services.graph_builder import build_dependency_graph, build_reference_graph
from app.services.ingestion_pipeline import run_ingestion
from app.services.sources.arxiv_client import extract_arxiv_id

router = APIRouter(prefix="/papers", tags=["papers"])
settings = get_settings()

_MAX_UPLOAD_BYTES = settings.max_upload_size_mb * 1024 * 1024


def _run_ingestion_in_background(paper_id: uuid.UUID) -> None:
    """
    BackgroundTasks runs after the response is sent, in the same process
    but outside the request's DB session (which closes when the request
    ends) — so a fresh session is opened here rather than reusing the
    request-scoped one from Depends(get_db).
    """
    import asyncio

    db = SessionLocal()
    try:
        asyncio.run(run_ingestion(paper_id, db))
    finally:
        db.close()


@router.post("/ingest/arxiv", response_model=PaperOut, status_code=status.HTTP_202_ACCEPTED)
def ingest_arxiv(
    payload: IngestArxivRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    try:
        clean_id = extract_arxiv_id(payload.arxiv_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc))

    paper = Paper(
        owner_id=user.id,
        source_type=PaperSourceType.arxiv,
        source_identifier=clean_id,
        status=IngestStatus.pending,
    )
    db.add(paper)
    db.commit()
    db.refresh(paper)

    log_action(db, user_id=user.id, action_type="paper_ingest_started", target_id=str(paper.id))
    background_tasks.add_task(_run_ingestion_in_background, paper.id)

    return paper


@router.post("/ingest/doi", response_model=PaperOut, status_code=status.HTTP_202_ACCEPTED)
def ingest_doi(
    payload: IngestDoiRequest,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    paper = Paper(
        owner_id=user.id,
        source_type=PaperSourceType.doi,
        source_identifier=payload.doi,
        status=IngestStatus.pending,
    )
    db.add(paper)
    db.commit()
    db.refresh(paper)

    log_action(db, user_id=user.id, action_type="paper_ingest_started", target_id=str(paper.id))
    background_tasks.add_task(_run_ingestion_in_background, paper.id)

    return paper


@router.post("/ingest/upload", response_model=PaperOut, status_code=status.HTTP_202_ACCEPTED)
async def ingest_upload(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    if file.content_type != "application/pdf":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Only PDF uploads are supported"
        )

    contents = await file.read()
    if len(contents) > _MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File exceeds {settings.max_upload_size_mb}MB limit",
        )

    paper = Paper(
        owner_id=user.id,
        source_type=PaperSourceType.upload,
        source_identifier=file.filename,
        status=IngestStatus.pending,
    )
    db.add(paper)
    db.commit()
    db.refresh(paper)

    os.makedirs(settings.upload_dir, exist_ok=True)
    pdf_path = os.path.join(settings.upload_dir, f"{paper.id}.pdf")
    with open(pdf_path, "wb") as f:
        f.write(contents)
    paper.pdf_path = pdf_path
    db.commit()

    log_action(db, user_id=user.id, action_type="paper_ingest_started", target_id=str(paper.id))
    background_tasks.add_task(_run_ingestion_in_background, paper.id)

    return paper


@router.get("", response_model=list[PaperListItem])
def list_papers(
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    return (
        db.query(Paper)
        .filter(Paper.owner_id == user.id)
        .order_by(Paper.created_at.desc())
        .all()
    )


@router.get("/{paper_id}", response_model=PaperDetailOut)
def get_paper(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    paper = db.get(Paper, paper_id)
    if paper is None or paper.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paper not found")

    blocks = (
        db.query(StructuralBlock)
        .filter(StructuralBlock.paper_id == paper_id)
        .order_by(StructuralBlock.sequence)
        .all()
    )
    claims = db.query(Claim).filter(Claim.paper_id == paper_id).all()
    references = db.query(Reference).filter(Reference.paper_id == paper_id).all()

    claim_deps: dict[uuid.UUID, list[uuid.UUID]] = {}
    if claims:
        claim_ids = [c.id for c in claims]
        deps = db.query(ClaimDependency).filter(ClaimDependency.claim_id.in_(claim_ids)).all()
        for dep in deps:
            claim_deps.setdefault(dep.claim_id, []).append(dep.depends_on_claim_id)

    return PaperDetailOut(
        **PaperOut.model_validate(paper).model_dump(),
        blocks=[StructuralBlockOut.model_validate(b) for b in blocks],
        claims=[
            ClaimOut(
                id=c.id,
                statement=c.statement,
                source_block_id=c.source_block_id,
                depends_on=claim_deps.get(c.id, []),
            )
            for c in claims
        ],
        references=[ReferenceOut.model_validate(r) for r in references],
    )


def _get_owned_paper(db: Session, paper_id: uuid.UUID, user: User) -> Paper:
    paper = db.get(Paper, paper_id)
    if paper is None or paper.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paper not found")
    return paper


@router.get("/{paper_id}/graph/dependencies", response_model=GraphOut)
def get_dependency_graph(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    paper = _get_owned_paper(db, paper_id, user)
    return build_dependency_graph(db, paper.id)


@router.get("/{paper_id}/graph/references", response_model=GraphOut)
def get_reference_graph(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    paper = _get_owned_paper(db, paper_id, user)
    return build_reference_graph(db, paper)


@router.delete("/{paper_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_paper(
    paper_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
):
    paper = db.get(Paper, paper_id)
    if paper is None or paper.owner_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Paper not found")

    if paper.pdf_path and os.path.exists(paper.pdf_path):
        os.remove(paper.pdf_path)

    db.delete(paper)
    db.commit()
    log_action(db, user_id=user.id, action_type="paper_deleted", target_id=str(paper_id))
    return None
