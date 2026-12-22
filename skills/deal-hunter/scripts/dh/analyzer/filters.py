"""Deterministic profile-driven hard-reject filters for marketplace listings."""

from __future__ import annotations

import re

from dh.models import Listing, SearchProfile


def build_listing_text(listing: Listing) -> str:
    """Combine listing title, parameters, condition, and description into searchable text."""
    params_text = " ".join(f"{k} {v}" for k, v in listing.raw_params.items())
    parts = [listing.title, params_text, listing.condition or "", listing.description]
    return "\n".join(part for part in parts if part)


def term_matches(term: str, text: str) -> bool:
    """Match a keyword or 're:<pattern>' expression case-insensitively with word boundaries."""
    cleaned = term.strip()
    if not cleaned:
        return False
    if cleaned.startswith("re:"):
        pattern = cleaned[3:].strip()
        if not pattern:
            return False
        return re.search(pattern, text, re.IGNORECASE) is not None

    escaped = re.escape(cleaned)
    prefix = r"(?<!\w)" if cleaned[0].isalnum() else ""
    suffix = r"(?!\w)" if cleaned[-1].isalnum() else ""
    return re.search(f"{prefix}{escaped}{suffix}", text, re.IGNORECASE) is not None


def evaluate_hard_filters(listing: Listing, profile: SearchProfile) -> list[str]:
    """Return a list of hard-reject reasons for a listing; empty list means accepted."""
    reasons: list[str] = []

    if listing.price is not None:
        if profile.max_price is not None and listing.price > profile.max_price:
            reasons.append(
                f"Price {listing.price:.0f} {listing.currency} exceeds max_price "
                f"{profile.max_price:.0f} {profile.currency}"
            )
        if profile.min_price is not None and listing.price < profile.min_price:
            reasons.append(
                f"Price {listing.price:.0f} {listing.currency} below min_price "
                f"{profile.min_price:.0f} {profile.currency}"
            )

    if profile.seller_type == "private" and listing.is_business is True:
        reasons.append("Business seller excluded by seller_type=private")
    elif profile.seller_type == "business" and listing.is_business is False:
        reasons.append("Private seller excluded by seller_type=business")

    text = build_listing_text(listing)

    for keyword in profile.exclude_keywords:
        if term_matches(keyword, text):
            reasons.append(f"Matched excluded keyword: {keyword}")

    for group in profile.must_have_groups:
        if not group.hard_reject_if_missing:
            continue
        if not any(term_matches(term, text) for term in group.any_of):
            reasons.append(f"Missing required specification: {group.name}")

    return reasons
