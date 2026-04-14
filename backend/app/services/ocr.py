"""OCR / ingestion service.

Strategy: Claude Opus 4.6 is multimodal and can read PDFs natively, so for
the first pass we hand the document straight to it with the OCR prompt.
This avoids the fragility of Tesseract on scanned EOBs and gives us
layout-aware text out of the box.

If the uploaded file is an image (PNG/JPEG), we use the same model but
attach the page as an image block. For multi-page images we accept one
file per page from the upload endpoint.
"""
from __future__ import annotations

import logging
from pathlib import Path

from app.core.config import get_settings
from app.prompts.ocr import OCR_SYSTEM, OCR_USER
from app.schemas.eob import PageText
from app.services.llm_clients import claude_json

log = logging.getLogger(__name__)


async def ocr_document(file_path: Path, mime_type: str) -> list[PageText]:
    """Run multimodal OCR on a PDF or image and return per-page text."""
    settings = get_settings()
    data = file_path.read_bytes()

    images: list[bytes] | None = None
    pdfs: list[bytes] | None = None
    if mime_type == "application/pdf":
        pdfs = [data]
    elif mime_type in {"image/png", "image/jpeg", "image/jpg"}:
        images = [data]
    else:
        raise ValueError(f"Unsupported mime_type for OCR: {mime_type}")

    response = await claude_json(
        model=settings.ocr_model,
        system=OCR_SYSTEM,
        user_text=OCR_USER,
        images=images,
        pdfs=pdfs,
        max_tokens=8192,
        temperature=0.0,
    )

    pages_raw = response.get("pages") or []
    pages: list[PageText] = []
    for idx, p in enumerate(pages_raw, start=1):
        pages.append(
            PageText(
                page=int(p.get("page") or idx),
                text=str(p.get("text") or ""),
                width=float(p.get("width") or 1.0),
                height=float(p.get("height") or 1.0),
            )
        )
    if not pages:
        log.warning("OCR returned zero pages for %s", file_path.name)
    return pages
