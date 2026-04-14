"""Provenance is the heart of the EOB Copilot's transparency promise.

Every value on a draft claim carries a `SourceCitation` that points back to
where (in the original EOB) the value came from, which model extracted it,
and how confident that model was. This is what lets the UI display
"click a field -> highlight on the original document".
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class BoundingBox(BaseModel):
    """Normalized page coordinates (0..1) for highlight overlays."""

    x0: float
    y0: float
    x1: float
    y1: float


class SourceCitation(BaseModel):
    """Pointer from a claim field back to its origin in the EOB."""

    # Where in the document
    page: int = Field(..., description="1-indexed page number of the EOB")
    bbox: Optional[BoundingBox] = Field(
        default=None,
        description="Normalized bounding box on the page, if OCR could locate it",
    )
    snippet: str = Field(
        ..., description="Verbatim text from the EOB that supports the value"
    )

    # How it was extracted
    extraction_step: Literal[
        "ocr", "structured_extraction", "mapping", "validation", "user_override"
    ] = Field(..., description="Pipeline stage that produced this value")
    model: str = Field(..., description="Model id used for this step")
    confidence: float = Field(
        ..., ge=0.0, le=1.0, description="Model-reported confidence 0..1"
    )

    # Optional RAG attribution
    rag_citation_ids: list[str] = Field(
        default_factory=list,
        description="IDs of RAG documents that influenced the extraction",
    )
    reasoning: Optional[str] = Field(
        default=None,
        description="Short rationale (shown in the 'why this value' popover)",
    )


class TracedValue(BaseModel):
    """A value + its full provenance chain.

    Lists are preferred over a single citation because a claim field may be
    assembled from more than one EOB region (e.g. a subscriber name split
    across two lines).
    """

    value: Optional[str | int | float | bool] = None
    citations: list[SourceCitation] = Field(default_factory=list)
    user_edited: bool = False
    original_value: Optional[str | int | float | bool] = None
