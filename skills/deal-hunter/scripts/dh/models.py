"""Pydantic data models for search profiles, listings, analysis, and visual reviews."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_validator


class VisionGrade(StrEnum):
    """Standardized visual inspection grades."""

    MINT = "MINT"
    VERY_GOOD = "VERY_GOOD"
    GOOD = "GOOD"
    POOR = "POOR"
    REJECT = "REJECT"


_GRADE_ALIASES: dict[str, VisionGrade] = {
    "MINT": VisionGrade.MINT,
    "NEW": VisionGrade.MINT,
    "FABRYCZNY": VisionGrade.MINT,
    "VERY_GOOD": VisionGrade.VERY_GOOD,
    "VERY GOOD": VisionGrade.VERY_GOOD,
    "BDB": VisionGrade.VERY_GOOD,
    "BDB+": VisionGrade.VERY_GOOD,
    "GOOD": VisionGrade.GOOD,
    "DOBRY": VisionGrade.GOOD,
    "POOR": VisionGrade.POOR,
    "SLABY": VisionGrade.POOR,
    "SŁABY": VisionGrade.POOR,
    "REJECT": VisionGrade.REJECT,
    "ODRZUT": VisionGrade.REJECT,
}


def normalize_vision_grade(raw: str | VisionGrade) -> VisionGrade:
    """Normalize a vision grade string or alias into a canonical VisionGrade."""
    if isinstance(raw, VisionGrade):
        return raw
    cleaned = raw.strip().upper().replace("-", "_")
    if cleaned in _GRADE_ALIASES:
        return _GRADE_ALIASES[cleaned]
    raise ValueError(
        f"Unsupported vision grade {raw!r}; expected one of: "
        f"{', '.join(grade.value for grade in VisionGrade)}"
    )


class KeywordRule(BaseModel):
    """Weighted preference rule awarding points when any term matches a listing."""

    terms: list[str] = Field(min_length=1)
    weight: int = Field(default=8, ge=1, le=30)
    label: str | None = None

    @field_validator("terms")
    @classmethod
    def _clean_terms(cls, values: list[str]) -> list[str]:
        cleaned = [v.strip() for v in values if v.strip()]
        if not cleaned:
            raise ValueError("KeywordRule.terms must contain at least one non-empty term")
        return cleaned


class RequirementGroup(BaseModel):
    """Group of equivalent terms where a listing should match at least one."""

    name: str = Field(min_length=1)
    any_of: list[str] = Field(min_length=1)
    hard_reject_if_missing: bool = False

    @field_validator("any_of")
    @classmethod
    def _clean_any_of(cls, values: list[str]) -> list[str]:
        cleaned = [v.strip() for v in values if v.strip()]
        if not cleaned:
            raise ValueError("RequirementGroup.any_of must contain at least one non-empty term")
        return cleaned


class SearchProfile(BaseModel):
    """Reusable search configuration defining queries, filters, scoring, and vision checks."""

    profile_id: str = Field(min_length=1, max_length=64)
    product_name: str = Field(min_length=1)
    language: str = Field(default="en")
    currency: str = Field(default="PLN")
    queries: list[str] = Field(min_length=1)
    sources: list[str] = Field(default_factory=lambda: ["olx", "allegro_lokalnie"])
    olx_category_path: str | None = None
    min_price: float | None = Field(default=None, ge=0)
    target_price: float | None = Field(default=None, ge=0)
    max_price: float | None = Field(default=None, ge=0)
    seller_type: Literal["any", "private", "business"] = "any"
    location_preferred: list[str] = Field(default_factory=list)
    must_have_groups: list[RequirementGroup] = Field(default_factory=list)
    exclude_keywords: list[str] = Field(default_factory=list)
    preferred_keywords: list[KeywordRule] = Field(default_factory=list)
    vision_checklist: list[str] = Field(default_factory=list)
    vision_red_flags: list[str] = Field(default_factory=list)
    seller_questions: list[str] = Field(default_factory=list)

    @field_validator("queries")
    @classmethod
    def _clean_queries(cls, values: list[str]) -> list[str]:
        cleaned = [v.strip() for v in values if v.strip()]
        if not cleaned:
            raise ValueError("SearchProfile.queries must contain at least one non-empty query")
        return cleaned


class Listing(BaseModel):
    """Normalized marketplace or external product listing."""

    source: str
    id: str
    profile_id: str
    title: str
    price: float | None = None
    currency: str = "PLN"
    location: str = ""
    url: str
    description: str = ""
    images: list[str] = Field(default_factory=list)
    is_business: bool | None = None
    condition: str | None = None
    raw_params: dict[str, str] = Field(default_factory=dict)
    details_fetched: bool = False
    first_seen_at: str | None = None
    last_seen_at: str | None = None
    previous_price: float | None = None


class AnalysisResult(BaseModel):
    """Deterministic filter decision and 0-100 ranking score for a listing."""

    profile_id: str
    source: str
    listing_id: str
    score: int = Field(ge=0, le=100)
    rejected: bool
    reject_reasons: list[str] = Field(default_factory=list)
    matched_positives: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    score_breakdown: dict[str, int] = Field(default_factory=dict)
    vision_note: str | None = None


class VisionReview(BaseModel):
    """Structured multimodal photo review recorded for a listing."""

    profile_id: str
    source: str
    listing_id: str
    condition_grade: VisionGrade
    reject: bool
    reject_reason: str | None = None
    summary: str
    detected_issues: list[str] = Field(default_factory=list)
    verified_specs: str = ""
    images_hash: str
    reviewer: str = "agent:native"
    reviewed_at: str | None = None

    @field_validator("condition_grade", mode="before")
    @classmethod
    def _coerce_grade(cls, value: str | VisionGrade) -> VisionGrade:
        return normalize_vision_grade(value)


class ScrapeOutcome(BaseModel):
    """Outcome summary returned by a single scraper run."""

    source: str
    queries_run: int = 0
    listings: list[Listing] = Field(default_factory=list)
    blocked: bool = False
    error: str | None = None
