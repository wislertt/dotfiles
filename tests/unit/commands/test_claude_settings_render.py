import json
from collections.abc import Callable
from pathlib import Path

import pytest

from src.python import bakefile
from src.python.core import claude_settings, repo
from src.python.core.skills import OwnSkill
from tests.unit.conftest import FakeCtx

DROPPED = ".agents/skills/dropped"


@pytest.fixture
def home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    return home


@pytest.fixture
def source(fake_repo: Path) -> Path:
    path = (
        fake_repo
        / "private"
        / "src"
        / "merge"
        / ".claude"
        / "settings.permissions.json"
    )
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"permissions": {"allow": ["Bash(git status)"]}}))
    return path


@pytest.mark.parametrize(
    ("force", "allow"),
    [(False, ["Bash(git status)", "Bash(ls)"]), (True, ["Bash(git status)"])],
)
def test_apply_combines_permissions_unless_forced(
    bakebook: bakefile.MyBakebook,
    home: Path,
    source: Path,
    force: bool,
    allow: list[str],
) -> None:
    del source
    (home / ".claude" / "settings.json").write_text(
        json.dumps({"permissions": {"allow": ["Bash(ls)"]}})
    )
    bakebook._render_claude_settings(force=force)
    rendered = json.loads(claude_settings.rendered("permissions").read_text())
    assert rendered["permissions"]["allow"] == allow


def test_apply_stops_on_claude_settings_it_cannot_read(
    bakebook: bakefile.MyBakebook, home: Path, source: Path
) -> None:
    del source
    (home / ".claude" / "settings.json").write_text("{ not json")
    with pytest.raises(SystemExit) as exc:
        bakebook._render_claude_settings(force=False)
    assert exc.value.code == 1


def _snapshot(root: Path) -> dict[str, tuple[int, str | bytes | None]]:
    """Every path under root with its mtime and its link target or content."""
    return {
        str(path.relative_to(root)): (
            path.lstat().st_mtime_ns,
            str(path.readlink())
            if path.is_symlink()
            else path.read_bytes()
            if path.is_file()
            else None,
        )
        for path in root.rglob("*")
    }


@pytest.fixture
def pending_apply(home: Path, source: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A machine where Apply has settings to render, a skill to link and a dropped one's link to remove."""
    del source
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    own = repo.ROOT / "private/src/skills/tdd"
    own.mkdir(parents=True)
    (own / "SKILL.md").write_text("tdd")
    (home / ".agents/skills").mkdir(parents=True)
    (home / DROPPED).symlink_to("../gone")
    for getter, found in (
        ("_get_global_skills", set()),
        ("_get_tool_skills", set()),
        ("_get_own_skills", {OwnSkill("tdd")}),
        ("_get_user_level_skills", None),
        ("_roles", frozenset()),
        ("_unresolved_secret_failures", []),
        ("_bakelib_assert_failures", []),
    ):
        monkeypatch.setattr(
            bakefile.MyBakebook, getter, lambda _self, found=found: found
        )
    return home


def test_apply_makes_the_pending_changes(
    bakebook: bakefile.MyBakebook, pending_apply: Path
) -> None:
    bakebook._apply()
    assert claude_settings.rendered("permissions").is_file()
    assert (pending_apply / ".agents/skills/tdd/SKILL.md").read_text() == "tdd"
    assert not (pending_apply / DROPPED).is_symlink()


def test_a_dry_run_of_apply_writes_nothing_and_names_the_steps_it_leaves_out(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    pending_apply: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    del pending_apply
    fake_ctx.dry_run = True
    before = _snapshot(tmp_path)
    # the Assert names the skill that is not linked yet
    with pytest.raises(SystemExit):
        bakebook._apply()
    assert _snapshot(tmp_path) == before
    assert fake_ctx.dry_commands == fake_ctx.commands
    err = " ".join(capsys.readouterr().err.split())
    assert "Would render Claude Code permissions" in err
    assert (
        "Not covered by this dry run: skill links. The Assert below names some of what is missing."
        in err
    )


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (
            lambda source: None,
            "Claude Code permissions: rendered file is up to date; mise may still change settings.json",
        ),
        (
            lambda source: source.unlink(),
            "Would remove the rendered Claude Code permissions",
        ),
        (
            lambda source: source.write_text(
                json.dumps({"permissions": {"allow": ["Bash(git diff)"]}})
            ),
            "Would render Claude Code permissions",
        ),
    ],
)
def test_a_dry_run_compares_with_the_last_render(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    home: Path,
    source: Path,
    capsys: pytest.CaptureFixture[str],
    change: Callable[[Path], None],
    said: str,
) -> None:
    bakebook._render_claude_settings(force=False)
    change(source)
    fake_ctx.dry_run = True
    before = _snapshot(home)
    bakebook._render_claude_settings(force=False)
    assert _snapshot(home) == before
    assert said in " ".join(capsys.readouterr().err.split())


@pytest.mark.parametrize(
    ("force", "said"),
    [
        (False, "Claude Code permissions: rendered file is up to date"),
        (True, "Would render Claude Code permissions"),
    ],
)
def test_a_forced_dry_run_says_it_would_drop_an_entry_added_to_the_live_settings(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    home: Path,
    source: Path,
    capsys: pytest.CaptureFixture[str],
    force: bool,
    said: str,
) -> None:
    del source
    (home / ".claude" / "settings.json").write_text(
        json.dumps({"permissions": {"allow": ["Bash(ls)"]}})
    )
    bakebook._render_claude_settings(force=False)
    fake_ctx.dry_run = True
    bakebook._render_claude_settings(force=force)
    assert said in " ".join(capsys.readouterr().err.split())
