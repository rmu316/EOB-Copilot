"""Feedback endpoint: captures user corrections and writes them into RAG."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.db.models import ClaimRow, Feedback
from app.db.session import SessionLocal
from app.services.rag import get_rag

router = APIRouter(prefix="/api/feedback", tags=["feedback"])


class FeedbackIn(BaseModel):
    claim_id: str
    field_path: str
    original_value: str | None = None
    corrected_value: str | None = None
    source_snippet: str | None = None
    note: str | None = None


class FeedbackOut(BaseModel):
    id: str
    vector_id: str | None
    embedded: bool


@router.post("", response_model=FeedbackOut)
async def submit_feedback(payload: FeedbackIn) -> FeedbackOut:
    async with SessionLocal() as db:
        claim = await db.get(ClaimRow, payload.claim_id)
        if not claim:
            raise HTTPException(404, detail="Claim not found")

        payer_name = _safe(claim.draft_json, ["payer", "name", "value"])

        fb_id = uuid.uuid4().hex
        vector_id = await get_rag().ingest_feedback(
            field_path=payload.field_path,
            original_value=payload.original_value,
            corrected_value=payload.corrected_value,
            source_snippet=payload.source_snippet,
            payer_name=payer_name,
            note=payload.note,
        )
        row = Feedback(
            id=fb_id,
            claim_id=payload.claim_id,
            field_path=payload.field_path,
            original_value=payload.original_value,
            corrected_value=payload.corrected_value,
            source_snippet=payload.source_snippet,
            payer_name=payer_name,
            note=payload.note,
            embedded=vector_id is not None,
            vector_id=vector_id,
        )
        db.add(row)
        await db.commit()
        return FeedbackOut(
            id=fb_id, vector_id=vector_id, embedded=vector_id is not None
        )


def _safe(obj: Any, path: list[str]) -> str | None:
    cur = obj
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return str(cur) if cur is not None else None
