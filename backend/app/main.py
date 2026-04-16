"""FastAPI application entry point."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import claims, eob, feedback, health, stream
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import init_db

log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    settings = get_settings()
    log.info(
        "Starting %s env=%s storage=%s db=%s",
        settings.app_name,
        settings.environment,
        settings.storage_backend,
        _mask_dsn(settings.database_url),
    )
    await init_db()
    yield


def _mask_dsn(dsn: str) -> str:
    """Strip credentials from a DSN for safe logging."""
    if "@" not in dsn:
        return dsn
    scheme, rest = dsn.split("://", 1)
    _, host = rest.split("@", 1)
    return f"{scheme}://***@{host}"


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="0.1.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["*"],
        allow_headers=["*"],
        allow_credentials=True,
    )

    app.include_router(health.router)
    app.include_router(eob.router)
    app.include_router(stream.router)
    app.include_router(claims.router)
    app.include_router(feedback.router)

    return app


app = create_app()
