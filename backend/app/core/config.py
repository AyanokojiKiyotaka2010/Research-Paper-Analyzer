"""
Central app configuration, loaded from environment variables / .env file.
Never hardcode secrets here — this file only defines *where* they come from.
"""
from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # --- Database ---
    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/research_analyzer"

    # --- Auth / JWT ---
    jwt_secret_key: str  # required — no default, must come from env
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 30

    # --- CORS ---
    frontend_origin: str = "http://localhost:3000"

    # --- App ---
    environment: str = "development"

    # --- Ingestion: external services ---
    grobid_url: str = "http://localhost:8070"
    grobid_timeout_seconds: int = 120

    # --- Ingestion: external free APIs (no keys required) ---
    arxiv_api_base: str = "http://export.arxiv.org/api/query"
    crossref_api_base: str = "https://api.crossref.org"
    semantic_scholar_api_base: str = "https://api.semanticscholar.org/graph/v1"
    # Semantic Scholar allows unauthenticated use at a low rate limit;
    # an optional free API key raises it substantially.
    semantic_scholar_api_key: str | None = None

    # --- LLM: Gemini (free tier) ---
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-1.5-flash"

    # --- Embeddings (local, free — sentence-transformers) ---
    embedding_model_name: str = "all-MiniLM-L6-v2"
    embedding_dimensions: int = 384  # must match embedding_model_name's output size

    # --- File storage ---
    upload_dir: str = "./uploads"
    max_upload_size_mb: int = 50

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance — avoids re-reading .env on every call."""
    return Settings()
