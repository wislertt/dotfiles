import json
from pathlib import Path

import pytest

from src.python import bakefile
from src.python.core import claude_settings
from tests.unit.conftest import FakeCtx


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


def test_dry_run_renders_nothing(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path, source: Path
) -> None:
    del home, source
    fake_ctx.dry_run = True
    bakebook._render_claude_settings(force=False)
    assert not claude_settings.rendered("permissions").exists()
