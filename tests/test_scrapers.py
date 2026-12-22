from __future__ import annotations

import json
from pathlib import Path

from bs4 import BeautifulSoup

from dh.models import SearchProfile
from dh.scrapers.allegro_lokalnie import enrich_from_detail_html, parse_card
from dh.scrapers.base import is_antibot_response, parse_price
from dh.scrapers.external import import_external_listings, parse_opengraph_html
from dh.scrapers.olx import build_olx_search_url, extract_olx_ads, parse_olx_ad


def _sample_profile() -> SearchProfile:
    return SearchProfile(
        profile_id="headphones",
        product_name="Sony WH-1000XM5",
        queries=["sony wh-1000xm5"],
    )


def test_parse_price_handles_polish_and_euro_formats() -> None:
    assert parse_price("1 299,50 zł") == 1299.5
    assert parse_price("850 PLN") == 850.0
    assert parse_price("249.99 €") == 249.99
    assert parse_price("Do negocjacji") is None


def test_is_antibot_response_flags_cloudflare_and_short_403() -> None:
    assert is_antibot_response(200, "<html><title>Just a moment...</title></html>")
    assert is_antibot_response(403, "Access denied")
    assert not is_antibot_response(200, "<html><body>Normal catalog page</body></html>")


def test_olx_url_and_prerendered_state_parsing() -> None:
    assert build_olx_search_url("Sony WH 1000XM5") == "https://www.olx.pl/oferty/q-sony-wh-1000xm5/"
    assert (
        build_olx_search_url("Sony WH 1000XM5", "elektronika/audio", page=2)
        == "https://www.olx.pl/elektronika/audio/q-sony-wh-1000xm5/?page=2"
    )

    state = {
        "listing": {
            "listing": {
                "ads": [
                    {
                        "id": "998877",
                        "title": "Sony WH-1000XM5 czarne idealne",
                        "url": "https://www.olx.pl/d/oferta/sony-xm5-ID123.html",
                        "price": {"regularPrice": {"value": 920, "currencyCode": "PLN"}},
                        "location": {"pathName": "Warszawa, Mokotów"},
                        "description": "<p>Używane 2 miesiące, pełen komplet.</p>",
                        "photos": [
                            "https://img.example.com/1.jpg",
                            "https://img.example.com/2.jpg",
                        ],
                        "isBusiness": False,
                        "itemCondition": "used",
                        "params": [{"name": "Stan", "normalizedValue": "Używane"}],
                    }
                ]
            }
        }
    }
    encoded_inner = json.dumps(json.dumps(state))
    html = f"<script>window.__PRERENDERED_STATE__ = {encoded_inner};</script>"

    ads = extract_olx_ads(html)
    assert len(ads) == 1
    listing = parse_olx_ad(ads[0], _sample_profile())
    assert listing is not None
    assert listing.id == "998877"
    assert listing.price == 920.0
    assert listing.location == "Warszawa, Mokotów"
    assert listing.is_business is False
    assert listing.raw_params["Stan"] == "Używane"
    assert len(listing.images) == 2


def test_allegro_lokalnie_card_and_detail_enrichment() -> None:
    card_html = """
    <article class="mlc-card">
      <a href="/oferta/sony-wh-1000xm5-abc123?ref=search">
        <h2>Sony WH-1000XM5 etui pudełko</h2>
        <span class="price">890 zł</span>
        <span class="location">Kraków</span>
        <span>Osoba prywatna</span>
        <img src="https://a.allegroimg.com/s400/thumb.jpg" />
      </a>
    </article>
    """
    card = BeautifulSoup(card_html, "lxml").select_one("article")
    assert card is not None
    listing = parse_card(card, _sample_profile())
    assert listing is not None
    assert listing.id == "sony-wh-1000xm5-abc123"
    assert listing.price == 890.0
    assert listing.is_business is False

    detail_html = """
    <html><body>
      <div data-testid="description">Słuchawki w idealnym stanie, gwarancja do 2027.</div>
      <tr><td>Stan</td><td>Bardzo dobry</td></tr>
      <script>
        var gallery = [
          "https://a.allegroimg.com/s1024/photo1.jpg",
          "https://a.allegroimg.com/s1024/photo2.jpg"
        ];
      </script>
    </body></html>
    """
    enriched = enrich_from_detail_html(listing, detail_html)
    assert enriched.details_fetched is True
    assert "gwarancja" in enriched.description
    assert enriched.raw_params["Stan"] == "Bardzo dobry"
    assert enriched.images == [
        "https://a.allegroimg.com/s1024/photo1.jpg",
        "https://a.allegroimg.com/s1024/photo2.jpg",
    ]


def test_external_import_json_and_opengraph(tmp_path: Path) -> None:
    profile = _sample_profile()
    og_html = """
    <html>
      <head>
        <meta property="og:title" content="Sony WH-1000XM5 Silver" />
        <meta property="og:description" content="Mint condition with original case." />
        <meta property="product:price:amount" content="210" />
        <meta property="product:price:currency" content="EUR" />
        <meta property="og:image" content="https://cdn.example.com/xm5.jpg" />
      </head>
    </html>
    """
    og_listing = parse_opengraph_html("https://www.ebay.de/itm/12345", og_html, profile)
    assert og_listing is not None
    assert og_listing.source == "ebay.de"
    assert og_listing.price == 210.0
    assert og_listing.currency == "EUR"
    assert og_listing.images == ["https://cdn.example.com/xm5.jpg"]

    payload_path = tmp_path / "leads.json"
    payload_path.write_text(
        json.dumps(
            [
                {
                    "source": "kleinanzeigen",
                    "id": "ka-42",
                    "title": "Sony WH-1000XM5 wie neu",
                    "price": 840,
                    "location": "Berlin",
                    "url": "https://www.kleinanzeigen.de/s-anzeige/42",
                    "description": "Original packaging and invoice included.",
                    "images": ["https://img.example.com/ka1.jpg"],
                    "is_business": False,
                }
            ]
        ),
        encoding="utf-8",
    )
    outcome = import_external_listings(payload_path, profile)
    assert len(outcome.listings) == 1
    assert outcome.listings[0].source == "kleinanzeigen"
    assert outcome.listings[0].price == 840.0
