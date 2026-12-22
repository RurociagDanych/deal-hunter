from __future__ import annotations

from pathlib import Path

from dh.analyzer.scoring import analyze_listing
from dh.analyzer.vision import apply_vision_review
from dh.models import Listing, SearchProfile, VisionGrade, VisionReview
from dh.report import render_report, write_report
from dh.storage import Storage


def test_report_renders_english_and_polish_with_traps_and_drops(tmp_path: Path) -> None:
    profile = SearchProfile(
        profile_id="espresso",
        product_name="Lelit Anna PID",
        language="pl",
        queries=["lelit anna pid"],
        max_price=2000,
        seller_questions=["Czy ekspres był regularnie odkamieniany?"],
    )
    with Storage(tmp_path / "deals.db") as storage:
        good = Listing(
            source="olx",
            id="1",
            profile_id="espresso",
            title="Lelit Anna PL41TEM PID",
            price=1500.0,
            location="Kraków",
            url="https://www.olx.pl/d/oferta/1.html",
            description="Komplet sit, tamper, stan świetny.",
            images=["https://img.example.com/1.jpg"],
            is_business=False,
        )
        trap = Listing(
            source="olx",
            id="2",
            profile_id="espresso",
            title="Lelit Anna tanio",
            price=1100.0,
            location="Łódź",
            url="https://www.olx.pl/d/oferta/2.html",
            description="Sprawny.",
            images=["https://img.example.com/2.jpg"],
        )
        storage.upsert_listing(good)
        storage.upsert_listing(good.model_copy(update={"price": 1350.0}))
        storage.upsert_listing(trap)

        for item in storage.get_listings("espresso"):
            storage.save_analysis(analyze_listing(item, profile))

        apply_vision_review(
            storage,
            VisionReview(
                profile_id="espresso",
                source="olx",
                listing_id="1",
                condition_grade=VisionGrade.VERY_GOOD,
                reject=False,
                summary="Czysta obudowa, widać wyświetlacz PID.",
                verified_specs="PID PL41TEM potwierdzony",
                images_hash="h1",
            ),
        )
        apply_vision_review(
            storage,
            VisionReview(
                profile_id="espresso",
                source="olx",
                listing_id="2",
                condition_grade=VisionGrade.REJECT,
                reject=True,
                reject_reason="Brak wyświetlacza PID (starsza wersja PL41EM) i ślady rdzy.",
                summary="To nie wersja PID.",
                images_hash="h2",
            ),
        )

        out = write_report(storage, profile, tmp_path / "report.md")
        pl_text = out.read_text(encoding="utf-8")
        assert "Raport okazji: Lelit Anna PID" in pl_text
        assert "Spadki cen" in pl_text
        assert "Pułapki odrzucone po zdjęciach" in pl_text
        assert "Czy ekspres był regularnie odkamieniany?" in pl_text

        en_text = render_report(storage, profile.model_copy(update={"language": "en"}))
        assert "Deal Report: Lelit Anna PID" in en_text
        assert "Visually Rejected Traps" in en_text
