import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class NoveltyCheckCreate(BaseModel):
    idea_text: str = Field(min_length=20, max_length=8000)


class SourceReportOut(BaseModel):
    name: str
    status: str
    queries_run: int = 0
    queries_failed: int = 0
    count: int = 0
    error: str | None = None


class CandidateOut(BaseModel):
    id: uuid.UUID
    rank: int
    title: str
    authors: list[str] | None
    year: int | None
    url: str | None
    arxiv_id: str | None
    doi: str | None
    corpus_paper_id: uuid.UUID | None
    sources: list[str] | None
    abstract: str | None
    evidence_level: str
    lexical_score: float
    embedding_score: float | None
    combined_score: float
    compared: bool
    relation: str | None
    confidence: str | None
    mapping: str | None
    differences: str | None
    evidence_quote: str | None
    quote_verified: bool | None
    verification_hint: str | None
    comparison_note: str | None

    model_config = {"from_attributes": True}


class NoveltyCheckOut(BaseModel):
    id: uuid.UUID
    idea_text: str
    fingerprint: dict | None
    status: str
    error_message: str | None
    overall_verdict: str | None
    confidence: str | None
    summary: str | None
    verification_notes: list[str] | None
    sources_report: list[SourceReportOut] | None
    created_at: datetime
    updated_at: datetime
    completed_at: datetime | None

    model_config = {"from_attributes": True}


class NoveltyCheckDetailOut(NoveltyCheckOut):
    candidates: list[CandidateOut] = []


class NoveltyCheckListItem(BaseModel):
    id: uuid.UUID
    idea_preview: str
    status: str
    overall_verdict: str | None
    confidence: str | None
    created_at: datetime
