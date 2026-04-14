"""Claim CRUD + download endpoints."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from app.db.models import ClaimRow
from app.db.session import SessionLocal
from app.schemas.claim import DraftClaim
from app.services.claim_export import claim_to_json_bytes, claim_to_pdf_bytes
from app.services.rag import get_rag

log = logging.getLogger(__name__)
router = APIRouter(prefix="/api/claims", tags=["claims"])


class ClaimOut(BaseModel):
    claim_id: str
    job_id: str
    form_type: str
    overall_confidence: float
    draft: dict[str, Any]
    parsed_eob: dict[str, Any]


@router.get("/{claim_id}", response_model=ClaimOut)
async def get_claim(claim_id: str) -> ClaimOut:
    async with SessionLocal() as db:
        row = await db.get(ClaimRow, claim_id)
        if not row:
            raise HTTPException(404, detail="Claim not found")
    return ClaimOut(
        claim_id=row.id,
        job_id=row.job_id,
        form_type=row.form_type,
        overall_confidence=row.overall_confidence,
        draft=row.draft_json,
        parsed_eob=row.parsed_eob_json,
    )


class ClaimUpdate(BaseModel):
    draft: dict[str, Any]


@router.put("/{claim_id}")
async def update_claim(claim_id: str, payload: ClaimUpdate) -> ClaimOut:
    """Save the user's edits. Each changed field should have already been
    marked `user_edited=true` on the frontend — we persist verbatim and
    let the feedback endpoint capture corrections for RAG ingestion."""
    async with SessionLocal() as db:
        row = await db.get(ClaimRow, claim_id)
        if not row:
            raise HTTPException(404, detail="Claim not found")
        # Validate by round-tripping through the Pydantic model so we
        # reject malformed edits.
        try:
            validated = DraftClaim.model_validate(payload.draft)
        except Exception as exc:
            raise HTTPException(400, detail=f"Invalid claim payload: {exc}")
        row.draft_json = validated.model_dump(mode="json")
        await db.commit()
        return ClaimOut(
            claim_id=row.id,
            job_id=row.job_id,
            form_type=row.form_type,
            overall_confidence=row.overall_confidence,
            draft=row.draft_json,
            parsed_eob=row.parsed_eob_json,
        )


@router.get("/{claim_id}/download.json")
async def download_claim_json(claim_id: str) -> Response:
    async with SessionLocal() as db:
        row = await db.get(ClaimRow, claim_id)
        if not row:
            raise HTTPException(404, detail="Claim not found")
        claim = DraftClaim.model_validate(row.draft_json)

    # Fire-and-forget: teach the RAG that this parse was considered final.
    try:
        await get_rag().ingest_successful_parse(
            claim_id=claim_id,
            payer_name=(claim.payer.name.value if claim.payer.name.value else None),
            summary_text=_summary_text(claim),
        )
    except Exception as exc:  # pragma: no cover
        log.warning("RAG learning ingest failed: %s", exc)

    return Response(
        content=claim_to_json_bytes(claim),
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="{claim_id}.json"'
        },
    )


@router.get("/{claim_id}/download.pdf")
async def download_claim_pdf(claim_id: str) -> Response:
    async with SessionLocal() as db:
        row = await db.get(ClaimRow, claim_id)
        if not row:
            raise HTTPException(404, detail="Claim not found")
        claim = DraftClaim.model_validate(row.draft_json)
    return Response(
        content=claim_to_pdf_bytes(claim),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{claim_id}.pdf"'
        },
    )


def _summary_text(claim: DraftClaim) -> str:
    p = claim.patient
    lines = [
        f"Claim {claim.claim_id} / form {claim.form_type}",
        f"Patient: {p.first_name.value} {p.last_name.value} DOB {p.dob.value}",
        f"Payer: {claim.payer.name.value} ({claim.payer.payer_id.value})",
        f"Diagnoses: {claim.diagnosis_codes.value}",
    ]
    for line in claim.service_lines:
        lines.append(
            f"  line {line.line_number}: {line.procedure_code.value} "
            f"{line.service_date_from.value} -> {line.service_date_to.value} "
            f"charge={line.charge_amount.value}"
        )
    return "\n".join(lines)
