from __future__ import annotations

import json
from pathlib import Path

from typer.testing import CliRunner

from deal_hunter import app

runner = CliRunner()


def test_cli_end_to_end_import_analyze_vision_and_report(tmp_path: Path) -> None:
    data_dir = tmp_path / "data"
    draft = tmp_path / "draft_profile.json"
    draft.write_text(
        json.dumps(
            {
                "profile_id": "keyboard-hhkb",
                "product_name": "HHKB Hybrid Type-S",
                "language": "en",
                "queries": ["hhkb hybrid type-s"],
                "max_price": 1100,
                "vision_checklist": ["Verify ANSI layout and clean keycaps"],
                "seller_questions": ["Is original USB-C cable and box included?"],
            }
        ),
        encoding="utf-8",
    )

    res_doc = runner.invoke(app, ["doctor"])
    assert res_doc.exit_code == 0

    res_init = runner.invoke(app, ["init-profile", str(draft), "--data-dir", str(data_dir)])
    assert res_init.exit_code == 0
    profile_path = data_dir / "keyboard-hhkb" / "profile.json"
    assert profile_path.is_file()

    leads = tmp_path / "leads.json"
    leads.write_text(
        json.dumps(
            [
                {
                    "source": "olx",
                    "id": "kb1",
                    "title": "HHKB Professional Hybrid Type-S Charcoal",
                    "price": 880,
                    "location": "Wrocław",
                    "url": "https://www.olx.pl/d/oferta/kb1.html",
                    "description": "Purchased in 2025, barely used, original box.",
                    "images": ["https://img.example.com/kb1.jpg"],
                    "is_business": False,
                }
            ]
        ),
        encoding="utf-8",
    )
    res_imp = runner.invoke(app, ["import-listings", str(profile_path), str(leads)])
    assert res_imp.exit_code == 0

    res_ana = runner.invoke(app, ["analyze", str(profile_path)])
    assert res_ana.exit_code == 0

    reviews = tmp_path / "reviews.json"
    reviews.write_text(
        json.dumps(
            [
                {
                    "source": "olx",
                    "listing_id": "kb1",
                    "condition_grade": "MINT",
                    "reject": False,
                    "summary": "Clean matte keycaps, ANSI layout confirmed.",
                    "detected_issues": [],
                    "verified_specs": "Type-S badge visible on top right",
                    "images_hash": "manual-hash",
                }
            ]
        ),
        encoding="utf-8",
    )
    res_vis = runner.invoke(app, ["vision-import", str(profile_path), str(reviews)])
    assert res_vis.exit_code == 0

    report_file = data_dir / "keyboard-hhkb" / "report.md"
    assert report_file.is_file()
    report_text = report_file.read_text(encoding="utf-8")
    assert "HHKB Professional Hybrid Type-S Charcoal" in report_text
    assert "`MINT`" in report_text

    res_status = runner.invoke(app, ["status", "--data-dir", str(data_dir)])
    assert res_status.exit_code == 0
    assert "keyboard-hhkb" in res_status.stdout
