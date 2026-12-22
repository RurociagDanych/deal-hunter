"""Shared HTTP client defaults, polite rate limiting, price parsing, and anti-bot checks."""

from __future__ import annotations

import random
import re
import time
from abc import ABC, abstractmethod
from collections.abc import Callable

import httpx

from dh.models import ScrapeOutcome, SearchProfile

DEFAULT_HEADERS: dict[str, str] = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "pl-PL,pl;q=0.9,en-US;q=0.8,en;q=0.7",
}

ANTIBOT_MARKERS: tuple[str, ...] = (
    "<title>Just a moment...</title>",
    "cf-browser-verification",
    "challenge-platform",
    "g-recaptcha",
    "hcaptcha",
    "datadome",
    "verify you are human",
)

PRICE_RE = re.compile(
    r"(\d[\d\s\xa0]*(?:[.,]\d{1,2})?)\s*(?:zł|pln|eur|usd|gbp|€|\$|£)",
    re.IGNORECASE,
)


def parse_price(text: str | None) -> float | None:
    """Extract a numeric price from marketplace text containing spaces or currency symbols."""
    if not text:
        return None
    match = PRICE_RE.search(text)
    raw = match.group(1) if match else text
    cleaned = re.sub(r"[^\d.,]", "", raw).replace(",", ".")
    if not cleaned:
        return None
    if cleaned.count(".") > 1:
        parts = cleaned.split(".")
        cleaned = "".join(parts[:-1]) + "." + parts[-1]
    try:
        return float(cleaned)
    except ValueError:
        return None


def is_antibot_response(status_code: int, body: str) -> bool:
    """Detect CAPTCHA or anti-bot challenge responses so scrapers stop cleanly without bypassing."""
    lower = body[:6000].lower()
    if any(marker.lower() in lower for marker in ANTIBOT_MARKERS):
        return True
    return status_code in (403, 429) and len(body) < 25000


class BaseScraper(ABC):
    """Abstract polite HTTP scraper with jittered request pacing."""

    source_name: str = ""

    def __init__(
        self,
        min_delay_sec: float = 0.8,
        max_delay_sec: float = 2.0,
        timeout_sec: float = 20.0,
        has_detail_fn: Callable[[str, str, str], bool] | None = None,
    ) -> None:
        self.min_delay_sec = min_delay_sec
        self.max_delay_sec = max_delay_sec
        self.timeout_sec = timeout_sec
        self.has_detail_fn = has_detail_fn
        self._last_request_ts = 0.0

    def _client(self, extra_headers: dict[str, str] | None = None) -> httpx.Client:
        headers = dict(DEFAULT_HEADERS)
        if extra_headers:
            headers.update(extra_headers)
        return httpx.Client(
            headers=headers,
            follow_redirects=True,
            timeout=self.timeout_sec,
        )

    def _sleep_polite(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_request_ts
        target = random.uniform(self.min_delay_sec, self.max_delay_sec)
        if self._last_request_ts > 0 and elapsed < target:
            time.sleep(target - elapsed)
        self._last_request_ts = time.monotonic()

    @abstractmethod
    def scrape(self, profile: SearchProfile) -> ScrapeOutcome:
        """Fetch listings matching the supplied SearchProfile."""
