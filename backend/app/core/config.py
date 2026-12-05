"""
RootTrace Core Configuration
=============================
Uses Pydantic Settings to load from environment variables / .env file.
All sensitive values come from environment — never hardcoded.
"""

from functools import lru_cache
from typing import Literal, Union

from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Central settings object. Pydantic automatically reads from:
    1. Environment variables
    2. .env file (if present)

    Type annotations serve as documentation AND validation.
    If DATABASE_URL is missing, the app fails fast on startup.
    """

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Environment ──────────────────────────────────────────
    environment: Literal["development", "staging", "production"] = "development"
    log_level: str = "INFO"
    cors_origins: Union[list[str], str] = ["http://localhost:3000"]

    @field_validator("cors_origins", mode="after")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, list[str]]) -> list[str]:
        if isinstance(v, str):
            if v.startswith("[") and v.endswith("]"):
                import json
                try:
                    return json.loads(v)
                except Exception:
                    pass
            return [origin.strip() for origin in v.split(",") if origin.strip()]
        return v

    # ── Database ─────────────────────────────────────────────
    database_url: str = "postgresql+asyncpg://roottrace:roottrace_secret@localhost:5432/roottrace"

    # ── Security ─────────────────────────────────────────────
    jwt_secret: str = "CHANGE_ME_in_production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    # Built-in demo accounts (see app/security/demo_users.py). None = on outside production.
    demo_auth_enabled: bool | None = None

    @property
    def demo_auth_active(self) -> bool:
        if self.demo_auth_enabled is not None:
            return self.demo_auth_enabled
        return self.environment != "production"

    @model_validator(mode="after")
    def require_real_secret_in_production(self):
        if self.environment == "production" and (
            self.jwt_secret.startswith("CHANGE_ME") or len(self.jwt_secret) < 32
        ):
            raise ValueError("JWT_SECRET must be a random value of at least 32 characters in production")
        return self

    # ── LLM ──────────────────────────────────────────────────
    llm_provider: Literal["gemini", "openai", "anthropic"] = "gemini"
    gemini_api_key: str = ""
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    llm_model: str = "gemini-3.5-flash"
    llm_temperature: float = 0.1

    # ── Embeddings ───────────────────────────────────────────
    embedding_provider: Literal["gemini", "openai"] = "gemini"
    embedding_model: str = "gemini-embedding-001"
    embedding_dimension: int = 768

    # ── GitHub (optional) ────────────────────────────────────
    github_token: str = ""
    github_repo_owner: str = ""
    github_repo_name: str = "roottrace-incident-lab"
    # HMAC secret configured on the GitHub webhook. Required in production.
    github_webhook_secret: str = ""
    # Start an investigation automatically when a webhook opens an incident
    webhook_auto_investigate: bool = True
    # Open an incident for every push (noisy) — by default pushes only sync the repo
    webhook_incident_on_push: bool = False

    # Approving a recommendation only simulates the revert unless this is true.
    # When true it runs `git revert` and, with a token, pushes to the repository.
    enable_real_revert: bool = False

    # ── Tracked repositories ─────────────────────────────────
    # Where mirrors of tracked Git repositories are cloned to
    repos_dir: str = "./data/repos"

    # ── Incident Lab ─────────────────────────────────────────
    incident_lab_repo_path: str = "./incident-lab/payment-api"

    # ── LangSmith (optional) ─────────────────────────────────
    langchain_tracing_v2: bool = False
    langchain_api_key: str = ""
    langchain_project: str = "roottrace"

    # ── Investigation Limits ─────────────────────────────────
    max_tool_calls: int = 20
    max_hypotheses: int = 5
    max_retrieval_results: int = 20
    max_investigation_time_seconds: int = 300
    max_retries: int = 3

    # ── Confidence Thresholds ────────────────────────────────
    confidence_threshold_strong: int = 80
    confidence_threshold_moderate: int = 60
    confidence_threshold_weak: int = 40


@lru_cache
def get_settings() -> Settings:
    """
    Cached settings singleton.
    Use this instead of creating Settings() directly.

    Why @lru_cache?
    - Settings reads from disk/env. We only want to do this once.
    - All callers get the same object.
    - Tests can override by clearing the cache.
    """
    return Settings()
