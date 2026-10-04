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

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance — avoids re-reading .env on every call."""
    return Settings()
