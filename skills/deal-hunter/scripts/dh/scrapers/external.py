"""Universal importer for listings gathered from external sites, web search, or URLs."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from urllib.parse import urlparse

import httpx
from bs4 import BeautifulSoup

from dh.models import Listing, ScrapeOutcome, SearchProfile
from dh.scrapers.base import DEFAULT_HEADERS, is_antibot_response, parse_price


def _stable_id_from_url(url: str) -> str:
    return hashlib.sha1(url.strip().encode("utf-8")).hexdigest()[:16]


def _source_from_url(url: str) -> str:
    host = urlparse(url).netloc.lower().removeprefix("www.")
    return host.split(":")[0] or "external"


def parse_opengraph_html(url: str, html: str, profile: SearchProfile) -> Listing | None:
    """Extract a best-effort Listing from public OpenGraph and HTML metadata."""
    soup = BeautifulSoup(html, "lxml")

    def _meta(prop: str) -> str:
        tag = soup.find("meta", attrs={"property": prop}) or soup.find("meta", attrs={"name": prop})
        return str(tag.get("content") or "").strip() if tag else ""

    title = _meta("og:title") or (soup.title.get_text(" ", strip=True) if soup.title else "")
    if not title:
        return None
    description = _meta("og:description") or _meta("description")
    price_raw = _meta("product:price:amount") or _meta("og:price:amount")
    price = parse_price(price_raw) if price_raw else parse_price(title + " " + description)
    currency = (_meta("product:price:currency") or profile.currency or "PLN").upper()

    images: list[str] = []
    for tag in soup.find_all("meta", attrs={"property": "og:image"}):
        src = str(tag.get("content") or "").strip()
        if src.startswith("http") and src not in images:
            images.append(src)

    return Listing(
        source=_source_from_url(url),
        id=_stable_id_from_url(url),
        profile_id=profile.profile_id,
        title=title,
        price=price,
        currency=currency,
        location="",
        url=url,
        description=description,
        images=images[:10],
        details_fetched=bool(description),
    )


def import_external_listings(
    input_path: Path,
    profile: SearchProfile,
    fetch_missing_metadata: bool = False,
    timeout_sec: float = 15.0,
) -> ScrapeOutcome:
    """Load external listings from a JSON array of listing objects or URL strings."""
    raw = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("External listings input JSON must be a list")

    outcome = ScrapeOutcome(source="external")
    with httpx.Client(
        headers=DEFAULT_HEADERS, follow_redirects=True, timeout=timeout_sec
    ) as client:
        for entry in raw:
            if isinstance(entry, str):
                url = entry.strip()
                if not url.startswith("http"):
                    continue
                outcome.queries_run += 1
                try:
                    resp = client.get(url)
                except Exception as exc:
                    outcome.error = f"Fetch failed for {url}: {exc}"
                    continue
                if is_antibot_response(resp.status_code, resp.text):
                    outcome.blocked = True
                    outcome.error = f"Blocked by anti-bot at {url} (HTTP {resp.status_code})"
                    continue
                if resp.status_code == 200:
                    parsed = parse_opengraph_html(url, resp.text, profile)
                    if parsed is not None:
                        outcome.listings.append(parsed)
                continue

            if not isinstance(entry, dict):
                continue
            url = str(entry.get("url") or "").strip()
            title = str(entry.get("title") or "").strip()
            if not url:
                continue

            price_val = entry.get("price")
            price = (
                float(price_val)
                if isinstance(price_val, (int, float))
                else parse_price(str(price_val or ""))
            )
            images_raw = entry.get("images") or []
            images = [str(u).strip() for u in images_raw if str(u).strip().startswith("http")]

            listing = Listing(
                source=str(entry.get("source") or _source_from_url(url)).strip().lower(),
                id=str(entry.get("id") or _stable_id_from_url(url)).strip(),
                profile_id=profile.profile_id,
                title=title or url,
                price=price,
                currency=str(entry.get("currency") or profile.currency or "PLN").upper(),
                location=str(entry.get("location") or "").strip(),
                url=url,
                description=str(entry.get("description") or "").strip(),
                images=images[:10],
                is_business=entry.get("is_business"),
                condition=entry.get("condition"),
                raw_params={str(k): str(v) for k, v in (entry.get("raw_params") or {}).items()},
                details_fetched=bool(entry.get("description")),
            )

            if fetch_missing_metadata and (not title or not listing.images):
                try:
                    resp = client.get(url)
                    if (
                        not is_antibot_response(resp.status_code, resp.text)
                        and resp.status_code == 200
                    ):
                        fetched = parse_opengraph_html(url, resp.text, profile)
                        if fetched is not None:
                            if not title:
                                listing.title = fetched.title
                            if not listing.description:
                                listing.description = fetched.description
                            if not listing.images:
                                listing.images = fetched.images
                            if listing.price is None:
                                listing.price = fetched.price
                except Exception:
                    pass

            outcome.listings.append(listing)

    return outcome
