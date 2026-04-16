"""Upload endpoint + job management."""
from __future__ import annotations

import logging
import uuid

from fastapi import APIRouter, BackgroundTasks, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select

from app.core.config import get_settings
from app.db.models import ClaimRow, Job
from app.db.session import SessionLocal
from app.services.orchestrator import run_pipeline
from app.services.storage import get_storage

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
    # Stable, path-safe storage key so the same object can be found
    # regardless of whether the backend is LocalStorage or S3Storage.
    safe_name = (file.filename or "upload").replace("/", "_")
    storage_key = f"jobs/{job_id}/{safe_name}"

    storage = get_storage()
    await storage.put_bytes(
        key=storage_key,
        data=data,
        content_type=file.content_type or "application/pdf",
    )

    async with SessionLocal() as db:
        job = Job(
            id=job_id,
            status="queued",
            filename=file.filename or "upload",
            storage_key=storage_key,
            mime_type=file.content_type,
            events=[],
        )
        db.add(job)
        await db.commit()

    # BackgroundTasks runs in the same loop — fine for dev. For higher
    # throughput (or to survive a restart mid-pipeline), swap to an Arq
    # or Celery worker that consumes from a queue.
    background.add_task(
        run_pipeline,
        job_id,
        storage_key,
        file.content_type or "application/pdf",
    )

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
