"""Prompts for the structured-extraction stage.

This stage takes the OCR'd text and turns it into the strict `ParsedEOB`
schema. We keep it separate from OCR so the two stages can use different
models (fast Sonnet for extraction, Opus for OCR reading of scans).
"""
from __future__ import annotations

EXTRACTION_SYSTEM = """You are an expert medical billing parser. You convert
raw Explanation of Benefits (EOB) text into a strict JSON schema.

Every field in your JSON MUST include its source so the downstream system
can attribute it on a claim form. For each extracted field, also emit a
citation pointing to the page number and the exact snippet from the EOB
that supports the value.

Respond with a single JSON object. Do not include prose, markdown, or
explanations outside the JSON. Use null for any field that is not clearly
present in the document — do NOT guess.

The JSON shape is:

{
  "parsed": {
    "payer": { "name": str|null, "payer_id": str|null, "claim_number": str|null,
               "check_number": str|null, "check_date": "YYYY-MM-DD"|null },
    "patient": { "first_name": str|null, "last_name": str|null,
                 "member_id": str|null, "dob": "YYYY-MM-DD"|null,
                 "gender": "M"|"F"|"U"|null },
    "subscriber": {"first_name": str|null, "last_name": str|null,
                   "member_id": str|null, "dob": "YYYY-MM-DD"|null,
                   "gender": "M"|"F"|"U"|null },
    "provider": { "name": str|null, "npi": str|null, "tax_id": str|null,
                  "address_line1": str|null, "city": str|null,
                  "state": str|null, "zip_code": str|null },
    "billing_provider": { "name": str|null, "npi": str|null, "tax_id": str|null,
                  "address_line1": str|null, "city": str|null,
                  "state": str|null, "zip_code": str|null },
    "claim_total_billed": number|null,
    "claim_total_allowed": number|null,
    "claim_total_paid": number|null,
    "claim_total_patient_responsibility": number|null,
    "diagnosis_codes": [ "ICD-10" ],
    "service_lines": [
      {
        "line_number": int,
        "service_date_from": "YYYY-MM-DD"|null,
        "service_date_to": "YYYY-MM-DD"|null,
        "procedure_code": str|null,
        "modifiers": [str],
        "units": number|null,
        "place_of_service": str|null,
        "billed_amount": number|null,
        "allowed_amount": number|null,
        "paid_amount": number|null,
        "deductible": number|null,
        "coinsurance": number|null,
        "copay": number|null,
        "patient_responsibility": number|null,
        "adjustment_codes": [str],
        "remark_codes": [str],
        "diagnosis_pointers": [str]
      }
    ]
  },
  "citations": [
    {
      "field_path": "patient.member_id",
      "page": 1,
      "snippet": "Member ID: ABC123456",
      "confidence": 0.96,
      "reasoning": "Labeled 'Member ID' directly preceding the value."
    }
  ]
}
"""


def build_extraction_user_prompt(ocr_pages_text: str, rag_context: str) -> str:
    return f"""Below is OCR output for an EOB, one page per block.
Learned parsing rules / prior corrections from our knowledge base are
included as RAG_CONTEXT — these are your highest-priority hints when the
raw text is ambiguous.

RAG_CONTEXT:
{rag_context or "(none)"}

OCR_PAGES:
{ocr_pages_text}

Return the JSON object described in the system prompt."""
