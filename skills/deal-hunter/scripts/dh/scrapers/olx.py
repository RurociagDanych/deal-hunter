"""Generic OLX.pl scraper using embedded prerendered state across any category."""

from __future__ import annotations

import json
import re
from urllib.parse import quote

from bs4 import BeautifulSoup

from dh.models import Listing, ScrapeOutcome, SearchProfile
from dh.scrapers.base import BaseScraper, is_antibot_response, parse_price

PRERENDERED_STATE_RE = re.compile(r'window\.__PRERENDERED_STATE__\s*=\s*"(.*?)";')


def slugify_olx_query(query: str) -> str:
    """Convert a search query into OLX's hyphenated URL query slug."""
    cleaned = re.sub(r"[^a-zA-Z0-9ąćęłńóśźżĄĆĘŁŃÓŚŹŻ.\s-]", " ", query).strip()
    return quote(re.sub(r"\s+", "-", cleaned.lower()))


def extract_olx_ads(html: str) -> list[dict]:
    """Extract embedded ad dictionaries from OLX's prerendered state payload."""
    match = PRERENDERED_STATE_RE.search(html)
    if not match:
        return []
    raw_json_str = json.loads('"' + match.group(1) + '"')
    state = json.loads(raw_json_str)
    ads = state.get("listing", {}).get("listing", {}).get("ads", [])
    return ads if isinstance(ads, list) else []


def parse_olx_ad(ad: dict, profile: SearchProfile) -> Listing | None:
    """Normalize a single OLX ad dictionary into a Listing."""
    ad_id = str(ad.get("id", "")).strip()
    title = str(ad.get("title", "")).strip()
    url = str(ad.get("url", "")).strip()
    if not ad_id or not title or not url:
        return None

    price_info = ad.get("price") or {}
    regular = price_info.get("regularPrice") or {}
    price_val = regular.get("value")
    if isinstance(price_val, (int, float)):
        price: float | None = float(price_val)
    else:
        price = parse_price(price_info.get("displayValue"))
    currency = str(regular.get("currencyCode") or profile.currency or "PLN").upper()

    loc = ad.get("location") or {}
    location = str(loc.get("pathName") or loc.get("cityName") or "").strip()

    raw_desc = str(ad.get("description") or "")
    description = (
        BeautifulSoup(raw_desc, "lxml").get_text("\n", strip=True) if "<" in raw_desc else raw_desc
    )

    photos = ad.get("photos") or []
    images = [p for p in photos if isinstance(p, str)]

    raw_params: dict[str, str] = {}
    for param in ad.get("params") or []:
        if isinstance(param, dict):
            name = str(param.get("name") or param.get("key") or "").strip()
            val = str(param.get("normalizedValue") or param.get("value") or "").strip()
            if name and val:
                raw_params[name] = val

    return Listing(
        source="olx",
        id=ad_id,
        profile_id=profile.profile_id,
        title=title,
        price=price,
        currency=currency,
        location=location,
        url=url,
        description=description,
        images=images[:10],
        is_business=bool(ad.get("isBusiness")) if ad.get("isBusiness") is not None else None,
        condition=str(ad.get("itemCondition") or "") or None,
        raw_params=raw_params,
        details_fetched=bool(description),
    )


def build_olx_search_url(query: str, category_path: str | None = None, page: int = 1) -> str:
    """Build an OLX.pl search URL for either all categories or an optional category path."""
    slug = slugify_olx_query(query)
    prefix = category_path.strip("/") if category_path else "oferty"
    url = f"https://www.olx.pl/{prefix}/q-{slug}/"
    if page > 1:
        url += f"?page={page}"
    return url


class OlxScraper(BaseScraper):
    """Scraper for OLX.pl listings across all categories or a profile-specified category."""

    source_name = "olx"

    def __init__(self, max_pages_per_query: int = 2, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self.max_pages_per_query = max_pages_per_query

    def scrape(self, profile: SearchProfile) -> ScrapeOutcome:
        """Fetch OLX.pl listings matching profile queries."""
        outcome = ScrapeOutcome(source=self.source_name)
        seen_ids: set[str] = set()

        with self._client() as client:
            for query in profile.queries:
                outcome.queries_run += 1
                for page in range(1, self.max_pages_per_query + 1):
                    url = build_olx_search_url(query, profile.olx_category_path, page)
                    self._sleep_polite()
                    try:
                        resp = client.get(url)
                    except Exception as exc:
                        outcome.error = f"OLX request failed for '{query}': {exc}"
                        break

                    if is_antibot_response(resp.status_code, resp.text):
                        outcome.blocked = True
                        outcome.error = f"OLX anti-bot response (HTTP {resp.status_code})"
                        return outcome
                    if resp.status_code != 200:
                        break

                    ads = extract_olx_ads(resp.text)
                    if not ads:
                        break

                    new_on_page = 0
                    for ad in ads:
                        listing = parse_olx_ad(ad, profile)
                        if listing is None or listing.id in seen_ids:
                            continue
                        seen_ids.add(listing.id)
                        outcome.listings.append(listing)
                        new_on_page += 1

                    if len(ads) < 35 or new_on_page == 0:
                        break

        return outcome
