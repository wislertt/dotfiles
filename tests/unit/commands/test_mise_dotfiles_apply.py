import os
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path

import pytest
from bake.ui.run import run as bake_run

from src.python import bakefile
from tests.unit.conftest import FakeCtx


def test_public_clone_applies_without_the_private_environment(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, fake_repo: Path
) -> None:
    del fake_repo
    bakebook._run_mise_dotfiles_apply()
    assert fake_ctx.commands == [["mise", "dotfiles", "apply"]]


def test_private_companion_adds_the_private_environment(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, fake_repo: Path
) -> None:
    (fake_repo / "private" / "src").mkdir(parents=True)
    bakebook._run_mise_dotfiles_apply()
    assert fake_ctx.commands == [["mise", "-E", "private", "dotfiles", "apply"]]


@pytest.mark.parametrize("flag", ["--force", "-f", "--yes", "-y"])
def test_apply_never_forces_or_skips_confirmation_unless_asked(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, fake_repo: Path, flag: str
) -> None:
    (fake_repo / "private" / "src").mkdir(parents=True)
    bakebook._run_mise_dotfiles_apply()
    assert all(flag not in cmd for cmd in fake_ctx.commands)


def test_forced_apply_overwrites_without_a_prompt_bake_cannot_answer(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, fake_repo: Path
) -> None:
    del fake_repo
    bakebook._run_mise_dotfiles_apply(force=True)
    assert fake_ctx.commands == [["mise", "dotfiles", "apply", "--force", "--yes"]]


def test_failed_mise_apply_exits_nonzero(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, fake_repo: Path
) -> None:
    del fake_repo
    fake_ctx.returncode = 1
    with pytest.raises(SystemExit) as exc:
        bakebook._run_mise_dotfiles_apply()
    assert exc.value.code == 1


def test_failed_apply_names_the_files_mise_refused(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    fake_repo: Path,
    failed_with: Callable[[str], AbstractContextManager[None]],
) -> None:
    (fake_repo / "private" / "src").mkdir(parents=True)
    cmd = "mise -E private dotfiles apply"
    fake_ctx.failing.add(cmd)
    fake_ctx.stderr[cmd] = (
        "files: refusing to overwrite existing files (use --force): "
        "~/.config/gh/config.yml\n"
    )
    with failed_with(r"\.config/gh/config\.yml"):
        bakebook._run_mise_dotfiles_apply()


@pytest.mark.parametrize(
    "skipped_line",
    [
        "mise files: skipped",
        "mise login items: skipped",
        "mise files: skipped (not confirmed)",
    ],
)
def test_apply_that_mise_skipped_exits_nonzero(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    fake_repo: Path,
    failed_with: Callable[[str], AbstractContextManager[None]],
    skipped_line: str,
) -> None:
    del fake_repo
    fake_ctx.stderr["mise dotfiles apply"] = (
        f"files: apply ~/.config, ~? [y/N]\n{skipped_line}\n"
    )
    with failed_with("Apply incomplete"):
        bakebook._run_mise_dotfiles_apply()


def test_applied_path_named_skipped_is_not_a_skip(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    fake_repo: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    del fake_repo
    applied = "mise files: applied ~/.config/mise files: skipped, ~/skipped"
    fake_ctx.stderr["mise dotfiles apply"] = f"{applied}\n"
    bakebook._run_mise_dotfiles_apply()
    assert applied in capsys.readouterr().out


def test_successful_apply_shows_what_mise_did(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    fake_repo: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    del fake_repo
    fake_ctx.stderr["mise dotfiles apply"] = "mise files: applied ~/.config, ~\n"
    bakebook._run_mise_dotfiles_apply()
    assert "mise files: applied ~/.config, ~" in capsys.readouterr().out


def test_mise_gets_no_terminal_to_ask_on_through_the_real_bake_runner(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    fake_repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # stands in for mise: on a terminal it asks, gets no answer and links nothing
    stand_in = fake_repo / "stand-in" / "mise"
    stand_in.parent.mkdir()
    stand_in.write_text(
        "#!/bin/sh\n"
        'if [ -t 1 ] || [ -t 2 ]; then echo "mise files: skipped" >&2; exit 0; fi\n'
        'touch "$APPLIED"\n'
    )
    stand_in.chmod(0o755)
    applied = fake_repo / "applied"
    monkeypatch.setenv("PATH", f"{stand_in.parent}:{os.environ['PATH']}")
    monkeypatch.setenv("APPLIED", str(applied))
    monkeypatch.setattr(fake_ctx, "run", bake_run)

    bakebook._run_mise_dotfiles_apply()

    assert applied.exists()
