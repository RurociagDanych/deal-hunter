"""Markdown deal report generator supporting English and Polish output."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from dh.models import SearchProfile
from dh.storage import Storage

LABELS: dict[str, dict[str, str]] = {
    "en": {
        "title": "Deal Report",
        "generated": "Generated",
        "budget": "Budget",
        "queries": "Queries",
        "summary_heading": "Pipeline Summary",
        "source": "Source",
        "total": "Total",
        "accepted": "Accepted",
        "rejected": "Rejected",
        "reviewed": "Photo-verified",
        "drops_heading": "Price Drops",
        "top_heading": "Top Deals",
        "rank": "Rank",
        "score": "Score",
        "price": "Price",
        "grade": "Photo Grade",
        "location": "Location",
        "offer": "Listing",
        "unverified": "Not inspected",
        "traps_heading": "Visually Rejected Traps",
        "questions_heading": "Questions to Ask Sellers",
        "no_deals": "No accepted listings match the current profile yet.",
        "visual_review": "Visual inspection",
        "verified_specs": "Verified from photos",
        "issues": "Detected issues",
        "positives": "Strengths",
        "warnings": "Open checks",
        "link": "Open listing",
    },
    "pl": {
        "title": "Raport okazji",
        "generated": "Wygenerowano",
        "budget": "Budżet",
        "queries": "Zapytania",
        "summary_heading": "Podsumowanie skanu",
        "source": "Źródło",
        "total": "Wszystkie",
        "accepted": "Zaakceptowane",
        "rejected": "Odrzucone",
        "reviewed": "Sprawdzone ze zdjęć",
        "drops_heading": "Spadki cen",
        "top_heading": "Najlepsze oferty",
        "rank": "Poz.",
        "score": "Wynik",
        "price": "Cena",
        "grade": "Ocena zdjęć",
        "location": "Lokalizacja",
        "offer": "Ogłoszenie",
        "unverified": "Nieocenione",
        "traps_heading": "Pułapki odrzucone po zdjęciach",
        "questions_heading": "Pytania do sprzedawców",
        "no_deals": "Brak zaakceptowanych ofert dla aktualnego profilu.",
        "visual_review": "Ocena zdjęć",
        "verified_specs": "Potwierdzone na zdjęciach",
        "issues": "Wykryte wady",
        "positives": "Atuty",
        "warnings": "Do doprecyzowania",
        "link": "Otwórz ogłoszenie",
    },
}


def _labels_for(language: str) -> dict[str, str]:
    key = "pl" if language.strip().lower().startswith("pl") else "en"
    return LABELS[key]


def _format_price(price: float | None, currency: str) -> str:
    if price is None:
        return "N/A"
    return f"{price:,.0f} {currency}".replace(",", " ")


def render_report(storage: Storage, profile: SearchProfile, top_n: int = 10) -> str:
    """Render a complete Markdown report for a SearchProfile."""
    lbl = _labels_for(profile.language)
    now = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    stats = storage.stats(profile.profile_id)
    ranked = storage.get_ranked_results(profile.profile_id, limit=top_n)
    drops = storage.get_price_drops(profile.profile_id)
    vision_traps = storage.get_rejected_by_vision(profile.profile_id)

    budget_parts: list[str] = []
    if profile.min_price is not None:
        budget_parts.append(f"min {_format_price(profile.min_price, profile.currency)}")
    if profile.target_price is not None:
        budget_parts.append(f"target {_format_price(profile.target_price, profile.currency)}")
    if profile.max_price is not None:
        budget_parts.append(f"max {_format_price(profile.max_price, profile.currency)}")
    budget_str = ", ".join(budget_parts) if budget_parts else "open"

    lines: list[str] = [
        f"# {lbl['title']}: {profile.product_name}",
        "",
        f"- **Profile ID:** `{profile.profile_id}`",
        f"- **{lbl['generated']}:** {now}",
        f"- **{lbl['budget']}:** {budget_str}",
        f"- **{lbl['queries']}:** {', '.join(f'`{q}`' for q in profile.queries)}",
        "",
        f"## {lbl['summary_heading']}",
        "",
        f"| {lbl['source']} | {lbl['total']} | {lbl['accepted']} | {lbl['rejected']} | {lbl['reviewed']} |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]

    for source, counts in sorted(stats.items()):
        lines.append(
            f"| `{source}` | {counts['total']} | {counts['accepted']} | "
            f"{counts['rejected']} | {counts['reviewed']} |"
        )
    if not stats:
        lines.append("| (none) | 0 | 0 | 0 | 0 |")

    if drops:
        lines.extend(["", f"## {lbl['drops_heading']}", ""])
        for listing in drops[:10]:
            prev = _format_price(listing.previous_price, listing.currency)
            curr = _format_price(listing.price, listing.currency)
            lines.append(
                f"- **[{listing.title}]({listing.url})** — {prev} -> **{curr}** (`{listing.source}`)"
            )

    lines.extend(["", f"## {lbl['top_heading']}", ""])
    if not ranked:
        lines.append(lbl["no_deals"])
    else:
        lines.extend(
            [
                f"| {lbl['rank']} | {lbl['score']} | {lbl['price']} | {lbl['grade']} | {lbl['location']} | {lbl['offer']} |",
                "| ---: | ---: | ---: | --- | --- | --- |",
            ]
        )
        reviews_map = {}
        for idx, (listing, analysis) in enumerate(ranked, start=1):
            review = storage.get_vision_review(profile.profile_id, listing.source, listing.id)
            reviews_map[(listing.source, listing.id)] = review
            grade = review.condition_grade.value if review else lbl["unverified"]
            safe_title = listing.title.replace("|", "/")
            lines.append(
                f"| {idx} | **{analysis.score}/100** | {_format_price(listing.price, listing.currency)} | "
                f"`{grade}` | {listing.location or '-'} | [{safe_title}]({listing.url}) (`{listing.source}`) |"
            )

        lines.append("")
        for idx, (listing, analysis) in enumerate(ranked, start=1):
            review = reviews_map[(listing.source, listing.id)]
            price_text = _format_price(listing.price, listing.currency)
            if (
                listing.previous_price is not None
                and listing.price is not None
                and listing.price < listing.previous_price
            ):
                price_text += f" (was {_format_price(listing.previous_price, listing.currency)})"
            lines.extend(
                [
                    f"### #{idx} — {listing.title}",
                    "",
                    f"- **{lbl['price']}:** {price_text} | **{lbl['score']}:** {analysis.score}/100 | "
                    f"**{lbl['location']}:** {listing.location or '-'} | **[{lbl['link']}]({listing.url})**",
                ]
            )
            if analysis.matched_positives:
                lines.append(f"- **{lbl['positives']}:** {', '.join(analysis.matched_positives)}")
            if review:
                lines.append(
                    f"- **{lbl['visual_review']} (`{review.condition_grade.value}`):** {review.summary}"
                )
                if review.verified_specs:
                    lines.append(f"- **{lbl['verified_specs']}:** {review.verified_specs}")
                if review.detected_issues:
                    lines.append(f"- **{lbl['issues']}:** {', '.join(review.detected_issues)}")
            if analysis.warnings:
                lines.append(f"- **{lbl['warnings']}:** {', '.join(analysis.warnings)}")
            lines.append("")

    if vision_traps:
        lines.extend([f"## {lbl['traps_heading']}", ""])
        for listing, review in vision_traps[:15]:
            reason = review.reject_reason or review.summary
            lines.append(
                f"- **[{listing.title}]({listing.url})** ({_format_price(listing.price, listing.currency)}, "
                f"`{review.condition_grade.value}`): {reason}"
            )
        lines.append("")

    if profile.seller_questions:
        lines.extend([f"## {lbl['questions_heading']}", ""])
        for question in profile.seller_questions:
            lines.append(f"- {question}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def write_report(
    storage: Storage,
    profile: SearchProfile,
    output_path: Path,
    top_n: int = 10,
) -> Path:
    """Render and write a Markdown report to output_path."""
    content = render_report(storage, profile, top_n=top_n)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(content, encoding="utf-8")
    return output_path
