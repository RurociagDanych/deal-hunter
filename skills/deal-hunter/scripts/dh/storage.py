"""SQLite persistence layer for listings, price history, analysis results, and vision reviews."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from dh.models import AnalysisResult, Listing, VisionGrade, VisionReview
from dh.storage_schema import SCHEMA_SQL


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def compute_content_hash(listing: Listing) -> str:
    """Compute a stable hash of listing fields that affect deterministic analysis."""
    payload = {
        "title": listing.title,
        "price": listing.price,
        "location": listing.location,
        "description": listing.description,
        "is_business": listing.is_business,
        "condition": listing.condition,
        "raw_params": listing.raw_params,
        "images": listing.images,
    }
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha1(encoded).hexdigest()[:16]


class Storage:
    """Context-managed SQLite store scoped per search profile."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA_SQL)
        self._conn.commit()

    def __enter__(self) -> Storage:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying SQLite connection."""
        self._conn.close()

    def has_detailed_listing(self, profile_id: str, source: str, listing_id: str) -> bool:
        """Return True if a listing already has fetched detail content in the cache."""
        row = self._conn.execute(
            "SELECT details_fetched FROM listings WHERE profile_id = ? AND source = ? AND id = ?",
            (profile_id, source, listing_id),
        ).fetchone()
        return bool(row and row["details_fetched"])

    def upsert_listing(self, listing: Listing) -> bool:
        """Insert or update a listing and record price changes. Returns True for new listings."""
        now = _now_iso()
        existing = self._conn.execute(
            "SELECT * FROM listings WHERE profile_id = ? AND source = ? AND id = ?",
            (listing.profile_id, listing.source, listing.id),
        ).fetchone()

        if existing is None:
            content_hash = compute_content_hash(listing)
            self._conn.execute(
                """
                INSERT INTO listings (
                    profile_id, source, id, title, price, currency, location, url,
                    description, images_json, is_business, condition, raw_params_json,
                    details_fetched, content_hash, first_seen_at, last_seen_at, previous_price
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, NULL)
                """,
                (
                    listing.profile_id,
                    listing.source,
                    listing.id,
                    listing.title,
                    listing.price,
                    listing.currency,
                    listing.location,
                    listing.url,
                    listing.description,
                    json.dumps(listing.images, ensure_ascii=False),
                    None if listing.is_business is None else int(listing.is_business),
                    listing.condition,
                    json.dumps(listing.raw_params, ensure_ascii=False),
                    int(listing.details_fetched),
                    content_hash,
                    now,
                    now,
                ),
            )
            if listing.price is not None:
                self._conn.execute(
                    """
                    INSERT INTO price_history (profile_id, source, listing_id, price, recorded_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (listing.profile_id, listing.source, listing.id, listing.price, now),
                )
            self._conn.commit()
            return True

        # Preserve already-fetched detail fields when a shallower card scrape runs later.
        description = listing.description or existing["description"]
        existing_images = json.loads(existing["images_json"])
        images = listing.images if len(listing.images) >= len(existing_images) else existing_images
        existing_params = json.loads(existing["raw_params_json"])
        raw_params = listing.raw_params or existing_params
        details_fetched = bool(listing.details_fetched or existing["details_fetched"])
        is_business = (
            listing.is_business
            if listing.is_business is not None
            else (None if existing["is_business"] is None else bool(existing["is_business"]))
        )
        location = listing.location or existing["location"]
        condition = listing.condition or existing["condition"]

        old_price = existing["price"]
        new_price = listing.price if listing.price is not None else old_price
        previous_price = existing["previous_price"]
        if old_price is not None and new_price is not None and old_price != new_price:
            previous_price = old_price
            self._conn.execute(
                """
                INSERT INTO price_history (profile_id, source, listing_id, price, recorded_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (listing.profile_id, listing.source, listing.id, new_price, now),
            )

        merged = listing.model_copy(
            update={
                "price": new_price,
                "location": location,
                "description": description,
                "images": images,
                "is_business": is_business,
                "condition": condition,
                "raw_params": raw_params,
                "details_fetched": details_fetched,
            }
        )
        content_hash = compute_content_hash(merged)

        self._conn.execute(
            """
            UPDATE listings
            SET title = ?, price = ?, currency = ?, location = ?, url = ?,
                description = ?, images_json = ?, is_business = ?, condition = ?,
                raw_params_json = ?, details_fetched = ?, content_hash = ?,
                last_seen_at = ?, previous_price = ?
            WHERE profile_id = ? AND source = ? AND id = ?
            """,
            (
                merged.title,
                merged.price,
                merged.currency,
                merged.location,
                merged.url,
                merged.description,
                json.dumps(merged.images, ensure_ascii=False),
                None if merged.is_business is None else int(merged.is_business),
                merged.condition,
                json.dumps(merged.raw_params, ensure_ascii=False),
                int(merged.details_fetched),
                content_hash,
                now,
                previous_price,
                listing.profile_id,
                listing.source,
                listing.id,
            ),
        )
        self._conn.commit()
        return False

    def _row_to_listing(self, row: sqlite3.Row) -> Listing:
        return Listing(
            source=row["source"],
            id=row["id"],
            profile_id=row["profile_id"],
            title=row["title"],
            price=row["price"],
            currency=row["currency"],
            location=row["location"],
            url=row["url"],
            description=row["description"],
            images=json.loads(row["images_json"]),
            is_business=None if row["is_business"] is None else bool(row["is_business"]),
            condition=row["condition"],
            raw_params=json.loads(row["raw_params_json"]),
            details_fetched=bool(row["details_fetched"]),
            first_seen_at=row["first_seen_at"],
            last_seen_at=row["last_seen_at"],
            previous_price=row["previous_price"],
        )

    def _row_to_analysis(self, row: sqlite3.Row) -> AnalysisResult:
        return AnalysisResult(
            profile_id=row["profile_id"],
            source=row["source"],
            listing_id=row["listing_id"],
            score=row["score"],
            rejected=bool(row["rejected"]),
            reject_reasons=json.loads(row["reject_reasons_json"]),
            matched_positives=json.loads(row["matched_positives_json"]),
            warnings=json.loads(row["warnings_json"]),
            score_breakdown=json.loads(row["score_breakdown_json"]),
            vision_note=row["vision_note"],
        )

    def count_listings(self, profile_id: str) -> int:
        """Count stored listings for a profile."""
        row = self._conn.execute(
            "SELECT COUNT(*) AS cnt FROM listings WHERE profile_id = ?",
            (profile_id,),
        ).fetchone()
        return int(row["cnt"]) if row else 0

    def get_listings(self, profile_id: str) -> list[Listing]:
        """Return all stored listings for a profile."""
        rows = self._conn.execute(
            "SELECT * FROM listings WHERE profile_id = ? ORDER BY last_seen_at DESC",
            (profile_id,),
        ).fetchall()
        return [self._row_to_listing(r) for r in rows]

    def get_unanalyzed_listings(self, profile_id: str) -> list[Listing]:
        """Return listings that have no analysis or changed since last analysis."""
        rows = self._conn.execute(
            """
            SELECT l.*
            FROM listings l
            LEFT JOIN analysis_results a
                ON l.profile_id = a.profile_id
               AND l.source = a.source
               AND l.id = a.listing_id
            WHERE l.profile_id = ?
              AND (a.listing_id IS NULL OR a.analyzed_hash != l.content_hash)
            """,
            (profile_id,),
        ).fetchall()
        return [self._row_to_listing(r) for r in rows]

    def save_analysis(self, result: AnalysisResult) -> None:
        """Persist an AnalysisResult aligned to the listing's current content_hash."""
        row = self._conn.execute(
            "SELECT content_hash FROM listings WHERE profile_id = ? AND source = ? AND id = ?",
            (result.profile_id, result.source, result.listing_id),
        ).fetchone()
        content_hash = row["content_hash"] if row else ""
        self._conn.execute(
            """
            INSERT INTO analysis_results (
                profile_id, source, listing_id, analyzed_hash, score, rejected,
                reject_reasons_json, matched_positives_json, warnings_json,
                score_breakdown_json, vision_note, analyzed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_id, source, listing_id) DO UPDATE SET
                analyzed_hash = excluded.analyzed_hash,
                score = excluded.score,
                rejected = excluded.rejected,
                reject_reasons_json = excluded.reject_reasons_json,
                matched_positives_json = excluded.matched_positives_json,
                warnings_json = excluded.warnings_json,
                score_breakdown_json = excluded.score_breakdown_json,
                vision_note = excluded.vision_note,
                analyzed_at = excluded.analyzed_at
            """,
            (
                result.profile_id,
                result.source,
                result.listing_id,
                content_hash,
                result.score,
                int(result.rejected),
                json.dumps(result.reject_reasons, ensure_ascii=False),
                json.dumps(result.matched_positives, ensure_ascii=False),
                json.dumps(result.warnings, ensure_ascii=False),
                json.dumps(result.score_breakdown, ensure_ascii=False),
                result.vision_note,
                _now_iso(),
            ),
        )
        self._conn.commit()

    def get_analysis(self, profile_id: str, source: str, listing_id: str) -> AnalysisResult | None:
        """Fetch a single stored AnalysisResult."""
        row = self._conn.execute(
            """
            SELECT * FROM analysis_results
            WHERE profile_id = ? AND source = ? AND listing_id = ?
            """,
            (profile_id, source, listing_id),
        ).fetchone()
        return self._row_to_analysis(row) if row else None

    def get_ranked_results(
        self,
        profile_id: str,
        limit: int = 20,
        include_rejected: bool = False,
    ) -> list[tuple[Listing, AnalysisResult]]:
        """Return listings joined with their analysis ordered by score descending."""
        where_clause = "WHERE l.profile_id = ?"
        if not include_rejected:
            where_clause += " AND a.rejected = 0"
        rows = self._conn.execute(
            f"""
            SELECT
                l.*,
                a.score AS a_score,
                a.rejected AS a_rejected,
                a.reject_reasons_json AS a_reject_reasons_json,
                a.matched_positives_json AS a_matched_positives_json,
                a.warnings_json AS a_warnings_json,
                a.score_breakdown_json AS a_score_breakdown_json,
                a.vision_note AS a_vision_note
            FROM listings l
            JOIN analysis_results a
                ON l.profile_id = a.profile_id
               AND l.source = a.source
               AND l.id = a.listing_id
            {where_clause}
            ORDER BY a.rejected ASC, a.score DESC, COALESCE(l.price, 1e12) ASC
            LIMIT ?
            """,
            (profile_id, limit),
        ).fetchall()

        results: list[tuple[Listing, AnalysisResult]] = []
        for row in rows:
            listing = self._row_to_listing(row)
            analysis = AnalysisResult(
                profile_id=row["profile_id"],
                source=row["source"],
                listing_id=row["id"],
                score=row["a_score"],
                rejected=bool(row["a_rejected"]),
                reject_reasons=json.loads(row["a_reject_reasons_json"]),
                matched_positives=json.loads(row["a_matched_positives_json"]),
                warnings=json.loads(row["a_warnings_json"]),
                score_breakdown=json.loads(row["a_score_breakdown_json"]),
                vision_note=row["a_vision_note"],
            )
            results.append((listing, analysis))
        return results

    def save_vision_review(self, review: VisionReview) -> None:
        """Persist or overwrite a VisionReview for a listing."""
        reviewed_at = review.reviewed_at or _now_iso()
        self._conn.execute(
            """
            INSERT INTO vision_reviews (
                profile_id, source, listing_id, condition_grade, reject,
                reject_reason, summary, detected_issues_json, verified_specs,
                images_hash, reviewer, reviewed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(profile_id, source, listing_id) DO UPDATE SET
                condition_grade = excluded.condition_grade,
                reject = excluded.reject,
                reject_reason = excluded.reject_reason,
                summary = excluded.summary,
                detected_issues_json = excluded.detected_issues_json,
                verified_specs = excluded.verified_specs,
                images_hash = excluded.images_hash,
                reviewer = excluded.reviewer,
                reviewed_at = excluded.reviewed_at
            """,
            (
                review.profile_id,
                review.source,
                review.listing_id,
                review.condition_grade.value,
                int(review.reject),
                review.reject_reason,
                review.summary,
                json.dumps(review.detected_issues, ensure_ascii=False),
                review.verified_specs,
                review.images_hash,
                review.reviewer,
                reviewed_at,
            ),
        )
        self._conn.commit()

    def get_vision_review(
        self, profile_id: str, source: str, listing_id: str
    ) -> VisionReview | None:
        """Retrieve a cached VisionReview for a listing, if any."""
        row = self._conn.execute(
            """
            SELECT * FROM vision_reviews
            WHERE profile_id = ? AND source = ? AND listing_id = ?
            """,
            (profile_id, source, listing_id),
        ).fetchone()
        if row is None:
            return None
        return VisionReview(
            profile_id=row["profile_id"],
            source=row["source"],
            listing_id=row["listing_id"],
            condition_grade=VisionGrade(row["condition_grade"]),
            reject=bool(row["reject"]),
            reject_reason=row["reject_reason"],
            summary=row["summary"],
            detected_issues=json.loads(row["detected_issues_json"]),
            verified_specs=row["verified_specs"],
            images_hash=row["images_hash"],
            reviewer=row["reviewer"],
            reviewed_at=row["reviewed_at"],
        )

    def get_rejected_by_vision(self, profile_id: str) -> list[tuple[Listing, VisionReview]]:
        """Return listings that were rejected during visual photo inspection."""
        rows = self._conn.execute(
            """
            SELECT
                l.*,
                v.condition_grade AS v_grade,
                v.reject AS v_reject,
                v.reject_reason AS v_reject_reason,
                v.summary AS v_summary,
                v.detected_issues_json AS v_issues_json,
                v.verified_specs AS v_verified_specs,
                v.images_hash AS v_images_hash,
                v.reviewer AS v_reviewer,
                v.reviewed_at AS v_reviewed_at
            FROM listings l
            JOIN vision_reviews v
                ON l.profile_id = v.profile_id
               AND l.source = v.source
               AND l.id = v.listing_id
            WHERE l.profile_id = ? AND v.reject = 1
            ORDER BY v.reviewed_at DESC
            """,
            (profile_id,),
        ).fetchall()

        pairs: list[tuple[Listing, VisionReview]] = []
        for row in rows:
            listing = self._row_to_listing(row)
            review = VisionReview(
                profile_id=row["profile_id"],
                source=row["source"],
                listing_id=row["id"],
                condition_grade=VisionGrade(row["v_grade"]),
                reject=bool(row["v_reject"]),
                reject_reason=row["v_reject_reason"],
                summary=row["v_summary"],
                detected_issues=json.loads(row["v_issues_json"]),
                verified_specs=row["v_verified_specs"],
                images_hash=row["v_images_hash"],
                reviewer=row["v_reviewer"],
                reviewed_at=row["v_reviewed_at"],
            )
            pairs.append((listing, review))
        return pairs

    def get_price_drops(self, profile_id: str) -> list[Listing]:
        """Return accepted listings whose current price is lower than their previous price."""
        rows = self._conn.execute(
            """
            SELECT l.*
            FROM listings l
            JOIN analysis_results a
                ON l.profile_id = a.profile_id
               AND l.source = a.source
               AND l.id = a.listing_id
            WHERE l.profile_id = ?
              AND a.rejected = 0
              AND l.previous_price IS NOT NULL
              AND l.price IS NOT NULL
              AND l.price < l.previous_price
            ORDER BY (l.previous_price - l.price) DESC
            """,
            (profile_id,),
        ).fetchall()
        return [self._row_to_listing(r) for r in rows]

    def stats(self, profile_id: str) -> dict[str, dict[str, int]]:
        """Return total, accepted, rejected, and visually reviewed counts per source."""
        rows = self._conn.execute(
            """
            SELECT
                l.source AS source,
                COUNT(*) AS total,
                SUM(CASE WHEN a.rejected = 0 THEN 1 ELSE 0 END) AS accepted,
                SUM(CASE WHEN a.rejected = 1 THEN 1 ELSE 0 END) AS rejected,
                SUM(CASE WHEN v.listing_id IS NOT NULL THEN 1 ELSE 0 END) AS reviewed
            FROM listings l
            LEFT JOIN analysis_results a
                ON l.profile_id = a.profile_id
               AND l.source = a.source
               AND l.id = a.listing_id
            LEFT JOIN vision_reviews v
                ON l.profile_id = v.profile_id
               AND l.source = v.source
               AND l.id = v.listing_id
            WHERE l.profile_id = ?
            GROUP BY l.source
            """,
            (profile_id,),
        ).fetchall()
        return {
            row["source"]: {
                "total": int(row["total"] or 0),
                "accepted": int(row["accepted"] or 0),
                "rejected": int(row["rejected"] or 0),
                "reviewed": int(row["reviewed"] or 0),
            }
            for row in rows
        }
