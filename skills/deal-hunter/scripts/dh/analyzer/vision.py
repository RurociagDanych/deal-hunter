"""Local vision inbox exporter and native multimodal review importer."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import httpx

from dh.models import AnalysisResult, Listing, SearchProfile, VisionGrade, VisionReview
from dh.scrapers.allegro_lokalnie import ALLEGRO_GALLERY_RE
from dh.scrapers.base import DEFAULT_HEADERS
from dh.storage import Storage

GRADE_SCORE_DELTAS: dict[VisionGrade, int] = {
    VisionGrade.MINT: 5,
    VisionGrade.VERY_GOOD: 3,
    VisionGrade.GOOD: -2,
}


def compute_images_hash(urls: list[str]) -> str:
    """Compute a deterministic hash for a listing's ordered photo URLs."""
    return hashlib.sha1("|".join(urls).encode("utf-8")).hexdigest()[:16]


def _resolve_image_urls(listing: Listing, client: httpx.Client, max_images: int) -> list[str]:
    urls = list(listing.images)
    if listing.source == "allegro_lokalnie" and len(urls) <= 1:
        try:
            resp = client.get(listing.url)
            if resp.status_code == 200:
                found = ALLEGRO_GALLERY_RE.findall(resp.text)
                seen: set[str] = set()
                resolved = [u for u in found if not (u in seen or seen.add(u))]
                if resolved:
                    urls = resolved
        except Exception:
            pass
    return urls[:max_images]


def _download_images(urls: list[str], client: httpx.Client) -> list[tuple[str, bytes]]:
    downloaded: list[tuple[str, bytes]] = []
    for url in urls:
        try:
            resp = client.get(url)
            if resp.status_code == 200 and len(resp.content) > 2000:
                ct = resp.headers.get("content-type", "image/jpeg").split(";")[0].strip()
                if not ct.startswith("image/"):
                    ct = "image/jpeg"
                downloaded.append((ct, resp.content))
        except Exception:
            continue
    return downloaded


def export_vision_inbox(
    storage: Storage,
    profile: SearchProfile,
    out_dir: Path,
    top_n: int = 5,
    buffer: int = 3,
    max_images: int = 4,
    force: bool = False,
    http_client: httpx.Client | None = None,
) -> tuple[Path, list[dict]]:
    """Download photos of unreviewed TOP candidates and write manifest.json for agent vision."""
    out_dir.mkdir(parents=True, exist_ok=True)
    items: list[dict] = []

    owned_client = http_client is None
    client = http_client or httpx.Client(
        headers=DEFAULT_HEADERS,
        follow_redirects=True,
        timeout=25.0,
    )
    try:
        candidates = storage.get_ranked_results(profile.profile_id, limit=top_n + buffer)
        for rank, (listing, analysis) in enumerate(candidates, start=1):
            urls = _resolve_image_urls(listing, client, max_images)
            if not urls:
                continue
            images_hash = compute_images_hash(urls)
            cached = storage.get_vision_review(profile.profile_id, listing.source, listing.id)
            if not force and cached is not None and cached.images_hash == images_hash:
                continue

            downloaded = _download_images(urls, client)
            if not downloaded:
                continue

            saved_paths: list[str] = []
            safe_id = re.sub(r"[^a-zA-Z0-9_-]", "", listing.id)[:20] or "item"
            for idx, (mime, data) in enumerate(downloaded, start=1):
                ext = ".webp" if "webp" in mime else (".png" if "png" in mime else ".jpg")
                img_path = out_dir / f"rank{rank}_{listing.source}_{safe_id}_{idx}{ext}"
                img_path.write_bytes(data)
                saved_paths.append(str(img_path.resolve()))

            items.append(
                {
                    "profile_id": profile.profile_id,
                    "source": listing.source,
                    "listing_id": listing.id,
                    "rank": rank,
                    "score": analysis.score,
                    "title": listing.title,
                    "price": listing.price,
                    "currency": listing.currency,
                    "location": listing.location,
                    "url": listing.url,
                    "description_snippet": listing.description[:500],
                    "warnings": analysis.warnings,
                    "images_hash": images_hash,
                    "image_paths": saved_paths,
                }
            )
    finally:
        if owned_client:
            client.close()

    manifest = {
        "profile_id": profile.profile_id,
        "product_name": profile.product_name,
        "target_verified_count": top_n,
        "vision_checklist": profile.vision_checklist,
        "vision_red_flags": profile.vision_red_flags,
        "candidates": items,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return manifest_path, items


def apply_vision_review(
    storage: Storage,
    review: VisionReview,
    analysis: AnalysisResult | None = None,
) -> None:
    """Persist a VisionReview and apply its rejection or score adjustment to analysis_results."""
    storage.save_vision_review(review)
    if analysis is None:
        analysis = storage.get_analysis(review.profile_id, review.source, review.listing_id)
    if analysis is None:
        return

    if review.reject or review.condition_grade in (VisionGrade.POOR, VisionGrade.REJECT):
        analysis.rejected = True
        reason = (
            f"Visual inspection ({review.condition_grade.value}): "
            f"{review.reject_reason or review.summary}"
        )
        if reason not in analysis.reject_reasons:
            analysis.reject_reasons.append(reason)
        analysis.score = 0
        analysis.vision_note = f"[{review.condition_grade.value}] {review.summary}"
    else:
        delta = GRADE_SCORE_DELTAS.get(review.condition_grade, 0)
        analysis.score = max(0, min(100, analysis.score + delta))
        analysis.vision_note = f"[{review.condition_grade.value}] {review.summary}"

    storage.save_analysis(analysis)


def import_vision_reviews(
    storage: Storage,
    profile_id: str,
    reviews_path: Path,
    default_reviewer: str = "agent:native",
) -> dict[str, int]:
    """Import native agent vision reviews from JSON into SQLite and update rankings."""
    raw = json.loads(reviews_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("Reviews JSON must be a list of review objects")

    stats = {"imported": 0, "rejected": 0}
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError("Each review entry must be a JSON object")

        raw_grade = entry.get("condition_grade") or VisionGrade.GOOD.value
        review = VisionReview(
            profile_id=str(entry.get("profile_id") or profile_id),
            source=str(entry["source"]),
            listing_id=str(entry["listing_id"]),
            condition_grade=raw_grade,
            reject=bool(entry.get("reject", False)),
            reject_reason=entry.get("reject_reason"),
            summary=str(entry.get("summary") or "").strip(),
            detected_issues=[
                str(issue).strip()
                for issue in (entry.get("detected_issues") or [])
                if str(issue).strip()
            ],
            verified_specs=str(entry.get("verified_specs") or "").strip(),
            images_hash=str(entry.get("images_hash") or "manual"),
            reviewer=str(entry.get("reviewer") or default_reviewer),
        )
        if review.condition_grade in (VisionGrade.POOR, VisionGrade.REJECT):
            review.reject = True
        if review.reject and not review.reject_reason:
            review.reject_reason = review.summary or "Poor condition detected in photos"

        apply_vision_review(storage, review)
        stats["imported"] += 1
        if review.reject:
            stats["rejected"] += 1

    return stats
