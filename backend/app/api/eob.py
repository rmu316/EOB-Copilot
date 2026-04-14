"""Upload endpoint + job management."""
from __future__ import annotations

import logging
import uuid
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import ClaimRow, Job
from app.db.session import SessionLocal
from app.services.orchestrator import run_pipeline

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/eob", tags=["eob"])

_ALLOWED_MIME = {
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/jpg",
}


class JobOut(BaseModel):
    job_id: str
    status: str
    filename: str
    stream_url: str


@router.post("/upload", response_model=JobOut)
async def upload_eob(
    background: BackgroundTasks, file: UploadFile = File(...)
) -> JobOut:
    settings = get_settings()
    if file.content_type not in _ALLOWED_MIME:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported mime type: {file.content_type}. "
            f"Allowed: {sorted(_ALLOWED_MIME)}",
        )
    data = await file.read()
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds {settings.max_upload_mb} MB limit",
        )

    job_id = uuid.uuid4().hex
    dest = settings.uploads_dir / f"{job_id}_{file.filename}"
    dest.write_bytes(data)

    async with SessionLocal() as db:
        job = Job(
            id=job_id,
            status="queued",
            filename=file.filename or "upload",
            file_path=str(dest),
            mime_type=file.content_type,
            events=[],
        )
        db.add(job)
        await db.commit()

    # Kick off the pipeline. BackgroundTasks runs within the same loop,
    # which is fine for this dev round; a Celery/Arq worker would be a
    # drop-in replacement for production scale.
    background.add_task(run_pipeline, job_id, Path(dest), file.content_type or "application/pdf")

    return JobOut(
        job_id=job_id,
        status="queued",
        filename=file.filename or "upload",
        stream_url=f"/api/stream/jobs/{job_id}",
    )


class JobDetail(BaseModel):
    job_id: str
    status: str
    filename: str
    error_message: str | None = None
    events: list[dict]
    claim_id: str | None = None


@router.get("/jobs/{job_id}", response_model=JobDetail)
async def get_job(job_id: str) -> JobDetail:
    async with SessionLocal() as db:
        job = await db.get(Job, job_id)
        if not job:
            raise HTTPException(404, detail="Job not found")
        # Avoid lazy-loading across async sessions — query explicitly.
        result = await db.execute(
            select(ClaimRow.id).where(ClaimRow.job_id == job_id)
        )
        claim_id = result.scalar_one_or_none()
    return JobDetail(
        job_id=job.id,
        status=job.status,
        filename=job.filename,
        error_message=job.error_message,
        events=job.events or [],
        claim_id=claim_id,
    )
