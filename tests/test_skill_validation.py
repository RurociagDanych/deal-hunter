from __future__ import annotations

from pathlib import Path

import pytest

from validate_skill import (
    validate_markdown_links,
    validate_plugin_manifest,
    validate_skill_dir,
    validate_source_line_limits,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_repository_skill_and_plugin_packaging_is_valid() -> None:
    skill_dir = REPO_ROOT / "skills" / "deal-hunter"
    validate_skill_dir(skill_dir)
    validate_plugin_manifest(REPO_ROOT / ".claude-plugin", {"deal-hunter"})
    assert validate_source_line_limits(REPO_ROOT) == []


def test_validate_skill_rejects_broken_link_and_bad_name(tmp_path: Path) -> None:
    bad_dir = tmp_path / "Bad_Name"
    bad_dir.mkdir()
    (bad_dir / "SKILL.md").write_text(
        "---\nname: Bad_Name\ndescription: Invalid skill name.\n---\n# Bad\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="lowercase hyphenated"):
        validate_skill_dir(bad_dir)

    broken_md = tmp_path / "broken.md"
    broken_md.write_text("See [missing](references/does-not-exist.md).\n", encoding="utf-8")
    with pytest.raises(ValueError, match="broken relative link"):
        validate_markdown_links(broken_md)
