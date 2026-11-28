from pathlib import Path

import pytest

from src.python import bakefile

PRIVATE_ENTRY = """
[dotfiles."~/.claude/settings.json/enforced"]
source = "private/src/merge/.claude/settings.json"
merge = true
"""
RENDERED_ENTRY = """
[dotfiles."~/.claude/settings.json/skills"]
source = "src/merge/.claude/settings.skills.json.tera"
merge = true
template = "tera"
"""


def _merge_source(fake_repo: Path, content: str) -> None:
    source = fake_repo / "private/src/merge/.claude/settings.json"
    source.parent.mkdir(parents=True)
    source.write_text(content)
    (fake_repo / "mise.private.toml").write_text(PRIVATE_ENTRY)
    (fake_repo / "mise.toml").write_text(RENDERED_ENTRY)


def test_lint_fails_when_a_hand_written_merge_source_sets_skill_overrides(
    bakebook: bakefile.MyBakebook, fake_repo: Path
) -> None:
    _merge_source(fake_repo, '{"skillOverrides": {"grilling": "off"}}\n')
    with pytest.raises(SystemExit, match=r"private/src/merge/\.claude/settings\.json"):
        bakebook._lint_skill_overrides()


def test_lint_accepts_the_rendered_levels_as_the_only_source(
    bakebook: bakefile.MyBakebook, fake_repo: Path
) -> None:
    _merge_source(fake_repo, '{"disableWorkflows": true}\n')
    bakebook._lint_skill_overrides()
