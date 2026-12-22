from __future__ import annotations

from dh.analyzer.filters import evaluate_hard_filters, term_matches
from dh.analyzer.scoring import analyze_listing
from dh.models import KeywordRule, Listing, RequirementGroup, SearchProfile


def _shoe_profile() -> SearchProfile:
    return SearchProfile(
        profile_id="trail-43",
        product_name="Trail running shoes EU 43",
        queries=["buty trailowe 43"],
        min_price=100,
        target_price=260,
        max_price=420,
        seller_type="private",
        location_preferred=["Warszawa"],
        must_have_groups=[
            RequirementGroup(
                name="Size EU 43",
                any_of=["43", "43 1/3", "27.5"],
                hard_reject_if_missing=True,
            ),
            RequirementGroup(
                name="Original box",
                any_of=["pudełko", "box"],
                hard_reject_if_missing=False,
            ),
        ],
        exclude_keywords=["damskie", "uszkodzone", r"re:rozmiar\s*45"],
        preferred_keywords=[
            KeywordRule(label="Vibram", terms=["vibram", "megagrip"], weight=12),
            KeywordRule(label="Hoka Speedgoat", terms=["speedgoat"], weight=15),
        ],
    )


def _listing(**overrides: object) -> Listing:
    base: dict[str, object] = {
        "source": "olx",
        "id": "101",
        "profile_id": "trail-43",
        "title": "Hoka Speedgoat 5 rozmiar 43 1/3 Vibram",
        "price": 250.0,
        "currency": "PLN",
        "location": "Warszawa, Ursynów",
        "url": "https://www.olx.pl/d/oferta/hoka-101.html",
        "description": (
            "Sprzedam mało używane buty trailowe Hoka Speedgoat 5 z podeszwą Vibram Megagrip. "
            "Przebieg około 50 km, oryginalne pudełko w zestawie, brak przetarć i uszkodzeń. "
            "Długość wkładki 27.5 cm, stan bardzo dobry, możliwość odbioru osobistego."
        ),
        "images": [f"https://img.example.com/{i}.jpg" for i in range(5)],
        "is_business": False,
        "details_fetched": True,
    }
    base.update(overrides)
    return Listing(**base)


def test_term_matches_enforces_word_boundaries_and_regex() -> None:
    assert term_matches("43", "Rozmiar 43 1/3")
    assert not term_matches("43", "Model 1430 gramów")
    assert term_matches(r"re:rozmiar\s*45", "Sprzedam buty rozmiar 45")
    assert not term_matches(r"re:rozmiar\s*45", "Sprzedam buty rozmiar 43")


def test_hard_filters_reject_price_seller_excluded_and_missing_required() -> None:
    profile = _shoe_profile()
    assert evaluate_hard_filters(_listing(), profile) == []

    over_budget = evaluate_hard_filters(_listing(price=500.0), profile)
    assert any("max_price" in r for r in over_budget)

    business = evaluate_hard_filters(_listing(is_business=True), profile)
    assert any("seller_type=private" in r for r in business)

    excluded = evaluate_hard_filters(_listing(title="Hoka damskie 43"), profile)
    assert any("damskie" in r for r in excluded)

    wrong_size = evaluate_hard_filters(
        _listing(title="Hoka Speedgoat 5 rozmiar 44", description="Brak rozmiaru"),
        profile,
    )
    assert any("Size EU 43" in r for r in wrong_size)


def test_scoring_rewards_target_price_preferences_and_price_drop() -> None:
    profile = _shoe_profile()
    great = analyze_listing(_listing(previous_price=320.0, price=250.0), profile)
    assert not great.rejected
    assert great.score >= 90
    assert any("Price drop" in p for p in great.matched_positives)
    assert any("Vibram" in p for p in great.matched_positives)

    mediocre = analyze_listing(
        _listing(
            title="Buty trailowe 43",
            price=410.0,
            location="Gdańsk",
            description="Używane.",
            images=["https://img.example.com/1.jpg"],
        ),
        profile,
    )
    assert not mediocre.rejected
    assert mediocre.score < great.score
    assert any("Unconfirmed in text: Original box" in w for w in mediocre.warnings)
