# deal-hunter

[![CI](https://github.com/RurociagDanych/deal-hunter/actions/workflows/ci.yml/badge.svg)](https://github.com/RurociagDanych/deal-hunter/actions/workflows/ci.yml)

Generic, self-contained agent skill for finding secondhand and marketplace deals for any product with clarifying intake, SQLite price tracking, deterministic scoring, and native multimodal photo inspection.

**Status:** Active (last substantive change: 2026-12-22)

## Architecture

```mermaid
flowchart LR
    User["User Request"] --> Intake["SKILL.md Intake (clarify missing params)"]
    Intake --> Profile["profile.json (queries, budget, rules, vision checklist)"]
    Profile --> Scrapers["Scrapers (OLX.pl / Allegro Lokalnie / Vinted / External URLs)"]
    Scrapers --> DB["SQLite Cache & Price History"]
    DB --> Analyzer["Deterministic Filters & 0-100 Scoring"]
    Analyzer --> Inbox["vision-export (TOP N + buffer photos)"]
    Inbox --> Vision["Agent Native Multimodal Photo Inspection"]
    Vision --> Report["vision-import & report.md"]
```

## Quick start

### Install as an Agent Skill

Install via the Agent Skills CLI or copy `skills/deal-hunter/` into your workspace `.agents/skills/` (Antigravity) or global skills folder:

```bash
npx skills add RurociagDanych/deal-hunter
```

For Claude Code plugin installation:

```text
/plugin marketplace add /path/to/deal-hunter
/plugin install deal-hunter@deal-hunter
```

For Codex, reference the skill with `$deal-hunter` (metadata lives in `skills/deal-hunter/agents/openai.yaml`).

### Run the standalone CLI directly

The skill scripts use PEP 723 inline dependencies, so `uv run` executes them with no package install step:

```bash
uv run skills/deal-hunter/scripts/deal_hunter.py doctor
uv run skills/deal-hunter/scripts/deal_hunter.py init-profile draft_profile.json
uv run skills/deal-hunter/scripts/deal_hunter.py scrape data/<profile_id>/profile.json
uv run skills/deal-hunter/scripts/deal_hunter.py analyze data/<profile_id>/profile.json
uv run skills/deal-hunter/scripts/deal_hunter.py vision-export data/<profile_id>/profile.json --top 5 --buffer 3
# Agent inspects downloaded photos and writes data/<profile_id>/vision_inbox/reviews.json
uv run skills/deal-hunter/scripts/deal_hunter.py vision-import data/<profile_id>/profile.json data/<profile_id>/vision_inbox/reviews.json
```

## Configuration

See [.env.example](.env.example) for optional runtime overrides.

| Variable | Purpose |
| --- | --- |
| `DEAL_HUNTER_DATA_DIR` | Default base directory for saved search profiles and SQLite databases |
| `DEAL_HUNTER_MIN_DELAY_SEC` | Minimum polite delay in seconds between scraper HTTP requests |
| `DEAL_HUNTER_MAX_DELAY_SEC` | Maximum polite delay in seconds between scraper HTTP requests |
| `DEAL_HUNTER_MAX_DETAIL_FETCHES` | Maximum unseen Allegro Lokalnie detail pages fetched per run |
| `DEAL_HUNTER_VISION_MAX_IMAGES` | Maximum photos downloaded per candidate for native visual review |

## Testing

```bash
uv sync
uv run ruff check .
uv run pytest -v
uv run python scripts/validate_skill.py
```

## Deployment

Not deployed; local agent skill and CLI only.

## License

MIT - see [LICENSE](LICENSE).
