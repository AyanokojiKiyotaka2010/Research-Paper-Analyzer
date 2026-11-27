"""
Shared fixtures. Tests run fully offline: SQLite stands in for Postgres and
every external service (arXiv, CrossRef, Semantic Scholar, GROBID, Gemini,
HuggingFace) is mocked. Postgres-only column types are mapped to SQLite
equivalents below, so these tests do NOT exercise real Postgres/pgvector
behavior — the live smoke test (scripts/smoke_test.py) covers that.
"""
import os
import uuid

# Must be set before any app module is imported.
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-0123456789abcdef0123456789")
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/unused")

import pytest
from pgvector.sqlalchemy import Vector
from sqlalchemy import create_engine
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):
    return "JSON"


@compiles(Vector, "sqlite")
def _vector_on_sqlite(type_, compiler, **kw):
    return "TEXT"


@pytest.fixture()
def engine():
    from app.db.session import Base
    import app.models  # noqa: F401  (registers every table on Base.metadata)

    eng = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def db(engine):
    session = sessionmaker(bind=engine, autoflush=False)()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture()
def client(engine, monkeypatch):
    from fastapi.testclient import TestClient

    import app.routers.papers as papers_router
    from app.db.session import get_db
    from app.main import app

    Session = sessionmaker(bind=engine, autoflush=False)

    def override_get_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_get_db
    # Ingestion normally runs as a background task that hits the network; the
    # API tests only care that it gets scheduled, so make it a no-op.
    monkeypatch.setattr(papers_router, "_run_ingestion_in_background", lambda paper_id: None)
    import app.routers.ideas as ideas_router

    monkeypatch.setattr(ideas_router, "_run_check_in_background", lambda check_id: None)

    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture()
def make_user(client):
    """Registers + logs in a user via the real API; returns (headers, tokens, user_id)."""

    def _make(email: str | None = None, password: str = "correct-horse-battery"):
        email = email or f"user-{uuid.uuid4().hex[:8]}@example.com"
        reg = client.post("/auth/register", json={"email": email, "password": password})
        assert reg.status_code == 201, reg.text
        login = client.post("/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200, login.text
        tokens = login.json()
        headers = {"Authorization": f"Bearer {tokens['access_token']}"}
        return headers, tokens, reg.json()["id"]

    return _make
