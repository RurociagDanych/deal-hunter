"""Optional blocked-aware Vinted.pl catalog scraper."""

from __future__ import annotations

from urllib.parse import quote

from dh.models import Listing, ScrapeOutcome, SearchProfile
from dh.scrapers.base import BaseScraper, is_antibot_response, parse_price


class VintedScraper(BaseScraper):
    """Scraper for Vinted.pl that detects and reports anti-bot gates without bypassing them."""

    source_name = "vinted"

    def scrape(self, profile: SearchProfile) -> ScrapeOutcome:
        """Fetch Vinted.pl catalog items or stop cleanly if gated by anti-bot protection."""
        outcome = ScrapeOutcome(source=self.source_name)
        seen_ids: set[str] = set()

        with self._client() as client:
            self._sleep_polite()
            try:
                home = client.get("https://www.vinted.pl/")
            except Exception as exc:
                outcome.error = f"Vinted session init failed: {exc}"
                return outcome

            if is_antibot_response(home.status_code, home.text):
                outcome.blocked = True
                outcome.error = (
                    f"Vinted gated by anti-bot/Cloudflare (HTTP {home.status_code}); "
                    "skipped without bypassing."
                )
                return outcome

            for query in profile.queries:
                outcome.queries_run += 1
                url = (
                    "https://www.vinted.pl/api/v2/catalog/items"
                    f"?search_text={quote(query)}&per_page=24"
                )
                self._sleep_polite()
                try:
                    resp = client.get(url, headers={"Accept": "application/json"})
                except Exception as exc:
                    outcome.error = f"Vinted query '{query}' failed: {exc}"
                    continue

                if is_antibot_response(resp.status_code, resp.text):
                    outcome.blocked = True
                    outcome.error = (
                        f"Vinted API gated by anti-bot (HTTP {resp.status_code}); "
                        "skipped without bypassing."
                    )
                    return outcome
                if resp.status_code != 200:
                    continue

                try:
                    payload = resp.json()
                except Exception:
                    continue

                for item in payload.get("items") or []:
                    item_id = str(item.get("id") or "")
                    if not item_id or item_id in seen_ids:
                        continue
                    seen_ids.add(item_id)
                    price_raw = item.get("price")
                    if isinstance(price_raw, dict):
                        price = parse_price(str(price_raw.get("amount") or ""))
                    else:
                        price = parse_price(str(price_raw or ""))
                    item_url = str(item.get("url") or "")
                    if item_url and not item_url.startswith("http"):
                        item_url = "https://www.vinted.pl" + item_url
                    photo = item.get("photo")
                    images: list[str] = []
                    if isinstance(photo, dict) and isinstance(photo.get("url"), str):
                        images.append(photo["url"])
                    outcome.listings.append(
                        Listing(
                            source=self.source_name,
                            id=item_id,
                            profile_id=profile.profile_id,
                            title=str(item.get("title") or "").strip(),
                            price=price,
                            currency=profile.currency or "PLN",
                            location="Vinted.pl",
                            url=item_url,
                            description=str(item.get("description") or ""),
                            images=images,
                            is_business=False,
                            details_fetched=bool(item.get("description")),
                        )
                    )

        return outcome
