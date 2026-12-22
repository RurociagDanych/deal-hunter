"""Validate Agent Skills, Codex, Claude Code packaging, links, and source line limits."""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

import yaml

FRONTMATTER_RE = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
SKILL_NAME_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]+)?\)")

REQUIRED_FRONTMATTER_KEYS = {"name", "description"}
OPTIONAL_FRONTMATTER_KEYS = {
    "license",
    "compatibility",
    "metadata",
    "allowed-tools",
    "disallowed-tools",
    "disable-model-invocation",
    "when_to_use",
    "context",
    "agent",
}
ALLOWED_FRONTMATTER_KEYS = REQUIRED_FRONTMATTER_KEYS | OPTIONAL_FRONTMATTER_KEYS
MAX_SKILL_NAME_LEN = 64
MAX_DESCRIPTION_LEN = 1024
MAX_SKILL_MD_LINES = 500
MAX_SOURCE_PY_LINES = 600

QUOTED_FIELD_RE = {
    field: re.compile(rf"^\s*{field}:\s*(['\"]).+\1\s*$", re.MULTILINE)
    for field in ("display_name", "short_description", "default_prompt")
}


def load_frontmatter(skill_file: Path) -> tuple[dict[str, object], int]:
    """Parse and validate YAML frontmatter keys from SKILL.md and return total line count."""
    content = skill_file.read_text(encoding="utf-8")
    lines = content.splitlines()
    match = FRONTMATTER_RE.match(content)
    if match is None:
        raise ValueError("SKILL.md is missing YAML frontmatter")
    data = yaml.safe_load(match.group(1))
    if not isinstance(data, dict):
        raise ValueError("SKILL.md frontmatter must be a mapping")
    extra_keys = sorted(set(data) - ALLOWED_FRONTMATTER_KEYS)
    if extra_keys:
        raise ValueError(
            "SKILL.md frontmatter contains unsupported keys: "
            f"{', '.join(extra_keys)}; allowed: {', '.join(sorted(ALLOWED_FRONTMATTER_KEYS))}"
        )
    return data, len(lines)


def validate_markdown_links(md_file: Path) -> None:
    """Ensure every relative markdown file link inside md_file resolves to an existing path."""
    content = md_file.read_text(encoding="utf-8")
    for raw_target in MD_LINK_RE.findall(content):
        target = raw_target.strip()
        if not target or target.startswith(("http://", "https://", "mailto:", "file://")):
            continue
        resolved = (md_file.parent / target).resolve()
        if not resolved.exists():
            raise ValueError(f"{md_file.name} has broken relative link: {target}")


def validate_interface_yaml(skill_dir: Path, skill_name: str) -> None:
    """Validate Codex agents/openai.yaml metadata for a skill."""
    interface_file = skill_dir / "agents" / "openai.yaml"
    if not interface_file.is_file():
        raise ValueError("agents/openai.yaml is missing")

    content = interface_file.read_text(encoding="utf-8")
    for field, pattern in QUOTED_FIELD_RE.items():
        if pattern.search(content) is None:
            raise ValueError(f"agents/openai.yaml field {field} must be present and quoted")

    data = yaml.safe_load(content)
    if not isinstance(data, dict):
        raise ValueError("agents/openai.yaml must be a mapping")

    interface = data.get("interface")
    if not isinstance(interface, dict):
        raise ValueError("agents/openai.yaml must contain an interface mapping")

    for field in ("display_name", "short_description", "default_prompt"):
        value = interface.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"agents/openai.yaml field {field} must be a non-empty string")

    required_prompt_ref = f"${skill_name}"
    if required_prompt_ref not in interface["default_prompt"]:
        raise ValueError(f"default_prompt must mention {required_prompt_ref}")


def validate_skill_dir(skill_dir: Path) -> None:
    """Validate a single skill directory against Agent Skills and multi-harness standards."""
    if not skill_dir.exists() or not skill_dir.is_dir():
        raise ValueError("skill directory does not exist")

    skill_file = skill_dir / "SKILL.md"
    if not skill_file.is_file():
        raise ValueError("SKILL.md is missing")

    frontmatter, line_count = load_frontmatter(skill_file)
    if line_count > MAX_SKILL_MD_LINES:
        raise ValueError(f"SKILL.md exceeds {MAX_SKILL_MD_LINES} lines ({line_count})")

    skill_name = frontmatter.get("name")
    if not isinstance(skill_name, str) or not skill_name.strip():
        raise ValueError("SKILL.md frontmatter name must be a non-empty string")
    if len(skill_name) > MAX_SKILL_NAME_LEN or not SKILL_NAME_RE.match(skill_name):
        raise ValueError(
            f"SKILL.md frontmatter name {skill_name!r} must be lowercase hyphenated "
            f"(1-{MAX_SKILL_NAME_LEN} chars)"
        )
    if skill_dir.name != skill_name:
        raise ValueError(
            f"skill directory basename must match frontmatter name: "
            f"{skill_dir.name!r} != {skill_name!r}"
        )

    description = frontmatter.get("description")
    if not isinstance(description, str) or not description.strip():
        raise ValueError("SKILL.md frontmatter description must be a non-empty string")
    if len(description) > MAX_DESCRIPTION_LEN:
        raise ValueError(
            f"SKILL.md frontmatter description exceeds {MAX_DESCRIPTION_LEN} chars "
            f"({len(description)})"
        )

    validate_markdown_links(skill_file)
    refs_dir = skill_dir / "references"
    if refs_dir.is_dir():
        for ref_file in sorted(refs_dir.glob("*.md")):
            validate_markdown_links(ref_file)

    validate_interface_yaml(skill_dir, skill_name)


def validate_plugin_manifest(plugin_dir: Path, expected_skills: set[str]) -> None:
    """Validate Claude Code plugin.json and marketplace.json against shipped skills."""
    manifest_path = plugin_dir / "plugin.json"
    if not manifest_path.is_file():
        raise ValueError(".claude-plugin/plugin.json is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict) or not str(manifest.get("name") or "").strip():
        raise ValueError("plugin.json must define a non-empty name")
    plugin_name = str(manifest["name"])

    marketplace_path = plugin_dir / "marketplace.json"
    if not marketplace_path.is_file():
        raise ValueError(".claude-plugin/marketplace.json is missing")
    marketplace = json.loads(marketplace_path.read_text(encoding="utf-8"))
    plugins = marketplace.get("plugins") if isinstance(marketplace, dict) else None
    if not isinstance(plugins, list) or not plugins:
        raise ValueError("marketplace.json must list at least one plugin")
    names = {entry.get("name") for entry in plugins if isinstance(entry, dict)}
    if plugin_name not in names:
        raise ValueError(
            f"marketplace.json must list plugin {plugin_name!r}; found: {sorted(names)}"
        )

    skills_root = plugin_dir.parent / "skills"
    shipped = (
        {p.name for p in skills_root.iterdir() if p.is_dir()} if skills_root.is_dir() else set()
    )
    if shipped != expected_skills:
        raise ValueError(
            f"skills/ directory {sorted(shipped)} does not match validated skills "
            f"{sorted(expected_skills)}"
        )


def validate_source_line_limits(root: Path, max_lines: int = MAX_SOURCE_PY_LINES) -> list[str]:
    """Check that no non-test Python source file exceeds max_lines."""
    violations: list[str] = []
    for folder in (root / "skills", root / "scripts"):
        if not folder.is_dir():
            continue
        for py_file in sorted(folder.rglob("*.py")):
            count = len(py_file.read_text(encoding="utf-8").splitlines())
            if count > max_lines:
                violations.append(f"{py_file}: {count} lines exceeds limit of {max_lines}")
    return violations


def parse_args() -> argparse.Namespace:
    """Parse CLI arguments for the skill validation tool."""
    parser = argparse.ArgumentParser(
        description="Validate Agent Skills, Codex, Claude Code manifests, and source line limits."
    )
    parser.add_argument(
        "paths",
        nargs="*",
        type=Path,
        help="Skill directories to validate. Defaults to every child directory in ./skills.",
    )
    parser.add_argument(
        "--skip-plugin",
        action="store_true",
        help="Skip Claude Code plugin/marketplace manifest validation.",
    )
    return parser.parse_args()


def main() -> int:
    """Run all configured validations and exit non-zero on any failure."""
    args = parse_args()
    root = Path.cwd()
    skill_dirs = args.paths or sorted(path for path in (root / "skills").iterdir() if path.is_dir())
    if not skill_dirs:
        print("No skill directories found to validate.", file=sys.stderr)
        return 1

    failures: list[str] = []
    for skill_dir in skill_dirs:
        try:
            validate_skill_dir(skill_dir)
        except (OSError, yaml.YAMLError, ValueError) as exc:
            failures.append(f"{skill_dir}: {exc}")

    if not args.skip_plugin and not args.paths:
        try:
            validate_plugin_manifest(root / ".claude-plugin", {d.name for d in skill_dirs})
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            failures.append(f".claude-plugin: {exc}")
        failures.extend(validate_source_line_limits(root))

    if failures:
        for failure in failures:
            print(failure, file=sys.stderr)
        return 1

    print(f"OK: validated {len(skill_dirs)} skill(s) and repository packaging.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
