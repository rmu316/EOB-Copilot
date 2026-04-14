"""Structured representation of a parsed EOB.

This is what the structured-extraction stage emits. It's intentionally
narrower than a full X12 835 — we capture the fields that matter for
downstream claim generation and let the mapping stage do the rest.
"""
from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field


class PageText(BaseModel):
    """Raw OCR output for one page of the EOB."""

    page: int
    text: str
    width: float = 1.0
    height: float = 1.0


class EOBServiceLine(BaseModel):
    """A single service line on the EOB (one CPT/HCPCS per row)."""

    line_number: int
    service_date_from: Optional[str] = None  # ISO yyyy-mm-dd
    service_date_to: Optional[str] = None
    procedure_code: Optional[str] = None  # CPT / HCPCS
    modifiers: list[str] = Field(default_factory=list)
    units: Optional[float] = None
    place_of_service: Optional[str] = None
    billed_amount: Optional[float] = None
    allowed_amount: Optional[float] = None
    paid_amount: Optional[float] = None
    deductible: Optional[float] = None
    coinsurance: Optional[float] = None
    copay: Optional[float] = None
    patient_responsibility: Optional[float] = None
    adjustment_codes: list[str] = Field(default_factory=list)  # CARC codes
    remark_codes: list[str] = Field(default_factory=list)  # RARC codes
    diagnosis_pointers: list[str] = Field(default_factory=list)


class Party(BaseModel):
    name: Optional[str] = None
    npi: Optional[str] = None
    tax_id: Optional[str] = None
    address_line1: Optional[str] = None
    address_line2: Optional[str] = None
    city: Optional[str] = None
    state: Optional[str] = None
    zip_code: Optional[str] = None


class Patient(BaseModel):
    first_name: Optional[str] = None
    last_name: Optional[str] = None
    member_id: Optional[str] = None
    dob: Optional[str] = None  # ISO yyyy-mm-dd
    gender: Optional[str] = None


class Payer(BaseModel):
    name: Optional[str] = None
    payer_id: Optional[str] = None  # NAIC / clearinghouse id
    claim_number: Optional[str] = None
    check_number: Optional[str] = None
    check_date: Optional[str] = None


class ParsedEOB(BaseModel):
    """Canonical structured representation of an EOB."""

    payer: Payer = Field(default_factory=Payer)
    patient: Patient = Field(default_factory=Patient)
    subscriber: Patient = Field(default_factory=Patient)
    provider: Party = Field(default_factory=Party)
    billing_provider: Party = Field(default_factory=Party)

    claim_total_billed: Optional[float] = None
    claim_total_allowed: Optional[float] = None
    claim_total_paid: Optional[float] = None
    claim_total_patient_responsibility: Optional[float] = None

    service_lines: list[EOBServiceLine] = Field(default_factory=list)

    diagnosis_codes: list[str] = Field(default_factory=list)  # ICD-10
    notes: Optional[str] = None

    # Round-tripping the raw text is important for later auditability and
    # for the RAG feedback loop.
    raw_pages: list[PageText] = Field(default_factory=list)
