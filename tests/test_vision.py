from __future__ import annotations

import json
from pathlib import Path

import httpx

from dh.analyzer.scoring import analyze_listing
from dh.analyzer.vision import export_vision_inbox, import_vision_reviews
from dh.models import Listing, SearchProfile, VisionGrade
from dh.storage import Storage


def _fake_jpeg_bytes() -> bytes:
    return b"\xff\xd8\xff\xe0" + (b"\x00" * 2500)


def test_vision_export_downloads_photos_and_skips_unchanged_cached_reviews(tmp_path: Path) -> None:
    profile = SearchProfile(
        profile_id="lens",
        product_name="Sony 35mm f/1.8",
        queries=["sony 35mm 1.8"],
        max_price=2200,
        vision_checklist=["Check front glass for scratches or fungus"],
        vision_red_flags=["Fungus or cracked glass"],
    )
    listing_good = Listing(
        source="olx",
        id="10",
        profile_id="lens",
        title="Sony FE 35mm f/1.8",
        price=1700.0,
        url="https://www.olx.pl/d/oferta/10.html",
        description="Clean optics, hood and caps included.",
        images=["https://img.example.com/a.jpg", "https://img.example.com/b.jpg"],
        is_business=False,
        details_fetched=True,
    )
    listing_trap = Listing(
        source="olx",
        id="11",
        profile_id="lens",
        title="Sony FE 35mm f/1.8 bargain",
        price=1500.0,
        url="https://www.olx.pl/d/oferta/11.html",
        description="Great lens.",
        images=["https://img.example.com/c.jpg"],
        is_business=False,
        details_fetched=True,
    )

    transport = httpx.MockTransport(
        lambda request: httpx.Response(
            200,
            content=_fake_jpeg_bytes(),
            headers={"content-type": "image/jpeg"},
        )
    )

    with (
        Storage(tmp_path / "deals.db") as storage,
        httpx.Client(transport=transport) as client,
    ):
        for item in (listing_good, listing_trap):
            storage.upsert_listing(item)
            storage.save_analysis(analyze_listing(item, profile))

        inbox = tmp_path / "vision_inbox"
        manifest_path, exported = export_vision_inbox(
            storage, profile, inbox, top_n=5, buffer=2, http_client=client
        )
        assert len(exported) == 2
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        assert manifest["vision_checklist"] == ["Check front glass for scratches or fungus"]
        assert all(Path(p).is_file() for item in exported for p in item["image_paths"])

        by_id = {item["listing_id"]: item for item in exported}
        reviews_path = inbox / "reviews.json"
        reviews_path.write_text(
            json.dumps(
                [
                    {
                        "source": "olx",
                        "listing_id": "10",
                        "condition_grade": "MINT",
                        "reject": False,
                        "summary": "Front and rear glass spotless, hood included.",
                        "detected_issues": [],
                        "verified_specs": "Original ALC-SH159 hood visible",
                        "images_hash": by_id["10"]["images_hash"],
                    },
                    {
                        "source": "olx",
                        "listing_id": "11",
                        "condition_grade": "ODRZUT",
                        "reject": True,
                        "reject_reason": "Visible scratch across front element.",
                        "summary": "Deep scratch on front glass contradicts description.",
                        "detected_issues": ["Scratched front element"],
                        "verified_specs": "Missing lens hood",
                        "images_hash": by_id["11"]["images_hash"],
                    },
                ]
            ),
            encoding="utf-8",
        )

        stats = import_vision_reviews(storage, profile.profile_id, reviews_path)
        assert stats == {"imported": 2, "rejected": 1}

        ranked = storage.get_ranked_results("lens", limit=10)
        assert [item.id for item, _ in ranked] == ["10"]
        traps = storage.get_rejected_by_vision("lens")
        assert len(traps) == 1
        assert traps[0][0].id == "11"
        assert traps[0][1].condition_grade == VisionGrade.REJECT

        # Second export skips already reviewed unchanged images.
        _, second_export = export_vision_inbox(
            storage, profile, inbox, top_n=5, buffer=2, http_client=client
        )
        assert second_export == []
