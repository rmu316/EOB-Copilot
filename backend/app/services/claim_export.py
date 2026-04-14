"""Export a `DraftClaim` as JSON or a printable PDF.

The PDF is a single-page summary — not the CMS-1500 pixel-perfect form,
but a human-friendly representation that billers can review offline. The
JSON export is the canonical machine format that will ultimately be sent
to the clearinghouse (the insurance connection is out of scope for this
round).
"""
from __future__ import annotations

import io
import json
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.schemas.claim import DraftClaim


def claim_to_json_bytes(claim: DraftClaim) -> bytes:
    return json.dumps(claim.model_dump(mode="json"), indent=2).encode("utf-8")


def _tv(val: Any) -> str:
    if val is None:
        return ""
    v = val.value if hasattr(val, "value") else val
    return "" if v is None else str(v)


def claim_to_pdf_bytes(claim: DraftClaim) -> bytes:
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.5 * inch,
        rightMargin=0.5 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.5 * inch,
        title=f"Draft Claim {claim.claim_id}",
    )
    styles = getSampleStyleSheet()
    story = []

    story.append(Paragraph(f"<b>Draft Claim {claim.claim_id}</b>", styles["Title"]))
    story.append(Paragraph(f"Form: {claim.form_type}", styles["Normal"]))
    story.append(
        Paragraph(
            f"Overall confidence: {claim.overall_confidence:.0%}",
            styles["Normal"],
        )
    )
    story.append(Spacer(1, 0.2 * inch))

    def section(title: str, rows: list[tuple[str, str]]):
        story.append(Paragraph(f"<b>{title}</b>", styles["Heading3"]))
        t = Table(rows, colWidths=[2.0 * inch, 4.5 * inch])
        t.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                    ("BACKGROUND", (0, 0), (0, -1), colors.whitesmoke),
                    ("FONTSIZE", (0, 0), (-1, -1), 9),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ]
            )
        )
        story.append(t)
        story.append(Spacer(1, 0.15 * inch))

    p = claim.patient
    section(
        "Patient",
        [
            ("First name", _tv(p.first_name)),
            ("Last name", _tv(p.last_name)),
            ("DOB", _tv(p.dob)),
            ("Gender", _tv(p.gender)),
            ("Member ID", _tv(p.member_id)),
            ("Address", f"{_tv(p.address_line1)} {_tv(p.city)} {_tv(p.state)} {_tv(p.zip_code)}"),
        ],
    )

    py = claim.payer
    section(
        "Payer",
        [
            ("Name", _tv(py.name)),
            ("Payer ID", _tv(py.payer_id)),
            ("Prior payer", _tv(py.prior_payer_name)),
            ("Prior payer paid", _tv(py.prior_payer_paid)),
            ("Prior claim #", _tv(py.prior_claim_number)),
        ],
    )

    pr = claim.provider
    section(
        "Provider",
        [
            ("Name", _tv(pr.name)),
            ("NPI", _tv(pr.npi)),
            ("Tax ID", _tv(pr.tax_id)),
        ],
    )

    story.append(Paragraph("<b>Diagnoses</b>", styles["Heading3"]))
    story.append(Paragraph(_tv(claim.diagnosis_codes) or "(none)", styles["Normal"]))
    story.append(Spacer(1, 0.15 * inch))

    story.append(Paragraph("<b>Service lines</b>", styles["Heading3"]))
    header = [
        "#",
        "Date from",
        "Date to",
        "POS",
        "CPT",
        "Mods",
        "Dx ptrs",
        "Charge",
        "Units",
    ]
    rows: list[list[str]] = [header]
    for line in claim.service_lines:
        rows.append(
            [
                str(line.line_number),
                _tv(line.service_date_from),
                _tv(line.service_date_to),
                _tv(line.place_of_service),
                _tv(line.procedure_code),
                _tv(line.modifiers),
                _tv(line.diagnosis_pointers),
                _tv(line.charge_amount),
                _tv(line.units),
            ]
        )
    t = Table(rows, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("BACKGROUND", (0, 0), (-1, 0), colors.lightgrey),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 0.15 * inch))

    section(
        "Totals",
        [
            ("Total charge", _tv(claim.total_charge)),
            ("Amount paid (prior)", _tv(claim.amount_paid)),
            ("Balance due", _tv(claim.balance_due)),
        ],
    )

    if claim.validation_issues:
        story.append(Paragraph("<b>Validation issues</b>", styles["Heading3"]))
        for issue in claim.validation_issues:
            story.append(
                Paragraph(
                    f"[{issue.severity.upper()}] {issue.field_path}: {issue.message}",
                    styles["Normal"],
                )
            )

    doc.build(story)
    return buf.getvalue()
