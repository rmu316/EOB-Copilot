"""Pipeline orchestrator: OCR → extraction → RAG → mapping → validation.

Responsibilities:
  * Emit `PipelineEvent`s at every transition so the UI can follow along.
  * Persist the job status + final claim in the DB.
  * Never raise; failures become an `error` terminal event.
"""
from __future__ import annotations

import logging
import traceback
import uuid

from app.core.config import get_settings
from app.db.models import ClaimRow, Job
from app.db.session import SessionLocal
from app.schemas.events import PipelineEvent
from app.services.event_bus import get_event_bus
from app.services.extractor import extract_structured_eob
from app.services.mapper import map_eob_to_claim
from app.services.ocr import ocr_document
from app.services.rag import RAGHit, get_rag
from app.services.storage import get_storage
from app.services.validator import validate_claim

log = logging.getLogger(__name__)


async def run_pipeline(job_id: str, storage_key: str, mime_type: str) -> None:
    bus = get_event_bus()
    rag = get_rag()
    storage = get_storage()
    settings = get_settings()

    async def emit(stage, status, message, progress=0.0, detail=None):
        event = PipelineEvent(
            job_id=job_id,
            stage=stage,
            status=status,
            message=message,
            progress=progress,
            detail=detail,
        )
        await bus.publish(event)
        async with SessionLocal() as db:
            job = await db.get(Job, job_id)
            if job:
                history = list(job.events or [])
                history.append(event.model_dump(mode="json"))
                job.events = history
                job.status = stage
                if stage == "error":
                    job.error_message = message
                await db.commit()

    try:
        await emit("upload_received", "completed", "Upload received", 0.05,
                   {"storage_key": storage_key, "mime_type": mime_type})

        # --- Fetch bytes from storage ---------------------------------
        file_bytes = await storage.get_bytes(storage_key)

        # --- Stage 1: OCR ---------------------------------------------
        await emit("ocr", "started", f"Running OCR with {settings.ocr_model}", 0.10)
        pages = await ocr_document(file_bytes, mime_type)
        await emit(
            "ocr", "completed",
            f"OCR produced {len(pages)} page(s)", 0.30,
            {"page_count": len(pages)},
        )

        # --- Stage 2: RAG retrieval (pre-extraction) ------------------
        await emit("rag_retrieval", "started",
                   "Retrieving learned parsing context from Pinecone", 0.32)
        query_text = "\n\n".join(p.text for p in pages)[:6000]
        parse_hits: list[RAGHit] = await rag.retrieve_parse_context(
            query_text=query_text,
        )
        rag_context = rag.format_hits_for_prompt(parse_hits)
        await emit(
            "rag_retrieval", "completed",
            f"Retrieved {len(parse_hits)} relevant learnings",
            0.40,
            {"hit_ids": [h.id for h in parse_hits]},
        )

        # --- Stage 3: Structured extraction ---------------------------
        await emit("structured_extraction", "started",
                   f"Extracting structured EOB with {settings.extraction_model}", 0.45)
        parsed_eob, extraction_citations = await extract_structured_eob(
            pages=pages, rag_context=rag_context
        )
        await emit(
            "structured_extraction", "completed",
            f"Extracted {len(parsed_eob.service_lines)} service line(s)",
            0.60,
            {
                "service_line_count": len(parsed_eob.service_lines),
                "payer": parsed_eob.payer.name,
                "patient": f"{parsed_eob.patient.first_name or ''} {parsed_eob.patient.last_name or ''}".strip(),
            },
        )

        # --- Stage 4: Mapping to claim --------------------------------
        await emit("mapping", "started",
                   f"Generating CMS-1500 draft with {settings.mapping_model}", 0.65)
        claim_id = f"claim_{uuid.uuid4().hex[:10]}"
        draft_claim = await map_eob_to_claim(
            claim_id=claim_id,
            parsed_eob=parsed_eob,
            rag_context=rag_context,
            rag_ids=[h.id for h in parse_hits],
        )
        await emit(
            "mapping", "completed",
            "Draft claim generated with per-field provenance",
            0.80,
            {"claim_id": claim_id},
        )

        # --- Stage 5: Validation --------------------------------------
        await emit("validation", "started",
                   "Running deterministic + LLM validation", 0.82)
        payer_hits = await rag.retrieve_validation_rules(
            query_text=f"Claim rules for payer {parsed_eob.payer.name or ''}",
            payer_name=parsed_eob.payer.name,
        )
        rag_rules = rag.format_hits_for_prompt(payer_hits)
        draft_claim = await validate_claim(draft_claim, rag_rules)
        await emit(
            "validation", "completed",
            f"{len(draft_claim.validation_issues)} issue(s) found; "
            f"confidence {draft_claim.overall_confidence:.2f}",
            0.92,
            {
                "issue_count": len(draft_claim.validation_issues),
                "overall_confidence": draft_claim.overall_confidence,
            },
        )

        # --- Stage 6: Persist -----------------------------------------
        async with SessionLocal() as db:
            row = ClaimRow(
                id=claim_id,
                job_id=job_id,
                form_type=draft_claim.form_type,
                draft_json=draft_claim.model_dump(mode="json"),
                parsed_eob_json=parsed_eob.model_dump(mode="json"),
                overall_confidence=draft_claim.overall_confidence,
            )
            db.add(row)
            await db.commit()
        await emit("persisted", "completed",
                   "Draft claim saved", 0.97, {"claim_id": claim_id})

        await emit("done", "completed", "Pipeline complete", 1.0,
                   {"claim_id": claim_id})

    except Exception as exc:  # pragma: no cover - top-level guard
        log.exception("Pipeline failed for job %s", job_id)
        await emit(
            "error", "failed",
            f"Pipeline failed: {exc}",
            1.0,
            {"traceback": traceback.format_exc(limit=5)},
        )
