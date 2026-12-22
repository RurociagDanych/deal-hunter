"""Load, validate, normalize, and persist SearchProfile JSON files."""

from __future__ import annotations

import json
import re
from pathlib import Path

from dh.models import SearchProfile

SLUG_RE = re.compile(r"[^a-z0-9]+")
SUPPORTED_SOURCES = frozenset({"olx", "allegro_lokalnie", "vinted"})


def slugify_profile_id(raw: str) -> str:
    """Convert an arbitrary profile name into a clean lowercase slug."""
    slug = SLUG_RE.sub("-", raw.strip().lower()).strip("-")
    if not slug:
        raise ValueError(f"Cannot derive a valid profile_id from {raw!r}")
    return slug[:64]


def validate_profile(profile: SearchProfile) -> SearchProfile:
    """Validate cross-field invariants on a SearchProfile and normalize fields."""
    profile.profile_id = slugify_profile_id(profile.profile_id)
    if (
        profile.min_price is not None
        and profile.max_price is not None
        and profile.min_price > profile.max_price
    ):
        raise ValueError("min_price cannot exceed max_price")
    if (
        profile.target_price is not None
        and profile.max_price is not None
        and profile.target_price > profile.max_price
    ):
        raise ValueError("target_price cannot exceed max_price")
    if (
        profile.min_price is not None
        and profile.target_price is not None
        and profile.target_price < profile.min_price
    ):
        raise ValueError("target_price cannot be lower than min_price")

    normalized_sources: list[str] = []
    for source in profile.sources:
        cleaned = source.strip().lower()
        if cleaned not in SUPPORTED_SOURCES:
            raise ValueError(
                f"Unsupported scraper source {source!r}; "
                f"supported: {', '.join(sorted(SUPPORTED_SOURCES))}"
            )
        if cleaned not in normalized_sources:
            normalized_sources.append(cleaned)
    profile.sources = normalized_sources

    if profile.olx_category_path:
        profile.olx_category_path = profile.olx_category_path.strip("/")

    return profile


def load_profile(path: Path) -> SearchProfile:
    """Read and validate a SearchProfile from a JSON file."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Profile JSON must be a top-level object")
    profile = SearchProfile.model_validate(data)
    return validate_profile(profile)


def save_profile(profile: SearchProfile, path: Path) -> Path:
    """Validate and write a SearchProfile to disk as formatted JSON."""
    validated = validate_profile(profile)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(validated.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return path
