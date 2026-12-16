from pathlib import Path

import pytest
import typer
from bake.utils.settings import PlatformType

from src.python import bakefile
from tests.unit.conftest import FakeCtx


def _script(root: Path, name: str, body: str = "true\n", private: bool = False) -> Path:
    folder = (root / "private" if private else root) / "src" / "lib" / "macos"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(body)
    return folder / name


def _ran(fake_ctx: FakeCtx) -> list[str]:
    return [Path(c[1]).name for c in fake_ctx.commands if c[0] == "bash"]


@pytest.fixture(autouse=True)
def on_macos(fake_ctx: FakeCtx) -> None:
    fake_ctx.platform = "macos"


@pytest.fixture
def scripts(fake_repo: Path) -> Path:
    _script(fake_repo, "keyboard.sh")
    _script(fake_repo, "dock.sh")
    _script(fake_repo, "trackpad.sh", private=True)
    return fake_repo


def test_apply_runs_each_settings_script_public_then_private(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, scripts: Path
) -> None:
    del scripts
    bakebook._macos_settings()
    assert _ran(fake_ctx) == ["dock.sh", "keyboard.sh", "trackpad.sh"]


def test_a_script_runs_again_on_the_next_apply(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, scripts: Path
) -> None:
    # enforcement, not run-once: a value the app or the owner reverted is repaired on every Apply
    del scripts
    bakebook._macos_settings()
    fake_ctx.commands.clear()
    bakebook._macos_settings()
    assert _ran(fake_ctx) == ["dock.sh", "keyboard.sh", "trackpad.sh"]


@pytest.mark.parametrize("platform", ["linux", "windows"])
def test_no_settings_script_runs_off_macos(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    scripts: Path,
    platform: PlatformType,
) -> None:
    del scripts
    fake_ctx.platform = platform
    bakebook._macos_settings()
    assert _ran(fake_ctx) == []


def test_files_that_are_not_shell_scripts_are_ignored(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, fake_repo: Path
) -> None:
    _script(fake_repo, "dock.sh")
    _script(fake_repo, "README.md")
    bakebook._macos_settings()
    assert _ran(fake_ctx) == ["dock.sh"]


def test_a_failing_script_stops_apply(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, fake_repo: Path
) -> None:
    dock = _script(fake_repo, "dock.sh")
    fake_ctx.failing.add(f"bash {dock}")
    with pytest.raises(typer.Exit):
        bakebook._macos_settings()


def test_apply_enforces_the_settings_between_the_links_and_the_assert(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    scripts: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del scripts
    order: list[str] = []
    monkeypatch.setattr(
        bakebook, "_render_claude_settings", lambda force: order.append("render")
    )
    monkeypatch.setattr(
        bakebook, "_run_mise_dotfiles_apply", lambda force: order.append("links")
    )
    monkeypatch.setattr(bakebook, "_link_global_skills", lambda: order.append("skills"))
    monkeypatch.setattr(
        bakebook, "_assert_dotfiles_readiness", lambda: order.append("assert")
    )
    bakebook._apply()
    assert order == ["render", "links", "skills", "assert"]
    assert _ran(fake_ctx) == ["dock.sh", "keyboard.sh", "trackpad.sh"]
