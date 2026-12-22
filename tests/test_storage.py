from __future__ import annotations

from pathlib import Path

from dh.models import AnalysisResult, Listing, VisionGrade, VisionReview
from dh.storage import Storage


def _listing(listing_id: str = "1", price: float = 500.0, profile_id: str = "bike") -> Listing:
    return Listing(
        source="olx",
        id=listing_id,
        profile_id=profile_id,
        title=f"Item {listing_id}",
        price=price,
        url=f"https://www.olx.pl/d/oferta/{listing_id}.html",
        description="Initial detailed description.",
        images=["https://img.example.com/1.jpg", "https://img.example.com/2.jpg"],
        details_fetched=True,
    )


def test_storage_tracks_price_drops_and_preserves_details(tmp_path: Path) -> None:
    with Storage(tmp_path / "deals.db") as storage:
        assert storage.upsert_listing(_listing("1", price=500.0)) is True
        assert storage.has_detailed_listing("bike", "olx", "1") is True

        # Shallower scrape with lower price should preserve description/images and record drop.
        shallow = Listing(
            source="olx",
            id="1",
            profile_id="bike",
            title="Item 1",
            price=420.0,
            url="https://www.olx.pl/d/oferta/1.html",
            description="",
            images=["https://img.example.com/1.jpg"],
            details_fetched=False,
        )
        assert storage.upsert_listing(shallow) is False

        stored = storage.get_listings("bike")
        assert len(stored) == 1
        assert stored[0].price == 420.0
        assert stored[0].previous_price == 500.0
        assert stored[0].description == "Initial detailed description."
        assert len(stored[0].images) == 2

        storage.save_analysis(
            AnalysisResult(
                profile_id="bike", source="olx", listing_id="1", score=82, rejected=False
            )
        )
        drops = storage.get_price_drops("bike")
        assert len(drops) == 1
        assert drops[0].id == "1"


def test_storage_isolates_profiles_and_detects_changed_listings(tmp_path: Path) -> None:
    with Storage(tmp_path / "deals.db") as storage:
        storage.upsert_listing(_listing("1", price=500.0, profile_id="p1"))
        storage.upsert_listing(_listing("1", price=300.0, profile_id="p2"))

        assert storage.count_listings("p1") == 1
        assert storage.count_listings("p2") == 1
        assert len(storage.get_unanalyzed_listings("p1")) == 1

        storage.save_analysis(
            AnalysisResult(profile_id="p1", source="olx", listing_id="1", score=75, rejected=False)
        )
        assert storage.get_unanalyzed_listings("p1") == []

        # Price change updates content_hash, marking listing for re-analysis.
        storage.upsert_listing(_listing("1", price=450.0, profile_id="p1"))
        assert len(storage.get_unanalyzed_listings("p1")) == 1

        review = VisionReview(
            profile_id="p1",
            source="olx",
            listing_id="1",
            condition_grade=VisionGrade.VERY_GOOD,
            reject=False,
            summary="Clean frame.",
            images_hash="abc123",
        )
        storage.save_vision_review(review)
        loaded = storage.get_vision_review("p1", "olx", "1")
        assert loaded is not None
        assert loaded.condition_grade == VisionGrade.VERY_GOOD
        assert storage.get_vision_review("p2", "olx", "1") is None
