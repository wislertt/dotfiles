import json
from pathlib import Path

import pytest

from src.python.core import claude_settings

OURS = {"allow": ["Bash(git status)"], "deny": ["Read(.env)"], "defaultMode": "plan"}


def test_a_rule_added_in_claude_code_is_kept_after_ours() -> None:
    live = {"allow": ["Bash(ls)", "Bash(git status)"], "deny": []}
    assert claude_settings.combine(OURS, live, force=False) == {
        "allow": ["Bash(git status)", "Bash(ls)"],
        "deny": ["Read(.env)"],
        "defaultMode": "plan",
    }


def test_force_resets_each_list_to_ours() -> None:
    live = {"allow": ["Bash(ls)"], "deny": ["Bash(rm *)"]}
    assert claude_settings.combine(OURS, live, force=True) == OURS


def test_a_list_we_do_not_own_is_left_to_claude_code() -> None:
    live = {"ask": ["Bash(git push)"]}
    assert "ask" not in claude_settings.combine(OURS, live, force=False)


def test_a_value_that_is_not_a_list_is_ours() -> None:
    live = {"defaultMode": "acceptEdits"}
    assert claude_settings.combine(OURS, live, force=False)["defaultMode"] == "plan"


@pytest.fixture
def paths(tmp_path: Path) -> tuple[Path, Path, Path]:
    source = tmp_path / "settings.permissions.json"
    source.write_text(json.dumps({"permissions": OURS}))
    return source, tmp_path / "settings.json", tmp_path / "state" / "permissions.json"


def test_render_writes_the_combined_permissions(
    paths: tuple[Path, Path, Path],
) -> None:
    source, live, out = paths
    live.write_text(json.dumps({"model": "x", "permissions": {"allow": ["Bash(ls)"]}}))
    claude_settings.render("permissions", source, live, out, force=False)
    assert json.loads(out.read_text())["permissions"]["allow"] == [
        "Bash(git status)",
        "Bash(ls)",
    ]


def test_render_before_claude_code_wrote_any_settings(
    paths: tuple[Path, Path, Path],
) -> None:
    source, live, out = paths
    claude_settings.render("permissions", source, live, out, force=False)
    assert json.loads(out.read_text()) == {"permissions": OURS}


def test_render_without_a_source_leaves_nothing_to_merge(
    paths: tuple[Path, Path, Path],
) -> None:
    source, live, out = paths
    source.unlink()
    out.parent.mkdir()
    out.write_text("{}")
    claude_settings.render("permissions", source, live, out, force=False)
    assert not out.exists()


def test_render_refuses_settings_it_cannot_read(
    paths: tuple[Path, Path, Path],
) -> None:
    source, live, out = paths
    live.write_text("{ not json")
    with pytest.raises(ValueError, match="settings.json"):
        claude_settings.render("permissions", source, live, out, force=False)
    assert not out.exists()


def test_a_hook_another_tool_added_is_kept_after_ours(tmp_path: Path) -> None:
    ours = {"matcher": "Bash", "hooks": [{"type": "command", "command": "ours"}]}
    orca = {"matcher": "*", "hooks": [{"type": "command", "command": "orca"}]}
    source = tmp_path / "settings.hooks.json"
    source.write_text(json.dumps({"hooks": {"PreToolUse": [ours]}}))
    live = tmp_path / "settings.json"
    live.write_text(json.dumps({"hooks": {"PreToolUse": [orca, ours]}}))
    out = tmp_path / "hooks.json"
    claude_settings.render("hooks", source, live, out, force=False)
    assert json.loads(out.read_text()) == {"hooks": {"PreToolUse": [ours, orca]}}
