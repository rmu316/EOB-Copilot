"""Structured-extraction stage.

Takes OCR'd text + RAG context and returns a `ParsedEOB` plus a list of
citations that will later feed the claim's provenance.
"""
from __future__ import annotations

import logging
from typing import Any

from app.core.config import get_settings
from app.prompts.extraction import EXTRACTION_SYSTEM, build_extraction_user_prompt
from app.schemas.eob import EOBServiceLine, ParsedEOB, PageText, Party, Patient, Payer
from app.services.llm_clients import claude_json

log = logging.getLogger(__name__)


def _pages_as_text(pages: list[PageText]) -> str:
    return "\n\n".join(
        f"--- PAGE {p.page} ---\n{p.text}" for p in pages
    )


def _parse_party(raw: dict[str, Any] | None) -> Party:
    if not raw:
        return Party()
    return Party(**{k: raw.get(k) for k in Party.model_fields.keys()})


def _parse_patient(raw: dict[str, Any] | None) -> Patient:
    if not raw:
        return Patient()
    return Patient(**{k: raw.get(k) for k in Patient.model_fields.keys()})


def _parse_payer(raw: dict[str, Any] | None) -> Payer:
    if not raw:
        return Payer()
    return Payer(**{k: raw.get(k) for k in Payer.model_fields.keys()})


def _parse_line(raw: dict[str, Any], idx: int) -> EOBServiceLine:
    return EOBServiceLine(
        line_number=int(raw.get("line_number") or idx + 1),
        service_date_from=raw.get("service_date_from"),
        service_date_to=raw.get("service_date_to"),
        procedure_code=raw.get("procedure_code"),
        modifiers=raw.get("modifiers") or [],
        units=raw.get("units"),
        place_of_service=raw.get("place_of_service"),
        billed_amount=raw.get("billed_amount"),
        allowed_amount=raw.get("allowed_amount"),
        paid_amount=raw.get("paid_amount"),
        deductible=raw.get("deductible"),
        coinsurance=raw.get("coinsurance"),
        copay=raw.get("copay"),
        patient_responsibility=raw.get("patient_responsibility"),
        adjustment_codes=raw.get("adjustment_codes") or [],
        remark_codes=raw.get("remark_codes") or [],
        diagnosis_pointers=raw.get("diagnosis_pointers") or [],
    )


async def extract_structured_eob(
    pages: list[PageText], rag_context: str
) -> tuple[ParsedEOB, list[dict[str, Any]]]:
    """Return (parsed_eob, citations)."""
    settings = get_settings()
    ocr_text = _pages_as_text(pages)
    user = build_extraction_user_prompt(ocr_text, rag_context)

    response = await claude_json(
        model=settings.extraction_model,
        system=EXTRACTION_SYSTEM,
        user_text=user,
        max_tokens=6000,
        temperature=0.0,
    )

    parsed_raw = response.get("parsed") or {}
    citations = response.get("citations") or []

    eob = ParsedEOB(
        payer=_parse_payer(parsed_raw.get("payer")),
        patient=_parse_patient(parsed_raw.get("patient")),
        subscriber=_parse_patient(parsed_raw.get("subscriber")),
        provider=_parse_party(parsed_raw.get("provider")),
        billing_provider=_parse_party(parsed_raw.get("billing_provider")),
        claim_total_billed=parsed_raw.get("claim_total_billed"),
        claim_total_allowed=parsed_raw.get("claim_total_allowed"),
        claim_total_paid=parsed_raw.get("claim_total_paid"),
        claim_total_patient_responsibility=parsed_raw.get(
            "claim_total_patient_responsibility"
        ),
        diagnosis_codes=parsed_raw.get("diagnosis_codes") or [],
        service_lines=[
            _parse_line(line, i)
            for i, line in enumerate(parsed_raw.get("service_lines") or [])
        ],
        raw_pages=pages,
    )
    return eob, citations
