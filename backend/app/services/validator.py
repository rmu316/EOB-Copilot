"""Deterministic + LLM-powered validation for a draft claim.

We run fast deterministic checks first (regex for CPT/ICD, math checks)
and then hand the claim to an LLM with the RAG payer rules for anything
that needs semantic reasoning.
"""
from __future__ import annotations

import logging
import re
from typing import Any

from app.core.config import get_settings
from app.prompts.validation import VALIDATION_SYSTEM, build_validation_user_prompt
from app.schemas.claim import DraftClaim, ValidationIssue
from app.services.llm_clients import claude_json

log = logging.getLogger(__name__)

_CPT = re.compile(r"^[A-Z0-9]\d{4}$")
_ICD10 = re.compile(r"^[A-TV-Z][0-9][0-9AB](?:\.[0-9A-Z]{1,4})?$")
_NPI = re.compile(r"^\d{10}$")
_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _issue(severity: str, path: str, message: str, rule_id: str) -> ValidationIssue:
    return ValidationIssue(
        severity=severity, field_path=path, message=message, rule_id=rule_id
    )


def run_deterministic_checks(claim: DraftClaim) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []

    # --- Patient mandatory fields ---
    for f in ("first_name", "last_name", "dob", "member_id"):
        tv = getattr(claim.patient, f)
        if tv.value in (None, ""):
            issues.append(
                _issue("error", f"patient.{f}", f"Patient {f} is required", "PATIENT_REQ")
            )

    # --- Diagnosis codes ---
    diag = (claim.diagnosis_codes.value or "").strip()
    if not diag:
        issues.append(
            _issue("error", "diagnosis_codes", "At least one diagnosis code is required", "DIAG_REQ")
        )
    else:
        for code in [c.strip() for c in str(diag).split(",") if c.strip()]:
            if not _ICD10.match(code):
                issues.append(
                    _issue(
                        "warning",
                        "diagnosis_codes",
                        f"Diagnosis code {code!r} does not match ICD-10 format",
                        "ICD10_FORMAT",
                    )
                )

    # --- Service lines ---
    if not claim.service_lines:
        issues.append(
            _issue("error", "service_lines", "At least one service line is required", "LINE_REQ")
        )

    charge_sum = 0.0
    for i, line in enumerate(claim.service_lines):
        base = f"service_lines[{i}]"
        proc = line.procedure_code.value
        if not proc:
            issues.append(
                _issue("error", f"{base}.procedure_code", "Procedure code required", "CPT_REQ")
            )
        elif not _CPT.match(str(proc).upper()):
            issues.append(
                _issue(
                    "warning",
                    f"{base}.procedure_code",
                    f"Procedure code {proc!r} doesn't match CPT/HCPCS format",
                    "CPT_FORMAT",
                )
            )
        for fld in ("service_date_from", "service_date_to"):
            d = getattr(line, fld).value
            if d and not _ISO_DATE.match(str(d)):
                issues.append(
                    _issue(
                        "warning",
                        f"{base}.{fld}",
                        f"Date {d!r} is not ISO YYYY-MM-DD",
                        "DATE_FORMAT",
                    )
                )
        try:
            charge_sum += float(line.charge_amount.value or 0)
        except (TypeError, ValueError):
            issues.append(
                _issue(
                    "warning",
                    f"{base}.charge_amount",
                    "Charge amount is not numeric",
                    "AMOUNT_TYPE",
                )
            )

    # --- NPI format ---
    for path, tv in (
        ("provider.npi", claim.provider.npi),
        ("billing_provider.npi", claim.billing_provider.npi),
    ):
        if tv.value and not _NPI.match(str(tv.value)):
            issues.append(
                _issue("warning", path, "NPI must be 10 digits", "NPI_FORMAT")
            )

    # --- Totals cross-check ---
    try:
        total = float(claim.total_charge.value or 0)
        if abs(total - charge_sum) > 0.01 and claim.service_lines:
            issues.append(
                _issue(
                    "warning",
                    "total_charge",
                    f"Sum of service line charges {charge_sum:.2f} != total_charge {total:.2f}",
                    "CHARGE_SUM",
                )
            )
    except (TypeError, ValueError):
        pass

    try:
        total = float(claim.total_charge.value or 0)
        paid = float(claim.amount_paid.value or 0)
        balance = float(claim.balance_due.value or 0)
        if abs((total - paid) - balance) > 0.01:
            issues.append(
                _issue(
                    "warning",
                    "balance_due",
                    "balance_due != total_charge - amount_paid",
                    "BALANCE_MATH",
                )
            )
    except (TypeError, ValueError):
        pass

    return issues


async def run_llm_validation(
    claim: DraftClaim, rag_rules: str
) -> tuple[list[ValidationIssue], float]:
    settings = get_settings()
    user = build_validation_user_prompt(
        draft_claim_json=claim.model_dump_json(indent=2),
        rag_rules=rag_rules,
    )
    try:
        response = await claude_json(
            model=settings.validation_model,
            system=VALIDATION_SYSTEM,
            user_text=user,
            max_tokens=3000,
            temperature=0.0,
        )
    except Exception as exc:  # pragma: no cover
        log.warning("LLM validation failed, falling back to deterministic: %s", exc)
        return [], 0.5

    overall = float(response.get("overall_confidence") or 0.0)
    raw_issues: list[dict[str, Any]] = response.get("issues") or []
    issues = []
    for r in raw_issues:
        try:
            issues.append(
                ValidationIssue(
                    severity=str(r.get("severity", "info")),
                    field_path=str(r.get("field_path", "")),
                    message=str(r.get("message", "")),
                    rule_id=r.get("rule_id"),
                )
            )
        except Exception:
            continue
    return issues, max(0.0, min(1.0, overall))


async def validate_claim(claim: DraftClaim, rag_rules: str) -> DraftClaim:
    det = run_deterministic_checks(claim)
    llm_issues, overall = await run_llm_validation(claim, rag_rules)
    claim.validation_issues = det + llm_issues

    # Combine: if deterministic found errors, cap confidence.
    has_errors = any(i.severity == "error" for i in claim.validation_issues)
    claim.overall_confidence = min(overall, 0.6) if has_errors else overall
    return claim
