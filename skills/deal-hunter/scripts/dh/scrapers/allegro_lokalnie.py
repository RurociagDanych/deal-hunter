"""Generic Allegro Lokalnie scraper with cached detail-page enrichment."""

from __future__ import annotations

import re
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup, Tag

from dh.models import Listing, ScrapeOutcome, SearchProfile
from dh.scrapers.base import BaseScraper, is_antibot_response, parse_price

BASE_URL = "https://allegrolokalnie.pl"
OFFER_SLUG_RE = re.compile(r"/oferta/([^/?#]+)")
ALLEGRO_GALLERY_RE = re.compile(r'https://a\.allegroimg\.com/(?:s1024|original|s1440)/[^\s"\'<>]+')


def extract_offer_id(href: str) -> str | None:
    """Extract the unique offer slug from an Allegro Lokalnie offer URL."""
    match = OFFER_SLUG_RE.search(href)
    return match.group(1) if match else None


def parse_card(card: Tag, profile: SearchProfile) -> Listing | None:
    """Parse an Allegro Lokalnie search result card into a Listing."""
    link = card if card.name == "a" else card.select_one('a[href*="/oferta/"]')
    if link is None:
        return None
    href = str(link.get("href") or "")
    if not href or "allegrolokalnie.pl" not in urljoin(BASE_URL, href):
        return None
    offer_id = extract_offer_id(href)
    if not offer_id:
        return None

    full_url = urljoin(BASE_URL, href.split("?")[0])
    heading = card.select_one("h2, h3, [class*='title']")
    title = heading.get_text(" ", strip=True) if heading else ""
    full_text = " ".join(card.get_text(" ", strip=True).split())
    if not title:
        title = full_text[:120]
    if len(title) < 4:
        return None

    price_el = card.select_one("[class*='price']")
    price = parse_price(price_el.get_text(" ", strip=True) if price_el else full_text)

    loc_el = card.select_one("[class*='location']")
    location = loc_el.get_text(" ", strip=True) if loc_el else ""

    is_business: bool | None = None
    lower_text = full_text.lower()
    if "osoba prywatna" in lower_text:
        is_business = False
    elif "firma" in lower_text:
        is_business = True

    img_el = card.select_one("img[src], img[data-src]")
    images: list[str] = []
    if img_el:
        src = str(img_el.get("src") or img_el.get("data-src") or "")
        if src.startswith("http"):
            images.append(src)

    return Listing(
        source="allegro_lokalnie",
        id=offer_id,
        profile_id=profile.profile_id,
        title=title,
        price=price,
        currency=profile.currency or "PLN",
        location=location,
        url=full_url,
        description="",
        images=images,
        is_business=is_business,
        details_fetched=False,
    )


def enrich_from_detail_html(listing: Listing, html: str) -> Listing:
    """Populate description, parameters, seller type, and gallery images from a detail page."""
    soup = BeautifulSoup(html, "lxml")

    desc_el = soup.select_one(
        '[data-testid="description"], .ml-offer-description, '
        '[class*="offer-description"], [class*="description"]'
    )
    description = desc_el.get_text("\n", strip=True) if desc_el else ""

    page_text = " ".join(soup.get_text(" ", strip=True).split())
    if not listing.location:
        loc_match = re.search(
            r"Lokalizacja[:\s]+([A-ZĄĆĘŁŃÓŚŹŻa-ząćęłńóśźż\s,-]{2,50})",
            page_text,
        )
        if loc_match:
            listing.location = loc_match.group(1).strip(" ,")

    lower_page = page_text.lower()
    if listing.is_business is None:
        if "osoba prywatna" in lower_page:
            listing.is_business = False
        elif "konto firmowe" in lower_page or "sprzedający: firma" in lower_page:
            listing.is_business = True

    raw_params: dict[str, str] = {}
    for row in soup.select("tr, dl > div, [class*='parameter']"):
        parts = [p.strip() for p in row.get_text("|", strip=True).split("|") if p.strip()]
        if len(parts) == 2 and len(parts[0]) < 40 and len(parts[1]) < 80:
            raw_params[parts[0]] = parts[1]

    if not description and raw_params:
        description = "; ".join(f"{k}: {v}" for k, v in raw_params.items())

    found_gallery = ALLEGRO_GALLERY_RE.findall(html)
    if found_gallery:
        seen_urls: set[str] = set()
        gallery = [u for u in found_gallery if not (u in seen_urls or seen_urls.add(u))]
        listing.images = gallery[:10]

    listing.description = description
    listing.raw_params = raw_params
    listing.details_fetched = True
    return listing


class AllegroLokalnieScraper(BaseScraper):
    """Scraper for Allegro Lokalnie search results with cached detail-page enrichment."""

    source_name = "allegro_lokalnie"

    def __init__(self, max_detail_fetches: int = 40, **kwargs: object) -> None:
        super().__init__(**kwargs)
        self.max_detail_fetches = max_detail_fetches

    def scrape(self, profile: SearchProfile) -> ScrapeOutcome:
        """Fetch Allegro Lokalnie listings matching profile queries."""
        outcome = ScrapeOutcome(source=self.source_name)
        by_id: dict[str, Listing] = {}

        with self._client() as client:
            for query in profile.queries:
                outcome.queries_run += 1
                url = f"{BASE_URL}/oferty/q/{quote(query)}"
                self._sleep_polite()
                try:
                    resp = client.get(url)
                except Exception as exc:
                    outcome.error = f"Allegro Lokalnie request failed for '{query}': {exc}"
                    continue

                if is_antibot_response(resp.status_code, resp.text):
                    outcome.blocked = True
                    outcome.error = f"Allegro Lokalnie anti-bot response (HTTP {resp.status_code})"
                    return outcome
                if resp.status_code != 200:
                    continue

                soup = BeautifulSoup(resp.text, "lxml")
                cards = soup.select("article.mlc-card, article[class*='card']")
                if not cards:
                    cards = soup.select('a[href*="/oferta/"]')

                for card in cards:
                    listing = parse_card(card, profile)
                    if listing is None or listing.id in by_id:
                        continue
                    by_id[listing.id] = listing

            detail_fetches = 0
            for listing in by_id.values():
                if self.has_detail_fn and self.has_detail_fn(
                    profile.profile_id, listing.source, listing.id
                ):
                    continue
                if detail_fetches >= self.max_detail_fetches:
                    break
                self._sleep_polite()
                try:
                    resp = client.get(listing.url)
                except Exception:
                    continue
                if is_antibot_response(resp.status_code, resp.text):
                    outcome.blocked = True
                    outcome.error = "Allegro Lokalnie detail fetch anti-bot triggered"
                    break
                if resp.status_code == 200:
                    enrich_from_detail_html(listing, resp.text)
                    detail_fetches += 1

        outcome.listings = list(by_id.values())
        return outcome
