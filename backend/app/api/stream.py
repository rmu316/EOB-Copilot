"""Server-Sent Events streaming for pipeline progress."""
from __future__ import annotations

from fastapi import APIRouter
from sse_starlette.sse import EventSourceResponse

from app.schemas.events import PipelineEvent
from app.services.event_bus import get_event_bus

router = APIRouter(prefix="/api/stream", tags=["stream"])


@router.get("/jobs/{job_id}")
async def stream_job(job_id: str) -> EventSourceResponse:
    bus = get_event_bus()

    async def generator():
        async for ev in bus.subscribe(job_id):
            yield {
                "event": ev.stage,
                "data": ev.model_dump_json(),
            }

    return EventSourceResponse(generator(), ping=15)
