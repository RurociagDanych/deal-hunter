"""Deterministic 0-100 scoring engine driven by a SearchProfile."""

from __future__ import annotations

from dh.analyzer.filters import build_listing_text, evaluate_hard_filters, term_matches
from dh.models import AnalysisResult, Listing, SearchProfile


def _score_price(
    listing: Listing,
    profile: SearchProfile,
    positives: list[str],
    warnings: list[str],
) -> int:
    if listing.price is None:
        warnings.append("Price missing or negotiable")
        return 10

    if profile.max_price is not None and profile.max_price > 0:
        target = profile.target_price
        if target is None:
            target = (
                profile.min_price
                if profile.min_price is not None
                else round(profile.max_price * 0.65, 2)
            )
        if listing.price <= target:
            points = 35
            positives.append(f"Price at or below target ({listing.price:.0f} {listing.currency})")
        elif profile.max_price <= target:
            points = 20
        else:
            ratio = (profile.max_price - listing.price) / (profile.max_price - target)
            points = int(round(12 + max(0.0, min(1.0, ratio)) * 23))
    else:
        points = 20

    if listing.previous_price is not None and listing.price < listing.previous_price:
        drop_pct = ((listing.previous_price - listing.price) / listing.previous_price) * 100
        bonus = min(5, max(2, int(round(drop_pct / 4))))
        points = min(35, points + bonus)
        positives.append(
            f"Price drop: {listing.previous_price:.0f} -> {listing.price:.0f} {listing.currency} "
            f"(-{drop_pct:.0f}%)"
        )

    return points


def _score_preferences(
    text: str,
    profile: SearchProfile,
    positives: list[str],
) -> int:
    if not profile.preferred_keywords:
        return 15
    points = 0
    for rule in profile.preferred_keywords:
        if any(term_matches(term, text) for term in rule.terms):
            points += rule.weight
            label = rule.label or rule.terms[0]
            positives.append(f"Preferred match: {label}")
    return min(30, points)


def _score_requirements(
    text: str,
    profile: SearchProfile,
    positives: list[str],
    warnings: list[str],
) -> int:
    if not profile.must_have_groups:
        return 15
    matched = 0
    for group in profile.must_have_groups:
        if any(term_matches(term, text) for term in group.any_of):
            matched += 1
            positives.append(f"Spec confirmed in text: {group.name}")
        else:
            warnings.append(f"Unconfirmed in text: {group.name}")
    return int(round((matched / len(profile.must_have_groups)) * 15))


def _score_quality(
    listing: Listing,
    profile: SearchProfile,
    positives: list[str],
    warnings: list[str],
) -> int:
    points = 0

    photo_count = len(listing.images)
    if photo_count >= 5:
        points += 7
    elif photo_count >= 2:
        points += 5
    elif photo_count == 1:
        points += 2
        warnings.append("Only 1 photo available")
    else:
        warnings.append("No photos attached")

    desc_len = len(listing.description.strip())
    if desc_len >= 250:
        points += 6
    elif desc_len >= 80:
        points += 4
    elif desc_len > 0:
        points += 2
    else:
        warnings.append("Empty listing description")

    if profile.location_preferred:
        if any(term_matches(loc, listing.location) for loc in profile.location_preferred):
            points += 4
            positives.append(f"Preferred location: {listing.location}")
    else:
        points += 3

    if listing.is_business is False:
        points += 3
        positives.append("Private seller")
    else:
        points += 1

    return min(20, points)


def analyze_listing(listing: Listing, profile: SearchProfile) -> AnalysisResult:
    """Run hard-reject filters and 0-100 deterministic scoring on a single listing."""
    reject_reasons = evaluate_hard_filters(listing, profile)
    if reject_reasons:
        return AnalysisResult(
            profile_id=profile.profile_id,
            source=listing.source,
            listing_id=listing.id,
            score=0,
            rejected=True,
            reject_reasons=reject_reasons,
            score_breakdown={},
        )

    text = build_listing_text(listing)
    positives: list[str] = []
    warnings: list[str] = []

    price_pts = _score_price(listing, profile, positives, warnings)
    pref_pts = _score_preferences(text, profile, positives)
    req_pts = _score_requirements(text, profile, positives, warnings)
    qual_pts = _score_quality(listing, profile, positives, warnings)
    total = max(0, min(100, price_pts + pref_pts + req_pts + qual_pts))

    return AnalysisResult(
        profile_id=profile.profile_id,
        source=listing.source,
        listing_id=listing.id,
        score=total,
        rejected=False,
        reject_reasons=[],
        matched_positives=positives,
        warnings=warnings,
        score_breakdown={
            "price": price_pts,
            "preferences": pref_pts,
            "requirements": req_pts,
            "quality": qual_pts,
        },
    )
