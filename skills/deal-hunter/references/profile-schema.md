# Profile & External Listings Schema

## `profile.json` schema

```json
{
  "profile_id": "trail-shoes-eu43",
  "product_name": "Men's trail running shoes EU 43 (27.5 cm)",
  "language": "pl",
  "currency": "PLN",
  "queries": [
    "buty trailowe 43",
    "salomon speedcross 43",
    "hoka speedgoat 43",
    "altra lone peak 43"
  ],
  "sources": ["olx", "allegro_lokalnie"],
  "olx_category_path": null,
  "min_price": 120,
  "target_price": 280,
  "max_price": 450,
  "seller_type": "any",
  "location_preferred": ["Warszawa", "Kraków"],
  "must_have_groups": [
    {
      "name": "Size EU 43 / 27.5 cm",
      "any_of": ["43", "43 1/3", "43.5", "27.5", "27,5"],
      "hard_reject_if_missing": true
    }
  ],
  "exclude_keywords": [
    "damskie",
    "dziecięce",
    "uszkodzone",
    "re:rozmiar\\s*(3[5-9]|4[015678])"
  ],
  "preferred_keywords": [
    {
      "label": "Vibram Megagrip",
      "terms": ["vibram", "megagrip"],
      "weight": 10
    },
    {
      "label": "Gore-Tex",
      "terms": ["gore-tex", "gtx"],
      "weight": 6
    },
    {
      "label": "Top trail models",
      "terms": ["speedgoat", "lone peak", "speedcross", "bushido", "peregrine"],
      "weight": 12
    }
  ],
  "vision_checklist": [
    "Verify size tag inside tongue matches EU 43 / 27.5 cm and men's/unisex sizing.",
    "Inspect outsole lugs for rounded/flat wear zones, especially heel and forefoot.",
    "Check upper mesh flex creases for tears, holes, or sole separation.",
    "Check heel counter lining for holes or collapsed foam."
  ],
  "vision_red_flags": [
    "Outsole lugs worn flat or smooth.",
    "Torn upper mesh, sole peeling, or ripped heel lining.",
    "Size tag contradicts EU 43 / 27.5 cm.",
    "Stock catalog photos only with no real item photos."
  ],
  "seller_questions": [
    "What is the exact insole length in cm (and can you share a photo of the tongue size tag)?",
    "Roughly how many kilometers were run in these shoes?",
    "Are there any tears inside the heel collar or sole separation?"
  ]
}
```

### Field rules

- `profile_id`: lowercase slug (`a-z`, `0-9`, `-`), max 64 chars.
- `language`: `"en"` or `"pl"` controls report headings; match the user's language.
- `sources`: subset of `["olx", "allegro_lokalnie", "vinted"]`. Default `["olx", "allegro_lokalnie"]`; add `"vinted"` only when needed (frequently anti-bot gated).
- `olx_category_path`: optional OLX category path (e.g. `"elektronika/fotografia"`, `"sport-hobby/rowery"`). Leave `null` to search all OLX categories (`/oferty/`).
- `must_have_groups`: set `hard_reject_if_missing: true` for strict constraints (size, mount, model family) and `false` for desirable specs that may only appear in photos.
- `exclude_keywords` and `terms`: plain phrases match case-insensitively with word boundaries; prefix with `re:` for regular expressions.

## External listings JSON (`import-listings`)

Provide either a JSON array of URL strings (when using `--fetch-metadata` or plain URL fetch) or structured listing objects:

```json
[
  {
    "source": "ebay",
    "id": "ebay-123456",
    "title": "Hoka Speedgoat 5 EU 43 1/3",
    "price": 320,
    "currency": "PLN",
    "location": "Berlin / Shipping",
    "url": "https://example.com/item/123456",
    "description": "Lightly used for 40 km, original box included.",
    "images": ["https://example.com/img1.jpg", "https://example.com/img2.jpg"],
    "is_business": false
  }
]
```
