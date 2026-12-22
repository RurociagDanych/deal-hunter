#!/usr/bin/env python3
# /// script
# requires-python = ">=3.12"
# dependencies = [
#   "beautifulsoup4>=4.13.0",
#   "httpx>=0.28.0",
#   "lxml>=5.3.0",
#   "pydantic>=2.10.0",
#   "rich>=13.9.0",
#   "typer>=0.15.0",
# ]
# ///
"""Self-contained CLI for the deal-hunter agent skill."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

# Ensure the sibling `dh` package resolves even when invoked from another CWD.
SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from dh.analyzer import (  # noqa: E402
    analyze_listing,
    apply_vision_review,
    export_vision_inbox,
    import_vision_reviews,
)
from dh.models import ScrapeOutcome, SearchProfile  # noqa: E402
from dh.profile import load_profile, save_profile  # noqa: E402
from dh.report import write_report  # noqa: E402
from dh.scrapers import (  # noqa: E402
    AllegroLokalnieScraper,
    OlxScraper,
    VintedScraper,
    import_external_listings,
)
from dh.storage import Storage  # noqa: E402

app = typer.Typer(
    name="deal-hunter",
    help="Generic marketplace deal finder with SQLite price tracking and native vision review.",
    no_args_is_help=True,
)
console = Console()


def _default_data_dir() -> Path:
    return Path(os.environ.get("DEAL_HUNTER_DATA_DIR", "data"))


def _resolve_workspace(
    profile_path: Path, db_path: Path | None
) -> tuple[SearchProfile, Path, Path]:
    profile = load_profile(profile_path)
    profile_dir = profile_path.parent
    resolved_db = db_path or (profile_dir / "deals.db")
    return profile, profile_dir, resolved_db


def _build_scraper(
    source: str,
    storage: Storage,
    olx_pages: int,
    max_detail_fetches: int,
    min_delay: float,
    max_delay: float,
) -> OlxScraper | AllegroLokalnieScraper | VintedScraper:
    common = {
        "min_delay_sec": min_delay,
        "max_delay_sec": max_delay,
        "has_detail_fn": storage.has_detailed_listing,
    }
    if source == "olx":
        return OlxScraper(max_pages_per_query=olx_pages, **common)
    if source == "allegro_lokalnie":
        return AllegroLokalnieScraper(max_detail_fetches=max_detail_fetches, **common)
    if source == "vinted":
        return VintedScraper(**common)
    raise typer.BadParameter(f"Unknown scraper source: {source}")


@app.command()
def doctor() -> None:
    """Verify Python runtime and required dependencies."""
    console.print(
        f"[green]OK[/green] Python {sys.version.split()[0]} | script={Path(__file__).resolve()}"
    )


@app.command("init-profile")
def init_profile(
    source_json: Annotated[Path, typer.Argument(help="Path to draft profile JSON file.")],
    data_dir: Annotated[
        Path | None, typer.Option(help="Base directory for saved search profiles.")
    ] = None,
) -> None:
    """Validate a SearchProfile JSON and save it into its dedicated profile directory."""
    profile = load_profile(source_json)
    base_dir = data_dir or _default_data_dir()
    dest = base_dir / profile.profile_id / "profile.json"
    saved = save_profile(profile, dest)
    console.print(f"[green]Saved validated profile[/green] `{profile.profile_id}` to {saved}")


@app.command()
def scrape(
    profile_path: Annotated[Path, typer.Argument(help="Path to profile.json.")],
    db_path: Annotated[Path | None, typer.Option(help="Override SQLite DB path.")] = None,
    olx_pages: Annotated[int, typer.Option(min=1, max=5, help="Max OLX pages per query.")] = 2,
    max_detail_fetches: Annotated[
        int, typer.Option(min=1, max=100, help="Max detail pages fetched on Allegro Lokalnie.")
    ] = 40,
    include_vinted: Annotated[
        bool, typer.Option(help="Include Vinted.pl even if omitted from profile.sources.")
    ] = False,
) -> None:
    """Scrape configured marketplaces into SQLite with price-history tracking."""
    profile, _, resolved_db = _resolve_workspace(profile_path, db_path)
    min_delay = float(os.environ.get("DEAL_HUNTER_MIN_DELAY_SEC", "0.8"))
    max_delay = float(os.environ.get("DEAL_HUNTER_MAX_DELAY_SEC", "2.0"))

    sources = list(profile.sources)
    if include_vinted and "vinted" not in sources:
        sources.append("vinted")

    outcomes: list[ScrapeOutcome] = []
    with Storage(resolved_db) as storage:
        for source in sources:
            console.print(f"[cyan]Scraping {source} for '{profile.profile_id}'...[/cyan]")
            scraper = _build_scraper(
                source, storage, olx_pages, max_detail_fetches, min_delay, max_delay
            )
            outcome = scraper.scrape(profile)
            inserted = 0
            for listing in outcome.listings:
                if storage.upsert_listing(listing):
                    inserted += 1
            status = "[yellow]BLOCKED[/yellow]" if outcome.blocked else "[green]OK[/green]"
            console.print(
                f"  {status} {source}: fetched={len(outcome.listings)}, new={inserted}"
                + (f" ({outcome.error})" if outcome.error else "")
            )
            outcomes.append(outcome)


@app.command("import-listings")
def import_listings(
    profile_path: Annotated[Path, typer.Argument(help="Path to profile.json.")],
    input_json: Annotated[Path, typer.Argument(help="JSON array of listings or URLs.")],
    db_path: Annotated[Path | None, typer.Option(help="Override SQLite DB path.")] = None,
    fetch_metadata: Annotated[
        bool, typer.Option(help="Fetch OpenGraph metadata for entries missing title or photos.")
    ] = False,
) -> None:
    """Import external listings or URLs from web search or other marketplaces into SQLite."""
    profile, _, resolved_db = _resolve_workspace(profile_path, db_path)
    outcome = import_external_listings(input_json, profile, fetch_missing_metadata=fetch_metadata)
    with Storage(resolved_db) as storage:
        inserted = 0
        for listing in outcome.listings:
            if storage.upsert_listing(listing):
                inserted += 1
    console.print(
        f"[green]Imported[/green] {len(outcome.listings)} external listings "
        f"(new={inserted}) into {resolved_db}"
    )
    if outcome.error:
        console.print(f"[yellow]Notice:[/yellow] {outcome.error}")


@app.command()
def analyze(
    profile_path: Annotated[Path, typer.Argument(help="Path to profile.json.")],
    db_path: Annotated[Path | None, typer.Option(help="Override SQLite DB path.")] = None,
    force: Annotated[
        bool, typer.Option(help="Re-run deterministic analysis on all stored listings.")
    ] = False,
) -> None:
    """Run profile-driven hard filters and 0-100 scoring, preserving cached visual reviews."""
    profile, _, resolved_db = _resolve_workspace(profile_path, db_path)
    with Storage(resolved_db) as storage:
        total = storage.count_listings(profile.profile_id)
        listings = (
            storage.get_listings(profile.profile_id)
            if force
            else storage.get_unanalyzed_listings(profile.profile_id)
        )
        skipped = max(0, total - len(listings))
        accepted = 0
        rejected = 0
        for listing in listings:
            result = analyze_listing(listing, profile)
            storage.save_analysis(result)
            cached_review = storage.get_vision_review(
                profile.profile_id, listing.source, listing.id
            )
            if cached_review is not None:
                apply_vision_review(storage, cached_review, analysis=result)
            if result.rejected:
                rejected += 1
            else:
                accepted += 1

        table = Table(title=f"Analysis Summary ({profile.profile_id})")
        table.add_column("Source")
        table.add_column("Total", justify="right")
        table.add_column("Accepted", justify="right", style="green")
        table.add_column("Rejected", justify="right", style="red")
        table.add_column("Photo-verified", justify="right", style="cyan")
        for source, counts in sorted(storage.stats(profile.profile_id).items()):
            table.add_row(
                source,
                str(counts["total"]),
                str(counts["accepted"]),
                str(counts["rejected"]),
                str(counts["reviewed"]),
            )
        console.print(table)
        console.print(
            f"Analyzed {len(listings)} listings ({skipped} unchanged skipped): "
            f"{accepted} accepted, {rejected} rejected."
        )


@app.command("vision-export")
def vision_export(
    profile_path: Annotated[Path, typer.Argument(help="Path to profile.json.")],
    db_path: Annotated[Path | None, typer.Option(help="Override SQLite DB path.")] = None,
    out_dir: Annotated[
        Path | None, typer.Option(help="Directory to write downloaded photos and manifest.json.")
    ] = None,
    top: Annotated[int, typer.Option(min=1, max=20, help="Target verified TOP N listings.")] = 5,
    buffer: Annotated[int, typer.Option(min=0, max=10, help="Extra backup candidates.")] = 3,
    max_images: Annotated[
        int, typer.Option(min=1, max=8, help="Maximum photos downloaded per listing.")
    ] = 4,
    force: Annotated[
        bool, typer.Option(help="Re-export candidates even if already visually reviewed.")
    ] = False,
) -> None:
    """Download photos of unreviewed TOP candidates for native multimodal agent inspection."""
    profile, profile_dir, resolved_db = _resolve_workspace(profile_path, db_path)
    inbox_dir = out_dir or (profile_dir / "vision_inbox")
    with Storage(resolved_db) as storage:
        manifest_path, items = export_vision_inbox(
            storage,
            profile,
            out_dir=inbox_dir,
            top_n=top,
            buffer=buffer,
            max_images=max_images,
            force=force,
        )
    console.print(f"[green]Exported {len(items)} unreviewed candidates[/green] to {manifest_path}")


@app.command("vision-import")
def vision_import(
    profile_path: Annotated[Path, typer.Argument(help="Path to profile.json.")],
    reviews_json: Annotated[Path, typer.Argument(help="Path to reviews.json.")],
    db_path: Annotated[Path | None, typer.Option(help="Override SQLite DB path.")] = None,
    output: Annotated[Path | None, typer.Option(help="Output Markdown report path.")] = None,
    top_n: Annotated[int, typer.Option(min=1, max=50, help="Top listings in report.")] = 10,
    regenerate_report: Annotated[
        bool, typer.Option(help="Regenerate report.md immediately after import.")
    ] = True,
) -> None:
    """Import native vision reviews into SQLite and optionally regenerate report.md."""
    profile, profile_dir, resolved_db = _resolve_workspace(profile_path, db_path)
    report_path = output or (profile_dir / "report.md")
    with Storage(resolved_db) as storage:
        stats = import_vision_reviews(storage, profile.profile_id, reviews_json)
        console.print(
            f"[green]Imported {stats['imported']} vision reviews[/green] "
            f"(rejected={stats['rejected']})"
        )
        if regenerate_report:
            written = write_report(storage, profile, report_path, top_n=top_n)
            console.print(f"[green]Report updated:[/green] {written}")


@app.command()
def report(
    profile_path: Annotated[Path, typer.Argument(help="Path to profile.json.")],
    db_path: Annotated[Path | None, typer.Option(help="Override SQLite DB path.")] = None,
    output: Annotated[Path | None, typer.Option(help="Output Markdown report path.")] = None,
    top_n: Annotated[int, typer.Option(min=1, max=50, help="Top listings in report.")] = 10,
) -> None:
    """Generate Markdown report with top deals, price drops, traps, and seller questions."""
    profile, profile_dir, resolved_db = _resolve_workspace(profile_path, db_path)
    report_path = output or (profile_dir / "report.md")
    with Storage(resolved_db) as storage:
        written = write_report(storage, profile, report_path, top_n=top_n)
    console.print(f"[green]Report written to[/green] {written}")


@app.command()
def status(
    data_dir: Annotated[
        Path | None, typer.Option(help="Base directory containing saved profiles.")
    ] = None,
) -> None:
    """List saved search profiles and their listing counts."""
    base_dir = data_dir or _default_data_dir()
    if not base_dir.is_dir():
        console.print(f"No saved profiles found in {base_dir}")
        return

    table = Table(title="Saved Search Profiles")
    table.add_column("Profile ID")
    table.add_column("Product")
    table.add_column("Listings", justify="right")
    table.add_column("Profile Path")

    found = 0
    for profile_file in sorted(base_dir.glob("*/profile.json")):
        try:
            profile = load_profile(profile_file)
        except Exception:
            continue
        found += 1
        db_file = profile_file.parent / "deals.db"
        count = 0
        if db_file.is_file():
            with Storage(db_file) as storage:
                count = storage.count_listings(profile.profile_id)
        table.add_row(profile.profile_id, profile.product_name, str(count), str(profile_file))

    if found == 0:
        console.print(f"No saved profiles found in {base_dir}")
    else:
        console.print(table)


if __name__ == "__main__":
    app()
