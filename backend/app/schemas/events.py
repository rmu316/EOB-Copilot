"""Pipeline progress events streamed to the UI via Server-Sent Events."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

EventStage = Literal[
    "queued",
    "upload_received",
    "ocr",
    "structured_extraction",
    "rag_retrieval",
    "mapping",
    "validation",
    "persisted",
    "done",
    "error",
]

EventStatus = Literal["started", "progress", "completed", "failed"]


class PipelineEvent(BaseModel):
    job_id: str
    stage: EventStage
    status: EventStatus
    message: str
    progress: float = Field(default=0.0, ge=0.0, le=1.0)
    detail: Optional[dict[str, Any]] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)

    def sse(self) -> str:
        return f"event: {self.stage}\ndata: {self.model_dump_json()}\n\n"
