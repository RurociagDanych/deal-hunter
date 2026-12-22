from __future__ import annotations

from pathlib import Path

import pytest

from dh.models import KeywordRule, RequirementGroup, SearchProfile
from dh.profile import load_profile, save_profile, slugify_profile_id, validate_profile


def test_slugify_profile_id_normalizes_text() -> None:
    assert slugify_profile_id("Trail Shoes EU 43.5!") == "trail-shoes-eu-43-5"


def test_slugify_profile_id_rejects_empty() -> None:
    with pytest.raises(ValueError):
        slugify_profile_id("   !!! ")


def test_profile_save_and_load_roundtrip(tmp_path: Path) -> None:
    profile = SearchProfile(
        profile_id="Gravel Bike M",
        product_name="Gravel bike size M",
        language="pl",
        queries=["rower gravel M", "kellys soot 50"],
        sources=["OLX", "allegro_lokalnie", "olx"],
        olx_category_path="/sport-hobby/rowery/",
        min_price=2000,
        target_price=3500,
        max_price=4500,
        must_have_groups=[
            RequirementGroup(name="Frame M", any_of=["M", "54 cm"], hard_reject_if_missing=True)
        ],
        preferred_keywords=[KeywordRule(terms=["GRX"], weight=10, label="Shimano GRX")],
        vision_checklist=["Check frame welds and chainstay for cracks"],
        vision_red_flags=["Cracked carbon frame"],
    )
    dest = save_profile(profile, tmp_path / "profile.json")
    loaded = load_profile(dest)

    assert loaded.profile_id == "gravel-bike-m"
    assert loaded.sources == ["olx", "allegro_lokalnie"]
    assert loaded.olx_category_path == "sport-hobby/rowery"
    assert loaded.max_price == 4500


def test_validate_profile_rejects_inverted_price_bounds() -> None:
    profile = SearchProfile(
        profile_id="camera",
        product_name="Mirrorless camera",
        queries=["sony a6400"],
        min_price=4000,
        max_price=3000,
    )
    with pytest.raises(ValueError, match="min_price"):
        validate_profile(profile)


def test_validate_profile_rejects_unsupported_source() -> None:
    profile = SearchProfile(
        profile_id="camera",
        product_name="Mirrorless camera",
        queries=["sony a6400"],
        sources=["unknown_portal"],
    )
    with pytest.raises(ValueError, match="Unsupported scraper source"):
        validate_profile(profile)
