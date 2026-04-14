"""Central configuration for the EOB Copilot backend.

All settings are loaded from environment variables (with an optional `.env`
file). Keeping every tunable in one place makes the orchestration layer and
the RAG layer easy to reason about in production.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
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
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:3000"])

    # --- Storage -------------------------------------------------------
    data_dir: Path = Field(default=Path("./data"))
    uploads_dir: Path = Field(default=Path("./data/uploads"))
    claims_dir: Path = Field(default=Path("./data/claims"))
    database_url: str = Field(default="sqlite+aiosqlite:///./data/eob_copilot.db")

    # --- LLM providers -------------------------------------------------
    # We prefer Anthropic's Claude family as the primary reasoning engine and
    # fall back to OpenAI for embeddings (Voyage is an equally valid choice).
    anthropic_api_key: str = Field(default="")
    openai_api_key: str = Field(default="")

    # Model routing — picked per stage for cost / latency / quality balance.
    ocr_model: str = Field(default="claude-opus-4-6")  # multimodal OCR
    extraction_model: str = Field(default="claude-sonnet-4-6")  # structured JSON
    mapping_model: str = Field(default="claude-opus-4-6")  # claim generation
    validation_model: str = Field(default="claude-opus-4-6")  # rules checking
    embedding_model: str = Field(default="text-embedding-3-large")
    embedding_dimensions: int = Field(default=1536)

    # --- RAG / Pinecone ------------------------------------------------
    pinecone_api_key: str = Field(default="")
    pinecone_index_name: str = Field(default="eob-copilot")
    pinecone_cloud: str = Field(default="aws")
    pinecone_region: str = Field(default="us-east-1")
    # Separate namespaces keep training data isolated from production.
    pinecone_namespace_learnings: str = Field(default="learnings")
    pinecone_namespace_feedback: str = Field(default="feedback")
    pinecone_namespace_payers: str = Field(default="payer-rules")
    rag_top_k: int = Field(default=6)
    rag_min_score: float = Field(default=0.72)

    # --- Pipeline ------------------------------------------------------
    max_upload_mb: int = Field(default=25)
    pipeline_timeout_seconds: int = Field(default=240)

    def ensure_dirs(self) -> None:
        for p in (self.data_dir, self.uploads_dir, self.claims_dir):
            p.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
