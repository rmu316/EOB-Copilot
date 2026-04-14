"""CMS-1500 / 837P-style draft claim with full field-level provenance.

Each value is a `TracedValue` so the frontend can render per-field citations
and let the user click a field to see exactly where on the EOB it came from.
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field

from app.schemas.provenance import TracedValue


def _tv() -> TracedValue:
    return TracedValue()


class ClaimPatient(BaseModel):
    first_name: TracedValue = Field(default_factory=_tv)
    last_name: TracedValue = Field(default_factory=_tv)
    dob: TracedValue = Field(default_factory=_tv)
    gender: TracedValue = Field(default_factory=_tv)
    member_id: TracedValue = Field(default_factory=_tv)
    address_line1: TracedValue = Field(default_factory=_tv)
    city: TracedValue = Field(default_factory=_tv)
    state: TracedValue = Field(default_factory=_tv)
    zip_code: TracedValue = Field(default_factory=_tv)


class ClaimPayer(BaseModel):
    name: TracedValue = Field(default_factory=_tv)
    payer_id: TracedValue = Field(default_factory=_tv)
    prior_payer_paid: TracedValue = Field(default_factory=_tv)
    prior_payer_name: TracedValue = Field(default_factory=_tv)
    prior_claim_number: TracedValue = Field(default_factory=_tv)


class ClaimProvider(BaseModel):
    name: TracedValue = Field(default_factory=_tv)
    npi: TracedValue = Field(default_factory=_tv)
    tax_id: TracedValue = Field(default_factory=_tv)
    address_line1: TracedValue = Field(default_factory=_tv)
    city: TracedValue = Field(default_factory=_tv)
    state: TracedValue = Field(default_factory=_tv)
    zip_code: TracedValue = Field(default_factory=_tv)


class ClaimServiceLine(BaseModel):
    line_number: int
    service_date_from: TracedValue = Field(default_factory=_tv)
    service_date_to: TracedValue = Field(default_factory=_tv)
    place_of_service: TracedValue = Field(default_factory=_tv)
    procedure_code: TracedValue = Field(default_factory=_tv)  # CPT/HCPCS
    modifiers: TracedValue = Field(default_factory=_tv)  # comma-joined
    diagnosis_pointers: TracedValue = Field(default_factory=_tv)  # "1,2"
    charge_amount: TracedValue = Field(default_factory=_tv)
    units: TracedValue = Field(default_factory=_tv)
    prior_payer_paid: TracedValue = Field(default_factory=_tv)
    prior_payer_adjustments: TracedValue = Field(default_factory=_tv)


class ValidationIssue(BaseModel):
    severity: str  # "error" | "warning" | "info"
    field_path: str
    message: str
    rule_id: Optional[str] = None


class DraftClaim(BaseModel):
    """A CMS-1500 shaped draft claim with full provenance per field."""

    claim_id: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    form_type: str = "CMS-1500"

    patient: ClaimPatient = Field(default_factory=ClaimPatient)
    payer: ClaimPayer = Field(default_factory=ClaimPayer)
    provider: ClaimProvider = Field(default_factory=ClaimProvider)
    billing_provider: ClaimProvider = Field(default_factory=ClaimProvider)

    diagnosis_codes: TracedValue = Field(default_factory=_tv)  # comma-joined ICD-10
    service_lines: list[ClaimServiceLine] = Field(default_factory=list)

    total_charge: TracedValue = Field(default_factory=_tv)
    amount_paid: TracedValue = Field(default_factory=_tv)
    balance_due: TracedValue = Field(default_factory=_tv)

    validation_issues: list[ValidationIssue] = Field(default_factory=list)
    overall_confidence: float = 0.0
