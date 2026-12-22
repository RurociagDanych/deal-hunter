---
name: deal-hunter
description: >-
  Find, score, and visually inspect marketplace deals for any product using local
  SQLite price tracking and native multimodal photo review. Activate when the user
  asks to search for a product or secondhand deal, provides an underspecified buying
  request that needs clarifying parameters, wants to refresh a saved search for new
  listings or price drops, or wants listing photos checked for condition and defects.
license: MIT
compatibility: >-
  Requires uv (Python >=3.12) and native multimodal image reading for photo inspection.
metadata:
  author: RurociagDanych
  version: "0.1.0"
---

# Deal Hunter

Run a repeatable product-finding pipeline for any item: clarify missing buying
parameters, scrape and cache listings with SQLite price history, filter and score
deterministically, and visually inspect TOP candidate photos natively without
external vision API keys.

Run every CLI command via `uv run <skill_dir>/scripts/deal_hunter.py ...` where
`<skill_dir>` is the directory containing this `SKILL.md`.

## Workflow

### 1. Clarify missing requirements before searching

Check whether the user is refreshing an existing saved profile (`status`) or
starting a new product search.

For a new search, verify that every **decisive parameter** for the product
category is known:
- Exact sizing, fit, dimensions, or technical variant (e.g., shoe EU/CM size, bike frame size, camera mount, RAM/storage)
- Budget ceiling (and ideal target price if known)
- Acceptable condition floor (new, like-new, used) and deal-breakers
- Preferred brands/models, seller type, or pickup location/shipping

If any decisive parameter is missing, ask **2 to 4 concise numbered questions**
in the user's language (offering sensible defaults) and wait for their reply
before creating a profile or scraping. Read
[`references/intake-guide.md`](references/intake-guide.md) when selecting
category-specific questions.

**Done when:** Every decisive parameter is confirmed by the user or loaded from
an existing `profile.json`.

### 2. Create or load the search profile

Run `uv run <skill_dir>/scripts/deal_hunter.py status` to check existing profiles.

For a new search, author a profile JSON containing:
- Multi-angle search `queries` (local language plus model/brand variants)
- Budget bounds (`min_price`, `target_price`, `max_price`) and `sources`
- `must_have_groups`, `exclude_keywords`, and weighted `preferred_keywords`
- Product-specific `vision_checklist` and `vision_red_flags` tailored to what
  photos can actually verify (labels, wear zones, authenticity markers, missing parts)
- `seller_questions` covering specs that listings often omit

Read [`references/profile-schema.md`](references/profile-schema.md) for the exact
schema and examples, then validate and save the profile:

```bash
uv run <skill_dir>/scripts/deal_hunter.py init-profile /tmp/draft_profile.json
```

**Done when:** `init-profile` exits 0 and writes `data/<profile_id>/profile.json`.

### 3. Scrape, import external leads, and score

Run configured marketplace scrapers (`olx`, `allegro_lokalnie`, optional `vinted`):

```bash
uv run <skill_dir>/scripts/deal_hunter.py scrape data/<profile_id>/profile.json --olx-pages 2
```

When a portal reports `BLOCKED` (CAPTCHA or Cloudflare), report it transparently
and proceed with unblocked sources. Never attempt to bypass anti-bot challenges.

If the product is also sold on international or specialist portals (e.g., eBay,
Kleinanzeigen, outlet stores), gather candidate URLs or listing JSON via web
search and ingest them into the same SQLite database:

```bash
uv run <skill_dir>/scripts/deal_hunter.py import-listings data/<profile_id>/profile.json leads.json --fetch-metadata
```

Run deterministic filtering and 0-100 scoring:

```bash
uv run <skill_dir>/scripts/deal_hunter.py analyze data/<profile_id>/profile.json
```

If zero accepted candidates remain, inspect whether a filter or query is overly
strict, adjust the profile once, and re-run `analyze --force`.

**Done when:** `analyze` prints the summary table with ranked accepted candidates.

### 4. Export and visually inspect TOP candidate photos

Export unreviewed TOP 5 (+ 3 backup) candidates and download their photos locally:

```bash
uv run <skill_dir>/scripts/deal_hunter.py vision-export data/<profile_id>/profile.json --top 5 --buffer 3
```

Read `data/<profile_id>/vision_inbox/manifest.json`. If `candidates` is empty,
every current TOP listing already has a cached photo review matching its current
images; skip directly to Step 5.

Otherwise, read [`references/vision-rubric.md`](references/vision-rubric.md) and
inspect every exported candidate's `image_paths` in batches of 4 to 6 images
using your native image-reading tool (`read_file`):
- Cross-check visible size tags, model stamps, serial/authenticity cues, and
  completeness against the listing title and `vision_checklist`.
- Flag or reject any item showing `vision_red_flags`, structural damage, heavy
  wear, stock-only photos hiding condition, or mismatched model/size.
- Continue into backup candidates until **5 passing listings** (or all exported
  candidates) are visually verified.

Write `data/<profile_id>/vision_inbox/reviews.json` following the schema in
[`references/vision-rubric.md`](references/vision-rubric.md), copying
`images_hash` verbatim from `manifest.json`.

**Done when:** Every inspected candidate has a valid entry in `reviews.json` and
at least 5 passing listings (or all available candidates) are verified.

### 5. Import reviews and present verified results

Import `reviews.json` into SQLite and regenerate the Markdown report:

```bash
uv run <skill_dir>/scripts/deal_hunter.py vision-import data/<profile_id>/profile.json data/<profile_id>/vision_inbox/reviews.json
```

(If Step 4 had no unreviewed candidates, run `report` instead.)

Deliver a concise summary in the user's language containing:
- Verified TOP deals with price, any detected price drops, photo grade, key
  photo-verified facts, and clickable links
- Visually rejected traps caught during photo inspection and why they failed
- Any blocked sources or open seller verification questions
- Clickable link to `data/<profile_id>/report.md` and the saved `profile_id` for
  future refresh runs

**Done when:** `report.md` is written and the user receives the verified shortlist.
