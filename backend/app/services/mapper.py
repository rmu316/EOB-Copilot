"""Maps a `ParsedEOB` into a `DraftClaim` with per-field provenance."""
from __future__ import annotations

import logging
from typing import Any

from app.core.config import get_settings
from app.prompts.mapping import MAPPING_SYSTEM, build_mapping_user_prompt
from app.schemas.claim import (
    ClaimPatient,
    ClaimPayer,
    ClaimProvider,
    ClaimServiceLine,
    DraftClaim,
)
from app.schemas.eob import PageText, ParsedEOB
from app.schemas.provenance import SourceCitation, TracedValue
from app.services.llm_clients import claude_json

log = logging.getLogger(__name__)


def _pages_as_text(pages: list[PageText]) -> str:
    return "\n\n".join(f"--- PAGE {p.page} ---\n{p.text}" for p in pages)


def _tv_from_raw(
    raw: dict[str, Any] | None, *, model: str, rag_ids: list[str]
) -> TracedValue:
    if raw is None:
        return TracedValue()
    value = raw.get("value")
    page = raw.get("page")
    snippet = raw.get("snippet")
    confidence = float(raw.get("confidence") or 0.0)
    reasoning = raw.get("reasoning")

    citations: list[SourceCitation] = []
    if page is not None and snippet:
        citations.append(
            SourceCitation(
                page=int(page),
                snippet=str(snippet),
                extraction_step="mapping",
                model=model,
                confidence=max(0.0, min(1.0, confidence)),
                reasoning=reasoning,
                rag_citation_ids=rag_ids,
            )
        )
    return TracedValue(value=value, citations=citations, original_value=value)


def _patient_from_raw(raw: dict[str, Any] | None, model: str, rag_ids: list[str]) -> ClaimPatient:
    raw = raw or {}
    return ClaimPatient(
        **{
            k: _tv_from_raw(raw.get(k), model=model, rag_ids=rag_ids)
            for k in ClaimPatient.model_fields.keys()
        }
    )


def _payer_from_raw(raw: dict[str, Any] | None, model: str, rag_ids: list[str]) -> ClaimPayer:
    raw = raw or {}
    return ClaimPayer(
        **{
            k: _tv_from_raw(raw.get(k), model=model, rag_ids=rag_ids)
            for k in ClaimPayer.model_fields.keys()
        }
    )


def _provider_from_raw(raw: dict[str, Any] | None, model: str, rag_ids: list[str]) -> ClaimProvider:
    raw = raw or {}
    return ClaimProvider(
        **{
            k: _tv_from_raw(raw.get(k), model=model, rag_ids=rag_ids)
            for k in ClaimProvider.model_fields.keys()
        }
    )


def _service_line_from_raw(
    raw: dict[str, Any], idx: int, model: str, rag_ids: list[str]
) -> ClaimServiceLine:
    return ClaimServiceLine(
        line_number=int(raw.get("line_number") or idx + 1),
        service_date_from=_tv_from_raw(raw.get("service_date_from"), model=model, rag_ids=rag_ids),
        service_date_to=_tv_from_raw(raw.get("service_date_to"), model=model, rag_ids=rag_ids),
        place_of_service=_tv_from_raw(raw.get("place_of_service"), model=model, rag_ids=rag_ids),
        procedure_code=_tv_from_raw(raw.get("procedure_code"), model=model, rag_ids=rag_ids),
        modifiers=_tv_from_raw(raw.get("modifiers"), model=model, rag_ids=rag_ids),
        diagnosis_pointers=_tv_from_raw(
            raw.get("diagnosis_pointers"), model=model, rag_ids=rag_ids
        ),
        charge_amount=_tv_from_raw(raw.get("charge_amount"), model=model, rag_ids=rag_ids),
        units=_tv_from_raw(raw.get("units"), model=model, rag_ids=rag_ids),
        prior_payer_paid=_tv_from_raw(
            raw.get("prior_payer_paid"), model=model, rag_ids=rag_ids
        ),
        prior_payer_adjustments=_tv_from_raw(
            raw.get("prior_payer_adjustments"), model=model, rag_ids=rag_ids
        ),
    )


async def map_eob_to_claim(
    claim_id: str,
    parsed_eob: ParsedEOB,
    rag_context: str,
    rag_ids: list[str],
) -> DraftClaim:
    settings = get_settings()
    ocr_text = _pages_as_text(parsed_eob.raw_pages)
    # Strip raw_pages from the JSON we send the model to save tokens —
    # we already include it separately as OCR_PAGES.
    parsed_for_prompt = parsed_eob.model_copy(update={"raw_pages": []})
    user = build_mapping_user_prompt(
        parsed_eob_json=parsed_for_prompt.model_dump_json(indent=2),
        ocr_text=ocr_text,
        rag_context=rag_context,
    )
    response = await claude_json(
        model=settings.mapping_model,
        system=MAPPING_SYSTEM,
        user_text=user,
        max_tokens=6000,
        temperature=0.0,
    )
    raw_claim = response.get("claim") or {}
    model_name = settings.mapping_model

    service_lines_raw = raw_claim.get("service_lines") or []
    service_lines = [
        _service_line_from_raw(line, i, model_name, rag_ids)
        for i, line in enumerate(service_lines_raw)
    ]

    claim = DraftClaim(
        claim_id=claim_id,
        form_type=raw_claim.get("form_type") or "CMS-1500",
        patient=_patient_from_raw(raw_claim.get("patient"), model_name, rag_ids),
        payer=_payer_from_raw(raw_claim.get("payer"), model_name, rag_ids),
        provider=_provider_from_raw(raw_claim.get("provider"), model_name, rag_ids),
        billing_provider=_provider_from_raw(
            raw_claim.get("billing_provider"), model_name, rag_ids
        ),
        diagnosis_codes=_tv_from_raw(
            raw_claim.get("diagnosis_codes"), model=model_name, rag_ids=rag_ids
        ),
        service_lines=service_lines,
        total_charge=_tv_from_raw(
            raw_claim.get("total_charge"), model=model_name, rag_ids=rag_ids
        ),
        amount_paid=_tv_from_raw(
            raw_claim.get("amount_paid"), model=model_name, rag_ids=rag_ids
        ),
        balance_due=_tv_from_raw(
            raw_claim.get("balance_due"), model=model_name, rag_ids=rag_ids
        ),
    )
    return claim
