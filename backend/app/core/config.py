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
    arxiv_api_base: str = "https://export.arxiv.org/api/query"
    crossref_api_base: str = "https://api.crossref.org"
    semantic_scholar_api_base: str = "https://api.semanticscholar.org/graph/v1"
    # Semantic Scholar allows unauthenticated use at a low rate limit;
    # an optional free API key raises it substantially.
    semantic_scholar_api_key: str | None = None

    # --- LLM: Gemini (free tier) ---
    # Model names get retired and Google no longer publishes free-tier limits, so
    # check https://aistudio.google.com/rate-limit and
    # https://ai.google.dev/gemini-api/docs/deprecations and adjust these in .env.
    # Quotas are counted per model, so the fallbacks effectively add quota.
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_fallback_models: str = "gemini-3.1-flash-lite,gemini-3.5-flash"  # comma-separated
    gemini_min_interval_seconds: float = 4.5  # spacing between calls (~13/min)
    gemini_max_retries: int = 3

    def gemini_model_chain(self) -> list[str]:
        """Primary model first, then fallbacks, de-duplicated, order preserved."""
        names = [self.gemini_model, *self.gemini_fallback_models.split(",")]
        chain: list[str] = []
        for name in (n.strip() for n in names):
            if name and name not in chain:
                chain.append(name)
        return chain

    # --- Novelty check (Phase 4) ---
    novelty_top_n: int = 12  # candidates kept for the LLM comparison step
    novelty_compare_batch_size: int = 4  # candidates per Gemini call (fewer calls = less quota)
    novelty_max_queries: int = 4
    novelty_arxiv_results_per_query: int = 10
    novelty_s2_results_per_query: int = 10
    novelty_corpus_blocks: int = 30
    novelty_embedding_weight: float = 0.6  # weight of embedding vs lexical similarity in ranking
    arxiv_delay_seconds: float = 3.0  # arXiv asks for ~3s between API requests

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
