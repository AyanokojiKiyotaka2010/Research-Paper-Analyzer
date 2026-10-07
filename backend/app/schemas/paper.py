import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from app.models.paper import IngestStatus, PaperSourceType


class IngestArxivRequest(BaseModel):
    arxiv_id: str = Field(min_length=1, description="arXiv ID or full arxiv.org URL")


class IngestDoiRequest(BaseModel):
    doi: str = Field(min_length=1)


class PaperOut(BaseModel):
    id: uuid.UUID
    source_type: PaperSourceType
    source_identifier: str | None
    title: str | None
    authors: list[str] | None
    abstract: str | None
    published_year: int | None
    field: str | None
    status: IngestStatus
    error_message: str | None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class PaperListItem(BaseModel):
    """Lighter-weight shape for list views — omits abstract/error detail."""
    id: uuid.UUID
    source_type: PaperSourceType
    title: str | None
    published_year: int | None
    field: str | None
    status: IngestStatus
    created_at: datetime

    model_config = {"from_attributes": True}


class StructuralBlockOut(BaseModel):
    id: uuid.UUID
    block_type: str
    sequence: int
    title: str | None
    content: str

    model_config = {"from_attributes": True}


class ClaimOut(BaseModel):
    id: uuid.UUID
    statement: str
    source_block_id: uuid.UUID
    depends_on: list[uuid.UUID] = []

    model_config = {"from_attributes": True}


class ReferenceOut(BaseModel):
    id: uuid.UUID
    title: str | None
    authors: str | None
    year: int | None
    doi: str | None
    field: str | None
    resolved_via: str | None

    model_config = {"from_attributes": True}


class PaperDetailOut(PaperOut):
    blocks: list[StructuralBlockOut] = []
    claims: list[ClaimOut] = []
    references: list[ReferenceOut] = []
