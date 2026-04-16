"""Central configuration for the EOB Copilot backend.

All settings are loaded from environment variables (with an optional `.env`
file). Keeping every tunable in one place makes the orchestration layer and
the RAG layer easy to reason about in production.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Application ---------------------------------------------------
    app_name: str = "EOB Copilot"
    environment: str = Field(default="development")
    log_level: str = Field(default="INFO")
    log_format: str = Field(default="text")  # "text" | "json"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # --- Storage -------------------------------------------------------
    # Local paths are only used by LocalStorage and for the SQLite default.
    data_dir: Path = Field(default=Path("./data"))
    uploads_dir: Path = Field(default=Path("./data/uploads"))
    claims_dir: Path = Field(default=Path("./data/claims"))

    storage_backend: str = Field(default="local")  # "local" | "s3"
    s3_bucket: str = Field(default="")
    s3_region: str = Field(default="us-east-1")
    s3_endpoint_url: str = Field(default="")  # set for R2/MinIO/GCS
    s3_access_key_id: str = Field(default="")
    s3_secret_access_key: str = Field(default="")

    database_url: str = Field(default="sqlite+aiosqlite:///./data/eob_copilot.db")

    # --- LLM providers -------------------------------------------------
    anthropic_api_key: str = Field(default="")
    openai_api_key: str = Field(default="")

    ocr_model: str = Field(default="claude-opus-4-6")
    extraction_model: str = Field(default="claude-sonnet-4-6")
    mapping_model: str = Field(default="claude-opus-4-6")
    validation_model: str = Field(default="claude-opus-4-6")
    embedding_model: str = Field(default="text-embedding-3-large")
    embedding_dimensions: int = Field(default=1536)

    # --- RAG / Pinecone ------------------------------------------------
    pinecone_api_key: str = Field(default="")
    pinecone_index_name: str = Field(default="eob-copilot")
    pinecone_cloud: str = Field(default="aws")
    pinecone_region: str = Field(default="us-east-1")
    pinecone_namespace_learnings: str = Field(default="learnings")
    pinecone_namespace_feedback: str = Field(default="feedback")
    pinecone_namespace_payers: str = Field(default="payer-rules")
    rag_top_k: int = Field(default=6)
    rag_min_score: float = Field(default=0.72)

    # --- Pipeline ------------------------------------------------------
    max_upload_mb: int = Field(default=25)
    pipeline_timeout_seconds: int = Field(default=240)

    # --- Derived flags -------------------------------------------------
    @property
    def is_production(self) -> bool:
        return self.environment.lower() in {"production", "prod"}

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors(cls, v: Any) -> Any:
        """Allow CORS_ORIGINS as JSON list OR comma-separated string."""
        if isinstance(v, str):
            s = v.strip()
            if s.startswith("["):
                return v  # let pydantic JSON-parse
            return [x.strip() for x in s.split(",") if x.strip()]
        return v

    def ensure_dirs(self) -> None:
        # Only the local backend needs these.
        for p in (self.data_dir, self.uploads_dir, self.claims_dir):
            try:
                p.mkdir(parents=True, exist_ok=True)
            except OSError:
                # Read-only filesystems on some PaaS — harmless.
                pass


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
