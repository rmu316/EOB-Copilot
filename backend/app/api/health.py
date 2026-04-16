"""Liveness and readiness probes.

  * `/api/health` is a cheap liveness check — process is up.
  * `/api/ready` verifies that downstream dependencies the app *needs*
    are reachable (the database, at minimum). Load balancers should
    only route traffic to a pod once readiness passes.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Response
from sqlalchemy import text

from app.core.config import get_settings
from app.db.session import SessionLocal

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["health"])


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/ready")
async def ready(response: Response) -> dict[str, object]:
    settings = get_settings()
    checks: dict[str, str] = {}
    all_ok = True

    # Database check
    try:
        async with SessionLocal() as db:
            await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as exc:
        checks["database"] = f"fail: {exc}"
        all_ok = False

    # Provider key presence — not a liveness gate, just informational.
    checks["anthropic_key"] = "set" if settings.anthropic_api_key else "missing"
    checks["openai_key"] = "set" if settings.openai_api_key else "missing"
    checks["pinecone_key"] = "set" if settings.pinecone_api_key else "missing"
    checks["storage_backend"] = settings.storage_backend

    if not all_ok:
        response.status_code = 503
    return {"status": "ok" if all_ok else "degraded", "checks": checks}
