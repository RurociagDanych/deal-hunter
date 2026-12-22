# AGENTS.md

## Purpose

`deal-hunter` is a self-contained, multi-harness agent skill for searching and verifying marketplace deals for any product. It guides agents to clarify missing user parameters, scrape and cache listings with SQLite price history, apply deterministic profile scoring, and inspect TOP candidate photos natively without external vision API keys.

## Layout

- `skills/deal-hunter/` - self-contained Agent Skill (`SKILL.md`, `references/`, `agents/openai.yaml`, PEP 723 `scripts/`)
- `.claude-plugin/` - Claude Code plugin and marketplace manifests
- `scripts/` - repository validation tooling (`validate_skill.py`)
- `tests/` - pytest unit and integration tests for scrapers, filters, scoring, storage, vision, CLI, and skill metadata
- `.github/workflows/` - GitHub Actions CI pipeline

## Commands

- Install dev environment: `uv sync`
- Lint: `uv run ruff check .`
- Format: `uv run ruff format .`
- Test: `uv run pytest -v`
- Validate skill packaging: `uv run python scripts/validate_skill.py`
- Run skill CLI standalone: `uv run skills/deal-hunter/scripts/deal_hunter.py --help`
- Deploy dry-run: Not applicable (local agent skill package only)

## Conventions

- Code, identifiers, filenames, tests, commits, and repository docs are strictly in English; localized strings appear only in generated user reports (`report.py`) and marketplace keyword/DOM matchers.
- Formatter and linter: `ruff` (line length 100, `E501` ignored).
- Commit messages follow Conventional Commits (`feat:`, `fix:`, `docs:`, `ci:`, `refactor:`, `chore:`), subject at most 72 characters.
- Branch naming: `feat/<short-topic>`, `fix/<short-topic>`, or `chore/<short-topic>` from `main`.
- Unit and integration tests live in `tests/` and run with `uv run pytest`.

### Module structure

- Keep one responsibility per module and group features as packages (for example `skills/deal-hunter/scripts/dh/scrapers/` with `olx.py`, `allegro_lokalnie.py`, `vinted.py`, and `external.py`).
- No catch-all utility modules (`utils.py`, `helpers.py`, `common.py`).
- Source files stay at or under 600 lines (enforced by `scripts/validate_skill.py` in CI). Split before exceeding the cap.

## Guardrails

- Never commit `.env`, `data/`, `*.db`, secrets, tokens, or local filesystem paths.
- Never bypass CAPTCHAs, Cloudflare challenges, or anti-bot gates; detect and report blocked sources cleanly.
- Never force-push, rewrite published git history, or delete/archive repositories without owner confirmation.
- Generated runtime artifacts (`data/`, `.venv/`, `.pytest_cache/`, `.ruff_cache/`, `report.md`) are gitignored.
- Authoritative lock file: `uv.lock`.
