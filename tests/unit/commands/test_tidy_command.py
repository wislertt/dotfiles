import json
import os
import re
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import typer
from bake import Context, Skip, Warn
from bake.cli.common.obj import BakefileObject
from typer.core import TyperCommand

from src.python import bakefile
from src.python.commands import tidy
from src.python.core import tidy as tidy_core
from src.python.core.skills import OwnSkill, Skill, ToolSkill
from tests.unit.conftest import FakeCtx

MISE_INSTALLS = "mise ls --installed --json"


class Machine:
    """A temp home, PATH and set of installed managers standing in for the real machine."""

    def __init__(
        self, root: Path, home: Path, ctx: FakeCtx, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        self.root = root
        self.home = home
        self.ctx = ctx
        self.monkeypatch = monkeypatch
        self.managers: set[str] = set()
        ctx.stdout[MISE_INSTALLS] = "{}"
        self.shims: set[str] = set()
        self.outcomes: dict[str, object] = {}
        self.path: list[Path] = []
        self.applications = home / "Applications-root"
        self.applications.mkdir()
        monkeypatch.setattr(tidy, "APPLICATIONS", self.applications)
        monkeypatch.setattr(tidy, "IS_MACOS", False)
        self.system_go = home / "usr-local-go"
        monkeypatch.setattr(tidy_core, "SYSTEM_LEFTOVERS", (self.system_go,))
        monkeypatch.setattr(tidy.shutil, "which", self.which)
        monkeypatch.setattr(tidy, "SYSTEM_BIN_DIRS", (str(home / "usr-bin"),))
        monkeypatch.delenv("XDG_STATE_HOME", raising=False)
        self.declare_skills()
        monkeypatch.setattr(bakefile.MyBakebook, "_get_own_skills", lambda _: set())
        monkeypatch.setattr(
            bakefile.MyBakebook, "_get_user_level_skills", lambda _: None
        )
        self.set_path()

    def which(self, name: str) -> str | None:
        if name in self.shims:
            return f"/fake/mise/shims/{name}"
        return f"/fake/{name}" if name in self.managers else None

    def inactive_shim(self, name: str) -> None:
        """A mise shim on PATH of a tool no mise config names, so running it fails."""
        self.managers.add("mise")
        self.shims.add(name)
        self.ctx.failing.add(f"mise which {name}")
        self.ctx.stderr[f"mise which {name}"] = (
            f"mise ERROR {name} is a mise bin however it is not currently active."
            " Use `mise use` to activate it in this directory.\n"
        )

    def broken_shim(self, name: str) -> None:
        """A mise shim on PATH that mise cannot answer for, because it cannot read its config."""
        self.inactive_shim(name)
        self.ctx.stderr[f"mise which {name}"] = "  × Invalid TOML in config file\n"

    def declare_skills(self, *names: str) -> None:
        declared = {Skill(f"owner/skills/skills/{name}#^1.0.0") for name in names}
        self.monkeypatch.setattr(
            bakefile.MyBakebook, "_get_global_skills", lambda _: declared
        )

    def declare_tool_skills(self, *names: str) -> None:
        declared = {ToolSkill(name, owner="Orca") for name in names}
        self.monkeypatch.setattr(
            bakefile.MyBakebook, "_get_tool_skills", lambda _: declared
        )

    def skill_folder(self, name: str, where: str = ".agents/skills") -> Path:
        folder = self.home / where / name
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("---\nname: x\n---\n")
        return folder

    def claude_link(self, name: str, to: str | None = None) -> Path:
        link = self.home / ".claude/skills" / name
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(f"../../.agents/skills/{to or name}")
        return link

    def set_path(self, *dirs: Path) -> None:
        self.path = list(dirs)
        self.monkeypatch.setenv("PATH", ":".join(str(d) for d in dirs))

    def output(self, cmd: str, stdout: str) -> None:
        self.managers.add(cmd.split()[0])
        self.ctx.stdout[cmd] = stdout

    def brewfile(
        self,
        text: str,
        private: bool = False,
        casks: str = "",
        formulae: str = "",
        name: str = "Brewfile",
    ) -> None:
        """A Brewfile and what Homebrew's cleanup listing (exit 1 when non-empty) says against it."""
        base = self.root / "private" if private or name != "Brewfile" else self.root
        path = base / "src" / "lib" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        listing = "".join(
            f"Would uninstall {heading}:\n" + "".join(f"{n}\n" for n in names.split())
            for heading, names in (("casks", casks), ("formulae", formulae))
            if names
        )
        cmd = f"brew bundle cleanup --file {path}"
        self.output(cmd, listing + "Would untap:\nsome/tap\n")
        self.ctx.failing.add(cmd)

    def keep(self, text: str, private: bool = False, name: str = "keep.toml") -> None:
        base = self.root / "private" if private or name != "keep.toml" else self.root
        path = base / "src" / "lib" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def is_listed_as(self, role: str) -> None:
        """This machine's serial, mapped to the role in the private machine list."""
        path = self.root / "private" / "src" / "lib" / "machines.toml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f'"SERIAL0001" = {{ name = "work-mac", roles = ["{role}"] }}\n')
        self.output(
            "ioreg -rd1 -c IOPlatformExpertDevice",
            '    "IOPlatformSerialNumber" = "SERIAL0001"\n',
        )

    def ran(self) -> list[list[str]]:
        dry = self.ctx.dry_commands
        return [c for c in self.ctx.commands if c not in dry]


def _exe(directory: Path, name: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / name).write_text("")
    (directory / name).chmod(0o755)
    return directory


@pytest.fixture
def machine(
    fake_repo: Path,
    fake_ctx: FakeCtx,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Machine:
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    return Machine(fake_repo, home, fake_ctx, monkeypatch)


Run = Callable[..., tuple[list[str], int]]

STRAYS = ("packages", "leftovers", "apps", "github-keys", "skills")
CACHES = (
    "uv",
    "docker-build",
    "homebrew",
    "npm",
    "mise",
    "trivy",
    "pre-commit",
    "languages",
)


@pytest.fixture
def run(bakebook: bakefile.MyBakebook, machine: Machine) -> Run:
    """Runs the named steps of tidy (every Stray step by default) in plan order; returns the printed lines and the exit code."""

    def _run(*names: str, check: bool = False) -> tuple[list[str], int]:
        steps = bakebook.tidy(check=check, plan=True)
        machine.outcomes = {}
        code = 0
        with patch.object(tidy, "console") as console:
            for name in (n for batch in steps.run_order() for n in batch):
                if name not in (names or STRAYS):
                    continue
                try:
                    machine.outcomes[name] = steps[name].run()
                except (SystemExit, typer.Exit, tidy_core.Unread) as failed:
                    machine.outcomes[name] = failed
                    code = 1
        # status lines carry their level, as the console's icon would show it
        marks = {
            "text": "",
            "success": "ok: ",
            "info": "info: ",
            "warning": "warn: ",
            "error": "error: ",
        }
        return [f"{marks[c[0]]}{c.args[0]}" for c in console.method_calls], code

    return _run


def _strays(lines: list[str]) -> list[list[str]]:
    """The indented lines of the check report, split into the key and any command."""
    return [
        re.split(r"\s{2,}", line.strip()) for line in lines if line.startswith("  ")
    ]


def _listed(lines: list[str]) -> list[str]:
    return [stray[0] for stray in _strays(lines)]


def _by_hand(lines: list[str]) -> dict[str, str]:
    """The command named for each Stray Tidy only names."""
    return {key: cmd for key, *rest in _strays(lines) for cmd in rest}


def test_a_clean_machine_passes_the_check(machine: Machine, run: Run) -> None:
    del machine
    lines, code = run(check=True)
    assert (lines, code) == ([], 0)


def test_a_homebrew_leaf_not_in_a_brewfile_is_a_stray(
    machine: Machine, run: Run
) -> None:
    # libidn2 is a dependency of wget, so not a leaf
    machine.brewfile('brew "mise"\n', formulae="libidn2 wget")
    machine.output("brew leaves", "mise\nwget\n")
    lines, code = run(check=True)
    assert _listed(lines) == ["brew:wget"]
    assert code == 1
    assert not [c for c in machine.ran() if "uninstall" in c]


@pytest.fixture
def brew(machine: Machine) -> Machine:
    machine.brewfile('brew "mise"\ncask "zed"\n', casks="firefox", formulae="wget")
    machine.output("brew leaves", "mise\nwget\n")
    return machine


def test_casks_not_in_a_brewfile_are_strays(brew: Machine, run: Run) -> None:
    lines, _ = run(check=True)
    assert _listed(lines) == ["brew:wget", "cask:firefox"]


def test_a_cask_in_the_private_brewfile_is_declared(brew: Machine, run: Run) -> None:
    brew.brewfile('cask "firefox"\n', private=True, casks="zed", formulae="wget")
    lines, _ = run(check=True)
    assert _listed(lines) == ["brew:wget"]


def test_a_cask_in_this_machines_role_brewfile_is_declared(
    brew: Machine, run: Run
) -> None:
    brew.brewfile(
        'cask "firefox"\n', name="Brewfile.work", casks="zed", formulae="wget"
    )
    brew.is_listed_as("work")
    lines, _ = run(check=True)
    assert _listed(lines) == ["brew:wget"]


def test_a_role_brewfile_counts_for_nothing_on_another_machine(
    brew: Machine, run: Run
) -> None:
    brew.brewfile(
        'cask "firefox"\n', name="Brewfile.work", casks="zed", formulae="wget"
    )
    brew.is_listed_as("studio")
    lines, _ = run(check=True)
    assert _listed(lines) == ["brew:wget", "cask:firefox"]


def test_a_formula_a_declared_app_needs_is_not_a_stray(
    machine: Machine, run: Run
) -> None:
    # Homebrew's cleanup listing keeps a declared cask's formula dependencies
    machine.brewfile('cask "zed"\n', formulae="wget")
    machine.output("brew leaves", "wget\ngit-lfs\n")
    lines, _ = run(check=True)
    assert _listed(lines) == ["brew:wget"]


def test_tidy_removes_every_stray_without_asking_then_autoremoves(
    brew: Machine, run: Run
) -> None:
    lines, code = run()
    assert code == 0
    assert "ok: Removed cask:firefox" in lines
    assert brew.ran()[-3:] == [
        ["brew", "uninstall", "wget"],
        ["brew", "uninstall", "--cask", "firefox"],
        ["brew", "autoremove"],
    ]


def test_no_autoremove_when_nothing_was_uninstalled(brew: Machine, run: Run) -> None:
    brew.keep('"brew:wget" = "x"\n"cask:firefox" = "x"\n')
    run()
    assert ["brew", "autoremove"] not in brew.ran()


@pytest.fixture
def managers(machine: Machine) -> Machine:
    machine.output(
        "uv tool list", "ruff v0.6.0\n- ruff\nspecify-cli v0.0.1\n- specify\n"
    )
    machine.output("cargo install --list", "typos-cli v1.37.0:\n    typos\n")
    machine.output(
        "npm ls -g --depth=0 --json",
        '{"dependencies": {"npm": {}, "corepack": {}, "typescript": {}}}',
    )
    machine.output("pnpm ls -g --json", '[{"dependencies": {"tsx": {}}}]')
    return machine


def test_tools_installed_outside_mise_are_strays(managers: Machine, run: Run) -> None:
    lines, _ = run(check=True)
    assert _listed(lines) == [
        "uv:ruff",
        "uv:specify-cli",
        "cargo:typos-cli",
        "npm:typescript",
        "pnpm:tsx",
    ]


def test_each_is_removed_with_the_manager_that_owns_it(
    managers: Machine, run: Run
) -> None:
    run()
    assert managers.ran()[-5:] == [
        ["uv", "tool", "uninstall", "ruff"],
        ["uv", "tool", "uninstall", "specify-cli"],
        ["cargo", "uninstall", "typos-cli"],
        ["npm", "uninstall", "-g", "typescript"],
        ["pnpm", "remove", "-g", "tsx"],
    ]


def test_a_failed_removal_is_reported_the_rest_still_go_and_tidy_fails(
    managers: Machine, run: Run
) -> None:
    managers.ctx.failing.add("cargo uninstall typos-cli")
    _, code = run()
    assert code == 1
    assert ["pnpm", "remove", "-g", "tsx"] in managers.ran()


def test_a_manager_with_nothing_installed_or_missing_reports_nothing(
    machine: Machine, run: Run
) -> None:
    machine.output("uv tool list", "No tools installed\n")
    lines, code = run(check=True)
    assert (lines, code) == ([], 0)


LISTINGS = {
    "uv tool list": "uv tools",
    "cargo install --list": "cargo crates",
    "npm ls -g --depth=0 --json": "npm globals",
    "pnpm ls -g --json": "pnpm globals",
}


@pytest.mark.parametrize("trouble", ["failing", "not_starting", "hanging"])
@pytest.mark.parametrize("listing", LISTINGS)
def test_a_listing_that_cannot_be_read_fails_the_step_and_removes_nothing(
    managers: Machine, run: Run, listing: str, trouble: str
) -> None:
    getattr(managers.ctx, trouble).add(listing)
    lines, code = run("packages")
    assert code == 1
    assert next(line for line in lines if line.startswith("error: ")).startswith(
        f"error: {LISTINGS[listing]}: could not be read (`{listing}`"
    )
    assert not [c for c in managers.ran() if "uninstall" in c or "remove" in c]


def test_the_check_still_lists_the_rest_when_one_listing_cannot_be_read(
    managers: Machine, run: Run
) -> None:
    managers.ctx.not_starting.add("uv tool list")
    lines, code = run("packages", check=True)
    assert _listed(lines) == ["cargo:typos-cli", "npm:typescript", "pnpm:tsx"]
    assert "error: uv tools: could not be read" in "\n".join(lines)
    assert code == 1


def test_a_homebrew_cleanup_that_fails_without_a_listing_fails_the_step(
    brew: Machine, managers: Machine, run: Run
) -> None:
    cmd = f"brew bundle cleanup --file {brew.root / 'src/lib/Brewfile'}"
    brew.output(cmd, "Error: No such file\n")
    lines, code = run("packages")
    assert "error: Homebrew: could not be read" in "\n".join(lines)
    assert code == 1
    assert not [c for c in managers.ran() if "uninstall" in c]


def test_a_homebrew_leaves_listing_that_fails_fails_the_step(
    brew: Machine, run: Run
) -> None:
    brew.ctx.failing.add("brew leaves")
    _, code = run("packages")
    assert code == 1
    assert not [c for c in brew.ran() if "uninstall" in c]


def test_an_uninstall_that_cannot_start_does_not_stop_the_others(
    managers: Machine, run: Run
) -> None:
    managers.ctx.not_starting.add("cargo uninstall typos-cli")
    lines, code = run("packages")
    assert "warn: Could not remove cargo:typos-cli" in lines
    assert ["pnpm", "remove", "-g", "tsx"] in managers.ran()
    assert code == 1


def test_an_inactive_shim_is_run_through_mise_or_counts_as_not_installed(
    managers: Machine, run: Run
) -> None:
    for tool in ("uv", "pnpm"):
        managers.inactive_shim(tool)
    managers.output("mise ls --installed --json uv", '[{"version": "0.14.0"}]')
    managers.output("mise x uv@0.14.0 -- uv tool list", "ruff v0.6.0\n- ruff\n")
    lines, code = run("packages")
    assert code == 0
    assert "info: pnpm globals: skipped, pnpm is not active in mise" in lines
    assert [
        "mise",
        "x",
        "uv@0.14.0",
        "--",
        "uv",
        "tool",
        "uninstall",
        "ruff",
    ] in managers.ran()
    assert ["pnpm", "ls", "-g", "--json"] not in managers.ran()


def test_the_check_names_a_tool_whose_shim_is_inactive_and_does_not_fail(
    machine: Machine, run: Run
) -> None:
    machine.output("npm ls -g --depth=0 --json", "{}")
    machine.inactive_shim("pnpm")
    assert run("packages", check=True) == (
        ["info: pnpm globals: skipped, pnpm is not active in mise"],
        0,
    )


def test_a_step_whose_only_tool_has_an_inactive_shim_is_a_skip(
    machine: Machine, run: Run
) -> None:
    machine.inactive_shim("gh")
    run("github-keys", check=True)
    assert machine.outcomes["github-keys"] == Skip("gh is not active in mise")


def test_a_shim_mise_cannot_answer_for_fails_the_step_and_removes_nothing(
    managers: Machine, run: Run
) -> None:
    managers.broken_shim("pnpm")
    lines, code = run("packages")
    assert (
        "error: pnpm globals: could not be read (`mise which pnpm` exited 1)" in lines
    )
    assert code == 1
    assert not [c for c in managers.ran() if "uninstall" in c]


def test_a_tool_mise_cannot_place_leaves_the_other_sources_listed(
    managers: Machine, run: Run
) -> None:
    listing = "mise ls --installed --json uv"
    managers.inactive_shim("uv")
    managers.ctx.failing.add(listing)
    lines, code = run("packages", check=True)
    assert _listed(lines) == ["cargo:typos-cli", "npm:typescript", "pnpm:tsx"]
    assert f"error: uv tools: could not be read (`{listing}` exited 1)" in lines
    assert code == 1


STRAY_STEPS_WITHOUT_TOOLS = ("packages", "leftovers", "skills")


def _declare_private(machine: Machine) -> None:
    (machine.root / ".gitmodules").write_text(
        '[submodule "private"]\n\tpath = private\n\turl = https://example.com/x.git\n'
    )


@pytest.mark.parametrize("check", [False, True])
@pytest.mark.parametrize("step", STRAY_STEPS_WITHOUT_TOOLS)
def test_a_private_submodule_that_is_not_checked_out_fails_the_step(
    brew: Machine, run: Run, step: str, check: bool
) -> None:
    (brew.home / ".pyenv").mkdir()
    brew.claude_link("gone")
    _declare_private(brew)
    lines, code = run(step, check=check)
    assert code == 1
    assert "private/ is not checked out" in lines[0]
    assert not [c for c in brew.ran() if "uninstall" in c or c[0] == "rm"]


def test_a_checked_out_private_submodule_is_fine(brew: Machine, run: Run) -> None:
    _declare_private(brew)
    (brew.root / "private").mkdir()
    (brew.root / "private/.git").write_text("gitdir: x\n")
    _, code = run("packages")
    assert code == 0


def test_an_unknown_machine_id_fails_the_step_when_machines_are_listed(
    brew: Machine, run: Run
) -> None:
    brew.is_listed_as("work")
    brew.output("ioreg -rd1 -c IOPlatformExpertDevice", "")
    lines, code = run("packages")
    assert code == 1
    assert "machine ID" in lines[0]
    assert not [c for c in brew.ran() if "uninstall" in c]


def test_a_dead_link_in_a_path_directory_is_removed(machine: Machine, run: Run) -> None:
    bin_dir = machine.home / ".local" / "bin"
    bin_dir.mkdir(parents=True)
    (bin_dir / "specify").symlink_to(machine.home / "gone")
    (bin_dir / "live").symlink_to(_exe(machine.home / "tools", "live") / "live")
    machine.set_path(bin_dir)
    lines, _ = run(check=True)
    assert _listed(lines) == ["dead-link:~/.local/bin/specify"]
    run()
    assert machine.ran()[-1] == ["rm", str(bin_dir / "specify")]


@pytest.mark.parametrize("target", ["/Volumes/Gone/tool", "/mnt/gone/tool", "loop"])
def test_a_link_not_proven_dead_is_left_alone(
    machine: Machine, run: Run, target: str
) -> None:
    bin_dir = machine.home / "bin"
    bin_dir.mkdir()
    (bin_dir / "loop").symlink_to(target)
    machine.set_path(bin_dir)
    assert run("leftovers", check=True) == ([], 0)


def test_a_link_that_ends_on_an_unmounted_volume_through_another_is_left_alone(
    machine: Machine, run: Run
) -> None:
    (machine.home / "middle").symlink_to("/Volumes/Gone/tool")
    bin_dir = machine.home / "bin"
    bin_dir.mkdir()
    (bin_dir / "tool").symlink_to(machine.home / "middle")
    machine.set_path(bin_dir)
    assert run("leftovers", check=True) == ([], 0)


def test_a_link_whose_target_cannot_be_reached_is_left_alone(
    machine: Machine, run: Run
) -> None:
    locked = machine.home / "locked"
    _exe(locked, "tool")
    bin_dir = machine.home / "bin"
    bin_dir.mkdir()
    (bin_dir / "tool").symlink_to(locked / "tool")
    machine.set_path(bin_dir)
    locked.chmod(0o000)
    try:
        assert run("leftovers", check=True) == ([], 0)
    finally:
        locked.chmod(0o755)


@pytest.mark.parametrize("linked", [False, True])
@pytest.mark.parametrize(
    "folder", ["project/bin", "project/packages/app/bin", "chat/.venv/bin", "env/bin"]
)
def test_a_dead_link_inside_a_project_is_left_alone(
    machine: Machine, run: Run, folder: str, linked: bool
) -> None:
    (machine.home / "project/.git").mkdir(parents=True)
    bin_dir = machine.home / folder
    bin_dir.mkdir(parents=True)
    if not folder.startswith("project"):
        (bin_dir.parent / "pyvenv.cfg").write_text("home = /usr/bin\n")
    (bin_dir / "tool").symlink_to(machine.home / "gone")
    if linked:
        (machine.home / "linked").symlink_to(bin_dir)
        bin_dir = machine.home / "linked"
    machine.set_path(bin_dir)
    assert run("leftovers", check=True) == ([], 0)


def test_a_dead_link_in_homebrews_own_checkout_is_removed(
    machine: Machine, run: Run
) -> None:
    prefix = machine.home / "homebrew"
    (prefix / ".git").mkdir(parents=True)
    bin_dir = _exe(prefix / "bin", "brew")
    (bin_dir / "old").symlink_to(machine.home / "gone")
    machine.set_path(bin_dir)
    lines, _ = run("leftovers", check=True)
    assert _listed(lines) == ["dead-link:~/homebrew/bin/old"]


def test_a_dead_link_in_a_directory_needing_an_administrator_is_only_named(
    machine: Machine, run: Run
) -> None:
    system = machine.home / "system-bin"
    system.mkdir()
    (system / "old").symlink_to(machine.home / "gone")
    system.chmod(0o555)
    machine.set_path(system)
    try:
        lines, _ = run(check=True)
        run()
    finally:
        system.chmod(0o755)
    assert _by_hand(lines) == {
        "dead-link:~/system-bin/old": f"sudo rm {system / 'old'}"
    }
    assert not [c for c in machine.ran() if c[0] == "rm"]


def test_a_leftover_folder_in_home_is_made_writable_then_removed(
    machine: Machine, run: Run
) -> None:
    (machine.home / ".pyenv" / "versions").mkdir(parents=True)
    lines, _ = run(check=True)
    assert _listed(lines) == ["leftover:~/.pyenv"]
    run()
    assert machine.ran()[-2:] == [
        ["chmod", "-R", "u+w", str(machine.home / ".pyenv")],
        ["rm", "-rf", str(machine.home / ".pyenv")],
    ]


def test_a_leftover_folder_outside_home_is_only_named(
    machine: Machine, run: Run
) -> None:
    machine.system_go.mkdir()
    lines, _ = run(check=True)
    run()
    assert _by_hand(lines) == {
        f"leftover:{machine.system_go}": f"sudo rm -rf {machine.system_go}"
    }
    assert machine.ran() == []


def test_an_unknown_file_in_the_local_bin_is_only_named(
    machine: Machine, run: Run
) -> None:
    bin_dir = _exe(machine.home / ".local" / "bin", "zcode")
    (bin_dir / "linked").symlink_to(bin_dir / "zcode")
    lines, _ = run(check=True)
    run()
    assert _by_hand(lines) == {"local-bin:zcode": f"rm {bin_dir / 'zcode'}"}
    assert machine.ran() == []


@pytest.fixture
def mac(machine: Machine) -> Machine:
    machine.monkeypatch.setattr(tidy, "IS_MACOS", True)
    for app in ("Zed.app", "Firefox.app", "Notion.app", "Utilities"):
        (machine.applications / app).mkdir()
    machine.brewfile('cask "zed"\n', casks="firefox")
    machine.output(
        "brew info --cask --installed --json=v2",
        '{"casks": [{"token": "zed", "artifacts": [{"app": ["Zed.app"]}]},'
        ' {"token": "firefox", "artifacts": [{"uninstall": []},'
        ' {"app": ["Firefox.app"], "target": "'
        + str(machine.applications / "Firefox.app")
        + '"}]}]}',
    )
    return machine


def test_an_app_no_cask_installed_is_only_named(mac: Machine, run: Run) -> None:
    lines, _ = run(check=True)
    assert _listed(lines) == ["cask:firefox", "app:Notion"]
    run()
    assert _by_hand(lines) == {
        "app:Notion": f"rm -rf {mac.applications / 'Notion.app'}"
    }
    assert not [c for c in mac.ran() if c[0] == "rm"]


def test_a_cask_listing_that_fails_fails_the_step_and_names_no_app(
    mac: Machine, run: Run
) -> None:
    mac.ctx.failing.add("brew info --cask --installed --json=v2")
    lines, code = run("apps", check=True)
    assert (_listed(lines), code) == ([], 1)
    assert lines[0].startswith("error: Apps: could not be read")


def test_a_receipt_pattern_that_matches_nothing_is_no_failure(
    mac: Machine, run: Run
) -> None:
    _pkg_cask(mac, {"pkgutil": "com.vendor"})
    mac.ctx.failing.add("pkgutil --pkgs=com.vendor")
    lines, _ = run("apps", check=True)
    assert "app:Notion" in _listed(lines)


def _pkg_cask(mac: Machine, uninstall: dict[str, object]) -> None:
    mac.output(
        "brew info --cask --installed --json=v2",
        json.dumps(
            {"casks": [{"token": "vendor", "artifacts": [{"uninstall": [uninstall]}]}]}
        ),
    )


def test_an_app_a_cask_installs_from_a_pkg_is_owned_by_the_receipt(
    mac: Machine, run: Run
) -> None:
    for app in ("Docs.app", "Drive.app"):
        (mac.applications / app).mkdir()
    _pkg_cask(mac, {"pkgutil": ["com\\.vendor\\..*"]})
    mac.output(
        "pkgutil --pkgs=com\\.vendor\\..*", "com.vendor.drive\ncom.vendor.docs\n"
    )
    mac.output("pkgutil --files com.vendor.drive", "Drive.app\nDrive.app/Contents\n")
    # a receipt may record the app under another location, as an updater's clone does
    mac.output(
        "pkgutil --files com.vendor.docs", "Docs.app\nDocs.app/Contents/Docs.app\n"
    )
    lines, _ = run(check=True)
    assert [s for s in _listed(lines) if s.startswith("app:")] == [
        "app:Firefox",
        "app:Notion",
        "app:Zed",
    ]


def test_an_app_a_cask_deletes_on_uninstall_is_owned(mac: Machine, run: Run) -> None:
    _pkg_cask(
        mac,
        {
            "pkgutil": "com.vendor",
            "delete": [str(mac.applications / "Notion.app"), "/Library/x"],
        },
    )
    lines, _ = run(check=True)
    assert "app:Notion" not in _listed(lines)
    assert "app:Zed" in _listed(lines)


def test_apps_are_not_looked_at_off_macos(mac: Machine, run: Run) -> None:
    mac.monkeypatch.setattr(tidy, "IS_MACOS", False)
    lines, _ = run(check=True)
    assert "app:Notion" not in _listed(lines)


@pytest.fixture
def jq(machine: Machine, tmp_path: Path) -> dict[str, Path]:
    """jq declared in mise and installed, with a Homebrew copy on PATH."""
    (machine.root / "mise.toml").write_text('[tools]\njq = "latest"\n')
    dirs = {
        "mise": _exe(tmp_path / "mise" / "installs" / "jq", "jq"),
        "brew": _exe(tmp_path / "brew", "jq"),
    }
    machine.output("mise bin-paths jq", f"{dirs['mise']}\n")
    machine.set_path(dirs["mise"], dirs["brew"], dirs["brew"])
    return dirs


def test_a_copy_of_a_declared_mise_tool_is_a_stray_reported_once(
    machine: Machine, jq: dict[str, Path], run: Run
) -> None:
    lines, _ = run(check=True)
    run()
    assert _listed(lines) == [f"duplicate:{jq['brew'] / 'jq'}"]
    assert {c[0] for c in machine.ran()} == {"mise"}


@pytest.mark.parametrize("place", ["mise/shims", "usr-bin"], ids=["shims", "system"])
def test_shims_and_system_directories_are_not_copies(
    machine: Machine, jq: dict[str, Path], run: Run, place: str
) -> None:
    other = _exe(machine.home / place, "jq")
    machine.set_path(jq["mise"], other)
    lines, _ = run(check=True)
    assert lines == []


@pytest.mark.parametrize("name", [".venv", "env", "tools-3.14"])
def test_a_virtualenv_of_any_name_holds_no_copies(
    machine: Machine, jq: dict[str, Path], run: Run, name: str
) -> None:
    venv = machine.home / "project" / name
    other = _exe(venv / "bin", "jq")
    (venv / "pyvenv.cfg").touch()
    machine.set_path(jq["mise"], other, jq["brew"])
    lines, _ = run(check=True)
    assert _listed(lines) == [f"duplicate:{jq['brew'] / 'jq'}"]


def test_a_link_to_a_virtualenvs_bin_folder_holds_no_copies(
    machine: Machine, jq: dict[str, Path], run: Run
) -> None:
    venv = machine.home / "project/env"
    other = _exe(venv / "bin", "jq")
    (venv / "pyvenv.cfg").touch()
    link = machine.home / "tools"
    link.symlink_to(other)
    machine.set_path(jq["mise"], link)
    lines, _ = run(check=True)
    assert lines == []


def test_a_folder_only_named_like_a_virtualenv_holds_copies(
    machine: Machine, jq: dict[str, Path], run: Run
) -> None:
    other = _exe(machine.home / "project/.venv/bin", "jq")
    machine.set_path(jq["mise"], other)
    lines, _ = run(check=True)
    assert _listed(lines) == ["duplicate:~/project/.venv/bin/jq"]


@pytest.fixture
def old_jq(machine: Machine, jq: dict[str, Path], tmp_path: Path) -> Path:
    """An older jq mise still has, beside the active one."""
    old = tmp_path / "mise" / "installs" / "jq-versions" / "1.7.0"
    _exe(old / "bin", "jq")
    installs = {"jq": [{"install_path": str(p)} for p in (old, jq["mise"])]}
    machine.output(MISE_INSTALLS, json.dumps(installs))
    return old


@pytest.mark.parametrize("version", ["1.7.0", "latest"])
def test_an_old_version_mise_installed_is_not_a_copy_and_another_source_is(
    machine: Machine, jq: dict[str, Path], old_jq: Path, run: Run, version: str
) -> None:
    (old_jq.parent / "latest").symlink_to(old_jq.name)
    machine.set_path(old_jq.parent / version / "bin", jq["brew"])
    lines, _ = run(check=True)
    assert _listed(lines) == [f"duplicate:{jq['brew'] / 'jq'}"]


def test_an_old_version_is_not_a_copy_when_mises_data_folder_is_a_link(
    machine: Machine, jq: dict[str, Path], old_jq: Path, tmp_path: Path, run: Run
) -> None:
    (old_jq.parent / "latest").symlink_to(old_jq.name)
    data = tmp_path / "linked-mise"
    data.symlink_to(tmp_path / "mise")
    tool = data / "installs/jq-versions"
    machine.output(
        MISE_INSTALLS, json.dumps({"jq": [{"install_path": str(tool / "1.7.0")}]})
    )
    machine.set_path(jq["mise"], tool / "latest/bin")
    lines, _ = run(check=True)
    assert lines == []


def test_a_copy_from_another_source_added_with_mise_link_is_still_a_stray(
    machine: Machine, jq: dict[str, Path], old_jq: Path, run: Run
) -> None:
    linked = old_jq.parent / "brew"
    linked.symlink_to(jq["brew"])
    machine.output(MISE_INSTALLS, json.dumps({"jq": [{"install_path": str(linked)}]}))
    machine.set_path(jq["mise"], jq["brew"])
    lines, _ = run(check=True)
    assert _listed(lines) == [f"duplicate:{jq['brew'] / 'jq'}"]


@pytest.mark.parametrize(
    "listing",
    [
        "",
        "not json",
        "null",
        "[1]",
        '{"jq": null}',
        '{"jq": [1]}',
        '{"jq": [{"version": "1.7.0"}]}',
        '{"jq": [{"install_path": null}]}',
    ],
)
def test_an_installs_listing_that_makes_no_sense_fails_the_step(
    machine: Machine, jq: dict[str, Path], run: Run, listing: str
) -> None:
    del jq
    machine.output(MISE_INSTALLS, listing)
    lines, code = run("packages", check=True)
    assert len(lines) == 1
    assert lines[0].startswith("error: Copies of mise tools: could not be read (")
    assert code == 1


@pytest.mark.parametrize("listing", ["{}", "[]", '{"jq": []}'])
def test_an_empty_installs_listing_hides_no_copy(
    machine: Machine, jq: dict[str, Path], run: Run, listing: str
) -> None:
    machine.output(MISE_INSTALLS, listing)
    lines, _ = run("packages", check=True)
    assert _listed(lines) == [f"duplicate:{jq['brew'] / 'jq'}"]


def test_a_copy_inside_another_mise_tools_folder_is_a_stray(
    machine: Machine, jq: dict[str, Path], tmp_path: Path, run: Run
) -> None:
    other = tmp_path / "mise" / "installs" / "python" / "3.14"
    machine.output(
        MISE_INSTALLS, json.dumps({"python": [{"install_path": str(other)}]})
    )
    machine.set_path(jq["mise"], _exe(other / "bin", "jq"))
    lines, _ = run(check=True)
    assert _listed(lines) == [f"duplicate:{other / 'bin/jq'}"]


def test_a_mise_that_cannot_list_its_installs_fails_the_step(
    machine: Machine, jq: dict[str, Path], run: Run
) -> None:
    del jq
    machine.ctx.failing.add(MISE_INSTALLS)
    lines, code = run("packages", check=True)
    assert lines == [
        f"error: Copies of mise tools: could not be read (`{MISE_INSTALLS}` exited 1)"
    ]
    assert code == 1


def test_a_declared_tool_mise_has_not_installed_is_not_reported(
    machine: Machine, jq: dict[str, Path], run: Run
) -> None:
    del jq
    machine.output("mise bin-paths jq", "")
    assert run("packages", check=True) == ([], 0)


def test_a_mise_that_cannot_name_a_tools_folders_fails_the_step(
    machine: Machine, managers: Machine, jq: dict[str, Path], run: Run
) -> None:
    del jq
    machine.ctx.failing.add("mise bin-paths jq")
    lines, code = run("packages")
    assert (
        "error: Copies of mise tools: could not be read"
        " (`mise bin-paths jq` exited 1)" in lines
    )
    assert code == 1
    assert not [c for c in managers.ran() if "uninstall" in c]


def test_every_binary_the_tool_ships_is_checked_and_nothing_else(
    machine: Machine, tmp_path: Path, run: Run
) -> None:
    (machine.root / "mise.toml").write_text('[tools]\nuv = "latest"\n')
    own = _exe(_exe(tmp_path / "mise" / "uv", "uv"), "uvx")
    other = _exe(_exe(tmp_path / "brew", "uvx"), "ripgrep")
    (other / "uv").write_text("")  # not executable, so not a copy
    machine.output("mise bin-paths uv", f"{own}\n")
    machine.set_path(own, other)
    lines, _ = run(check=True)
    assert _listed(lines) == [f"duplicate:{other / 'uvx'}"]


def test_a_symlink_to_another_install_is_a_copy(
    machine: Machine, jq: dict[str, Path], tmp_path: Path, run: Run
) -> None:
    linked = tmp_path / "linked"
    linked.mkdir()
    (linked / "jq").symlink_to(jq["brew"] / "jq")
    machine.set_path(jq["mise"], linked)
    lines, _ = run(check=True)
    assert _listed(lines) == [f"duplicate:{linked / 'jq'}"]


@pytest.mark.parametrize(
    "config",
    [
        "mise.toml",
        "mise.private.toml",
        "src/config/mise/config.toml",
        "private/src/config/mise/config.toml",
    ],
)
def test_tools_declared_in_any_mise_config_are_checked(
    machine: Machine, run: Run, config: str
) -> None:
    path = machine.root / config
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('[tools]\n"npm:oxfmt" = "latest"\n')
    machine.output("mise bin-paths npm:oxfmt", "")
    run(check=True)
    assert ["mise", "bin-paths", "npm:oxfmt"] in machine.ran()


def test_strays_on_the_public_and_private_keep_lists_are_skipped(
    managers: Machine, run: Run
) -> None:
    managers.keep('"uv:ruff" = "pinned for an old project"\n')
    managers.keep(
        '"cargo:typos-cli" = "work linter"\n"pnpm:tsx" = "work scripts"\n',
        private=True,
    )
    lines, _ = run(check=True)
    assert _listed(lines) == ["uv:specify-cli", "npm:typescript"]
    run()
    assert not [c for c in managers.ran() if "ruff" in c or "tsx" in c]


@pytest.mark.parametrize(
    ("role", "listed"), [("work", []), ("studio", ["cargo:typos-cli"])]
)
def test_a_role_keep_list_applies_only_on_a_machine_with_that_role(
    machine: Machine, run: Run, role: str, listed: list[str]
) -> None:
    machine.output("cargo install --list", "typos-cli v1.37.0:\n    typos\n")
    machine.keep('"cargo:typos-cli" = "work linter"\n', name="keep.work.toml")
    machine.is_listed_as(role)
    lines, _ = run(check=True)
    assert _listed(lines) == listed


def test_the_check_passes_when_every_stray_is_kept(machine: Machine, run: Run) -> None:
    machine.output("cargo install --list", "typos-cli v1.37.0:\n    typos\n")
    machine.keep('"cargo:typos-cli" = "pre-commit hook"\n')
    assert run(check=True) == ([], 0)


@pytest.mark.parametrize(
    "entry",
    ['"cargo:typos-cli" = ""\n', '"typos-cli" = "no kind"\n', '"cargo:x" = 1\n'],
    ids=["no-reason", "no-kind", "not-text"],
)
def test_a_keep_entry_without_a_kind_or_reason_fails_clearly(
    machine: Machine, run: Run, entry: str
) -> None:
    machine.keep(entry)
    lines, code = run("leftovers", check=True)
    assert lines[0].startswith("error: ")
    assert "keep.toml" in lines[0]
    assert code == 1


def test_a_dead_link_in_a_system_directory_is_not_reported(
    machine: Machine, run: Run
) -> None:
    system = machine.home / "usr-bin"
    system.mkdir()
    (system / "weakpass_edit").symlink_to(machine.home / "gone")
    machine.set_path(system)
    assert run(check=True) == ([], 0)


def _gpg_key(
    id_: int, name: str, key_id: str, expires: str | None
) -> dict[str, object]:
    return {"id": id_, "name": name, "key_id": key_id, "expires_at": expires}


@pytest.fixture
def github(machine: Machine) -> Machine:
    """This machine's signing key and three others on GitHub."""
    machine.output("git config --get user.signingkey", "<a@b.c>\n")
    machine.output(
        "gpg --list-secret-keys --with-colons <a@b.c>",
        "sec:u:255:22:AAAA:1:::u:::scSC:::+::ed25519:::0:\nfpr:::::::::FPR-AAAA:\n",
    )
    keys = [
        _gpg_key(1, "dotfiles: this-mac (aaaaaa)", "AAAA", "2000-01-01T00:00:00+00:00"),
        _gpg_key(2, "dotfiles: old-mac (bbbbbb)", "BBBB", "2000-01-01T00:00:00+00:00"),
        _gpg_key(3, "dotfiles: linux (cccccc)", "CCCC", "2999-01-01T00:00:00+00:00"),
        _gpg_key(4, "old-laptop", "DDDD", None),
    ]
    machine.output("gh api --paginate --slurp user/gpg_keys", json.dumps([keys]))
    return machine


def test_an_expired_signing_key_is_a_stray_and_this_machines_key_is_not(
    github: Machine, run: Run
) -> None:
    lines, _ = run(check=True)
    assert _listed(lines) == [
        "signing-key:dotfiles: old-mac (bbbbbb)",
        "signing-key:old-laptop",
    ]


def test_an_expired_signing_key_is_deleted_with_the_stored_gh_login(
    github: Machine, run: Run
) -> None:
    run()
    deletes = [c for c in github.ran() if "DELETE" in c]
    assert deletes == [
        ["env", "-u", "GITHUB_TOKEN", "-u", "GH_TOKEN"]
        + ["gh", "api", "-X", "DELETE", "user/gpg_keys/2"]
    ]


def test_a_signing_key_that_never_expires_is_only_named(
    github: Machine, run: Run
) -> None:
    lines, _ = run(check=True)
    assert _by_hand(lines) == {
        "signing-key:old-laptop": "gh api -X DELETE user/gpg_keys/4"
    }


KEEP_HINT = '"kind:name" = "reason" in src/lib/keep.toml'


def test_the_check_shows_what_tidy_removes_then_what_needs_you_by_kind(
    managers: Machine, run: Run
) -> None:
    managers.system_go.mkdir()
    lines, code = run(check=True)
    assert code == 1
    assert lines == [
        "Removed by `bake tidy` (5)",
        "  uv:ruff",
        "  uv:specify-cli",
        "  cargo:typos-cli",
        "  npm:typescript",
        "  pnpm:tsx",
        f"Needs you (1): run the command, or keep it with {KEEP_HINT}",
        "",
        "leftover (1): outside home, so it needs sudo",
        f"  leftover:{managers.system_go}  sudo rm -rf {managers.system_go}",
    ]


def test_tidy_says_what_it_checked_removed_and_left(
    managers: Machine, run: Run
) -> None:
    managers.system_go.mkdir()
    managers.ctx.failing.add("cargo uninstall typos-cli")
    lines, _ = run()
    assert lines == [
        "info: Homebrew: skipped, brew is not installed",
        "ok: Removed uv:ruff",
        "ok: Removed uv:specify-cli",
        "ok: uv tools: clean",
        "warn: Could not remove cargo:typos-cli",
        "info: cargo crates: 1 need you",
        "ok: Removed npm:typescript",
        "ok: npm globals: clean",
        "ok: Removed pnpm:tsx",
        "ok: pnpm globals: clean",
        "info: Copies of mise tools: skipped, mise is not installed",
        "ok: PATH: clean",
        "info: Old tool-manager folders: 1 need you",
        "ok: ~/.local/bin: clean",
        "ok: Skills: clean",
    ]
    assert managers.outcomes["leftovers"] == Warn(
        "1 need you", hint="run `bake tidy --check --no-tiers --include leftovers`"
    )


def test_a_step_with_nothing_to_look_at_is_a_skip(machine: Machine, run: Run) -> None:
    run()
    assert machine.outcomes["apps"] == Skip("macOS only")
    assert machine.outcomes["github-keys"] == Skip("gh is not installed")


def test_the_steps_run_in_order_from_strays_to_the_heavy_one(
    bakebook: bakefile.MyBakebook,
) -> None:
    steps = bakebook.tidy(plan=True)
    order = [(steps[n].tier, n) for batch in steps.run_order() for n in batch]
    assert order == [
        *(("strays", name) for name in (*STRAYS, "by-hand")),
        *(("caches", name) for name in CACHES),
        ("heavy", "mole"),
    ]


@pytest.fixture
def live(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    machine: Machine,
    monkeypatch: pytest.MonkeyPatch,
) -> Callable[..., int]:
    """Runs tidy through bake's own step runner, with only the commands faked; returns the exit code."""
    del machine

    class RunnerCtx(Context):
        def run(self, cmd: Any, **kwargs: Any) -> Any:
            if kwargs.get("dry_run") is None:
                kwargs["dry_run"] = self.dry_run
            return fake_ctx.run(cmd, **kwargs)

    def _run(dry_run: bool = False, **options: Any) -> int:
        obj = BakefileObject(
            chdir=None,
            file_name="bakefile.py",
            bakebook_name="bakebook",
            dry_run=dry_run,
        )
        ctx = RunnerCtx(TyperCommand("tidy"), obj=obj)
        monkeypatch.setattr(bakefile.MyBakebook, "ctx", ctx)
        try:
            bakebook.tidy(**options)
        except typer.Exit as failed:
            return failed.exit_code
        return 0

    return _run


def test_a_plain_run_takes_no_cache_step(
    machine: Machine, live: Callable[..., int]
) -> None:
    machine.managers |= {"uv", "npm", "mo"}
    machine.output("npm ls -g --depth=0 --json", "{}")
    assert live() == 0
    assert ["uv", "tool", "list"] in machine.ran()
    assert not [c for c in machine.ran() if "cache" in c or c[0] == "mo"]


def test_a_failed_step_does_not_stop_the_others_and_the_run_fails(
    managers: Machine, live: Callable[..., int]
) -> None:
    managers.ctx.failing |= {"cargo uninstall typos-cli", "uv cache prune"}
    assert live(tier=["strays", "caches"]) == 1
    assert ["pnpm", "remove", "-g", "tsx"] in managers.ran()
    assert ["npm", "cache", "clean", "--force"] in managers.ran()


@pytest.fixture
def ssh(machine: Machine) -> Machine:
    machine.output("gh api --paginate --slurp user/gpg_keys", "[]")
    keys = [{"id": 7, "title": "old-laptop"}, {"id": 9, "title": "work-mac"}]
    machine.output("gh api --paginate --slurp user/keys", json.dumps([keys]))
    return machine


def test_a_dry_run_reads_the_strays_and_only_prints_the_removals(
    ssh: Machine, managers: Machine, live: Callable[..., int]
) -> None:
    del ssh
    assert live(dry_run=True) == 0
    assert ["uv", "tool", "uninstall", "ruff"] in managers.ctx.dry_commands
    assert not [c for c in managers.ran() if "uninstall" in c or "remove" in c]


def test_a_dry_run_of_the_check_lists_the_strays(
    ssh: Machine, live: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    del ssh
    assert live(dry_run=True, check=True) == 1
    printed = capsys.readouterr()
    assert "ssh-key:old-laptop" in printed.out + printed.err
    assert "JSONDecodeError" not in printed.out + printed.err


def test_a_dry_run_says_removed_of_nothing(managers: Machine, run: Run) -> None:
    managers.ctx.dry_run = True
    lines, code = run()
    assert "info: uv tools: would remove 2" in lines
    assert not [line for line in lines if "Removed" in line]
    assert code == 0


@pytest.mark.parametrize(
    ("check", "dry_run", "asks"),
    [(True, False, 0), (False, True, 0), (False, False, 1)],
)
def test_only_a_real_run_asks_for_a_missing_gh_scope(
    machine: Machine, run: Run, check: bool, dry_run: bool, asks: int
) -> None:
    listing = "gh api --paginate --slurp user/gpg_keys"
    machine.output(listing, "")
    machine.ctx.failing.add(listing)
    machine.ctx.stderr[listing] = (
        'gh: This API operation needs the "admin:gpg_key" scope.\n'
    )
    machine.ctx.dry_run = dry_run
    machine.monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    with patch("src.python.core.signing.subprocess.run") as refresh:
        lines, code = run("github-keys", check=check)
    assert refresh.call_count == asks
    assert "error: GitHub signing keys: could not be read" in "\n".join(lines)
    assert code == 1


def test_a_printed_command_keeps_the_brackets_of_a_path(
    mac: Machine, live: Callable[..., int], capsys: pytest.CaptureFixture[str]
) -> None:
    app = mac.applications / "Foo [beta].app"
    app.mkdir()
    live(check=True, no_tiers=True, include=["apps"])
    assert f"rm -rf '{app}'" in capsys.readouterr().out


def test_a_bad_keep_list_fails_the_step_with_its_reason_and_removes_nothing(
    managers: Machine, run: Run
) -> None:
    managers.keep('"uv:ruff" = ""\n')
    lines, code = run("packages")
    assert code == 1
    assert "one-line reason" in lines[0]
    assert not [c for c in managers.ran() if "uninstall" in c]


@pytest.fixture
def cached(machine: Machine) -> Machine:
    """Every cache tool installed, trivy and go only through mise."""
    machine.monkeypatch.setattr(tidy, "IS_MACOS", True)
    machine.managers |= {"uv", "brew", "npm", "pre-commit", "pip", "mo"}
    machine.output("docker info", "")
    machine.output("poetry cache list", "PyPI\n_default_cache\n")
    for tool, version in (("trivy", "0.77.0"), ("go", "1.27.1")):
        machine.output(
            f"mise ls --installed --json {tool}", json.dumps([{"version": version}])
        )
    return machine


POETRY_AND_PIP = [
    "poetry cache clear PyPI --all --no-interaction",
    "poetry cache clear _default_cache --all --no-interaction",
    "pip cache purge",
]
CLEANS = {
    "uv": ["uv cache prune"],
    "docker-build": ["docker builder prune --all --force"],
    "homebrew": ["brew cleanup --prune=all"],
    "npm": ["npm cache clean --force"],
    "mise": ["mise cache clear"],
    "trivy": ["mise x trivy@0.77.0 -- trivy clean --all"],
    "pre-commit": ["pre-commit clean"],
    "languages": [
        *POETRY_AND_PIP,
        "mise x go@1.27.1 -- go clean -cache -modcache",
    ],
    "mole": ["mo clean"],
}
PREVIEWS = {
    "homebrew": ["brew cleanup --prune=all --dry-run"],
    "languages": ["mise x go@1.27.1 -- go clean -n -cache -modcache"],
    "mole": ["mo clean --dry-run"],
}
ONLY_NAMED = {
    **{step: cleans for step, cleans in CLEANS.items() if step not in PREVIEWS},
    "languages": POETRY_AND_PIP,
}
READS = ("docker info", "poetry cache list", "mise ls", "mise which")


def _acted(machine: Machine) -> list[str]:
    """The commands run, without the ones that only read."""
    return [c for c in map(" ".join, machine.ran()) if not c.startswith(READS)]


@pytest.mark.parametrize("step", CLEANS)
def test_a_cache_step_clears_with_the_tools_own_command(
    cached: Machine, run: Run, step: str
) -> None:
    _, code = run(step)
    assert (_acted(cached), code) == (CLEANS[step], 0)


@pytest.mark.parametrize("step", CLEANS)
def test_the_check_of_a_cache_step_shows_its_preview_or_its_command(
    cached: Machine, run: Run, step: str
) -> None:
    lines, code = run(step, check=True)
    assert (_acted(cached), code) == (PREVIEWS.get(step, []), 0)
    assert lines == [f"Would run `{c}`" for c in ONLY_NAMED.get(step, [])]


@pytest.mark.parametrize("step", CLEANS)
def test_a_cache_step_without_its_tool_is_a_skip(
    machine: Machine, run: Run, step: str
) -> None:
    machine.monkeypatch.setattr(tidy, "IS_MACOS", True)
    _, code = run(step)
    assert isinstance(machine.outcomes[step], Skip)
    assert (machine.ran(), code) == ([], 0)


@pytest.mark.parametrize("check", [False, True])
def test_homebrews_cleanup_never_uninstalls_a_formula(
    cached: Machine, run: Run, check: bool
) -> None:
    run("homebrew", check=check)
    assert cached.ctx.envs[-1] == {"HOMEBREW_NO_AUTOREMOVE": "1"}


@pytest.mark.parametrize("check", [False, True])
def test_mole_gets_no_terminal_to_ask_in(
    cached: Machine, run: Run, check: bool
) -> None:
    run("mole", check=check)
    assert cached.ctx.stdins[-1] == subprocess.DEVNULL


def test_moles_help_says_when_it_empties_the_trash(
    bakebook: bakefile.MyBakebook,
) -> None:
    assert "empties the Trash unless Mole's whitelist names ~/.Trash" in (
        bakebook.tidy(plan=True)["mole"].help or ""
    )


def test_inactive_shims_of_pip_and_uv_are_run_through_mise(
    cached: Machine, run: Run
) -> None:
    for tool, package, version in (("pip", "python", "3.15.3"), ("uv", "uv", "0.14.0")):
        cached.inactive_shim(tool)
        cached.output(
            f"mise ls --installed --json {package}",
            json.dumps([{"version": version}]),
        )
    _, code = run("uv", "languages")
    assert code == 0
    assert "mise x uv@0.14.0 -- uv cache prune" in _acted(cached)
    assert "mise x python@3.15.3 -- pip cache purge" in _acted(cached)


def test_an_inactive_shim_is_run_at_its_newest_installed_version(
    cached: Machine, run: Run
) -> None:
    cached.inactive_shim("uv")
    cached.output(
        "mise ls --installed --json uv",
        json.dumps([{"version": "0.13.9"}, {"version": "0.14.0"}]),
    )
    run("uv")
    assert _acted(cached) == ["mise x uv@0.14.0 -- uv cache prune"]


def test_an_active_shim_is_run_as_it_is(cached: Machine, run: Run) -> None:
    cached.shims.add("npm")
    run("npm")
    assert _acted(cached) == CLEANS["npm"]


def test_an_inactive_shim_bake_cannot_place_is_a_skip(
    cached: Machine, run: Run
) -> None:
    cached.inactive_shim("npm")
    run("npm")
    assert cached.outcomes["npm"] == Skip("npm is not active in mise")


def test_a_cache_tool_mise_cannot_answer_for_fails_its_step(
    cached: Machine, run: Run
) -> None:
    cached.broken_shim("npm")
    _, code = run("npm")
    assert (_acted(cached), code) == ([], 1)


def test_docker_that_does_not_answer_fails_the_step(cached: Machine, run: Run) -> None:
    cached.ctx.hanging.add("docker info")
    _, code = run("docker-build")
    assert (_acted(cached), code) == ([], 1)


@pytest.mark.parametrize("trouble", ["failing", "not_starting", "hanging"])
def test_a_poetry_listing_that_cannot_be_read_fails_after_the_other_languages(
    cached: Machine, run: Run, trouble: str
) -> None:
    getattr(cached.ctx, trouble).add("poetry cache list")
    lines, code = run("languages")
    assert (_acted(cached), code) == (CLEANS["languages"][2:], 1)
    assert lines[0].startswith("error: Poetry: could not be read (`poetry cache list`")


PYTHONS = "mise ls --installed --json python"


def test_a_pip_mise_cannot_place_does_not_stop_the_other_languages(
    cached: Machine, run: Run
) -> None:
    cached.inactive_shim("pip")
    cached.ctx.failing.add(PYTHONS)
    lines, code = run("languages")
    assert _acted(cached) == [
        c for c in CLEANS["languages"] if not c.startswith("pip ")
    ]
    assert lines == [f"error: pip: could not be read (`{PYTHONS}` exited 1)"]
    assert code == 1


def test_a_language_tool_that_cannot_start_does_not_stop_the_others(
    cached: Machine, run: Run
) -> None:
    cached.ctx.not_starting.add("pip cache purge")
    _, code = run("languages")
    assert (_acted(cached), code) == (CLEANS["languages"], 1)


def test_docker_not_running_is_a_skip(cached: Machine, run: Run) -> None:
    cached.ctx.failing.add("docker info")
    run("docker-build")
    assert cached.outcomes["docker-build"] == Skip("Docker is not running")


def test_mole_runs_on_macos_only(cached: Machine, run: Run) -> None:
    cached.monkeypatch.setattr(tidy, "IS_MACOS", False)
    run("mole")
    assert cached.outcomes["mole"] == Skip("macOS only")
    assert cached.ran() == []


def test_one_language_that_fails_does_not_stop_the_others(
    cached: Machine, run: Run
) -> None:
    cached.ctx.failing.add("pip cache purge")
    _, code = run("languages")
    assert (_acted(cached), code) == (CLEANS["languages"], 1)


def test_a_missing_language_is_one_line(cached: Machine, run: Run) -> None:
    cached.managers.remove("poetry")
    lines, _ = run("languages")
    assert lines == ["info: Poetry: skipped, poetry is not installed"]


def test_poetry_without_caches_clears_nothing(cached: Machine, run: Run) -> None:
    cached.output("poetry cache list", "No caches found\n")
    run("languages")
    assert _acted(cached) == CLEANS["languages"][2:]


def test_trivy_outside_mise_is_run_as_it_is(cached: Machine, run: Run) -> None:
    cached.output("mise ls --installed --json trivy", "[]")
    cached.managers.add("trivy")
    run("trivy")
    assert _acted(cached) == ["trivy clean --all"]


DAY = 86400
BRANCH_FORMAT = "%(committerdate:unix)%09%(refname:short)"
DOCKER_DF = "docker system df --format {{json .}}"


def _aged(path: Path, days: int) -> None:
    then = time.time() - days * DAY - 60
    os.utime(path, (then, then))


@pytest.fixture
def work(machine: Machine) -> Machine:
    """Two repos under the repos root, one with linked worktrees and branches."""
    _repos(machine, {"me/app/Cargo.toml": "", "me/notes/README.md": ""})
    app, notes = (machine.home / "repos/me" / name for name in ("app", "notes"))
    for folder in (app / ".git", notes / ".git", app / "target"):
        folder.mkdir()
    trees = [machine.home / "trees" / name for name in ("old", "new")]
    for tree, days in zip(trees, (40, 3), strict=True):
        tree.mkdir(parents=True)
        (tree / ".git").write_text("")
        _aged(tree / ".git", days)
    machine.output(
        f"git -C {app} worktree list --porcelain",
        "\n".join(f"worktree {p}\nHEAD abc\n" for p in (app, *trees)),
    )
    now = int(time.time())
    machine.output(
        f"git -C {app} for-each-ref --format={BRANCH_FORMAT} refs/heads",
        f"{now - 90 * DAY - 60}\tmain\n{now - 50 * DAY - 60}\tfix\n{now}\tnew\n",
    )
    return machine


def _scratch_setting(machine: Machine, folder: str) -> None:
    path = machine.root / "private/src/lib/tidy.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'scratch = "{folder}"\n')


def test_by_hand_prints_the_facts_and_passes(work: Machine, run: Run) -> None:
    _scratch_setting(work, "~/scratch")
    scratch = work.home / "scratch"
    (scratch / "cleaning").mkdir(parents=True)
    _aged(scratch / "cleaning", 12)
    (scratch / "a-file").write_text("")
    (work.home / ".cargo/registry").mkdir(parents=True)
    lines, code = run("by-hand")
    assert (work.outcomes["by-hand"], code) == (None, 0)
    assert lines == [
        "Git worktrees: 2, oldest ~/trees/old (40 days)",
        "Local branches: 3, oldest main in ~/repos/me/app (90 days)",
        "Rust target folders: 1",
        "  ~/repos/me/app/target",
        "Folders in ~/scratch: 1",
        "  cleaning (12 days)",
        "Cargo registry: ~/.cargo/registry",
    ]


def test_by_hand_prints_the_same_with_the_check_and_in_a_dry_run(
    work: Machine, run: Run
) -> None:
    plain = run("by-hand")
    assert run("by-hand", check=True) == plain
    work.ctx.dry_run = True
    assert run("by-hand") == plain
    assert work.ctx.dry_commands == []


def test_by_hand_counts_the_worktrees_of_a_submodule(work: Machine, run: Run) -> None:
    app = work.home / "repos/me/app"
    (app / ".gitmodules").write_text("")
    (app / "private").mkdir()
    (app / "private/.git").write_text("gitdir: ../.git/modules/private\n")
    work.output(
        f"git -C {app / 'private'} worktree list --porcelain",
        f"worktree {app}/.git/modules/private\n\nworktree /gone\n",
    )
    lines, _ = run("by-hand")
    assert lines[0] == "Git worktrees: 3, oldest ~/trees/old (40 days)"


def test_by_hand_counts_the_docker_images_and_volumes_no_container_uses(
    machine: Machine, run: Run
) -> None:
    machine.output(
        DOCKER_DF,
        '{"Active":"4","Reclaimable":"2.8GB (32%)","TotalCount":"11","Type":"Images"}\n'
        '{"Active":"1","Reclaimable":"0B","TotalCount":"1","Type":"Containers"}\n'
        '{"Active":"1","Reclaimable":"5MB (9%)","TotalCount":"3","Type":"Local Volumes"}\n',
    )
    lines, _ = run("by-hand")
    assert "Docker images no container uses: 7 (2.8GB (32%) reclaimable)" in lines
    assert "Docker volumes no container uses: 2 (5MB (9%) reclaimable)" in lines


def test_by_hand_says_docker_is_not_running(machine: Machine, run: Run) -> None:
    machine.output("docker info", "")
    machine.ctx.failing.add("docker info")
    lines, _ = run("by-hand")
    assert "Docker: not running" in lines


@pytest.mark.parametrize("trouble", ["failing", "not_starting", "hanging"])
def test_by_hand_names_a_repo_it_cannot_read_and_counts_the_others(
    work: Machine, run: Run, trouble: str
) -> None:
    notes = work.home / "repos/me/notes"
    getattr(work.ctx, trouble).add(f"git -C {notes} worktree list --porcelain")
    lines, code = run("by-hand")
    assert lines[0].startswith("Git worktrees: 2,")
    assert [line for line in lines if "~/repos/me/notes: could not be read" in line]
    assert code == 0


def test_by_hand_does_not_read_a_missing_folder_as_empty(
    work: Machine, run: Run
) -> None:
    _scratch_setting(work, "~/gone")
    (work.root / "src/lib/tidy.toml").write_text('repos = ["~/no-repos"]\n')
    lines, code = run("by-hand")
    assert lines[0].startswith("Git: could not be read")
    assert lines[1].startswith("Scratch folder: could not be read")
    assert code == 0


def test_the_strays_get_time_to_be_read_and_by_hand_only_a_little(
    work: Machine, managers: Machine, run: Run
) -> None:
    work.output("docker info", "")
    run("packages", "docker-build")
    timeouts = managers.ctx.timeouts
    assert timeouts["uv tool list"] == timeouts["docker info"] == 300
    timeouts.clear()
    run("by-hand")
    assert "docker info" in timeouts
    assert DOCKER_DF in timeouts
    assert [c for c in timeouts if "worktree list" in c]
    assert [c for c in timeouts if "for-each-ref" in c]
    assert set(timeouts.values()) == {10}


def test_by_hand_never_fails(work: Machine, run: Run) -> None:
    (work.root / "src/lib/tidy.toml").write_text("repos = 3\n")
    work.managers.add("docker")
    work.ctx.hanging.add(DOCKER_DF)
    lines, code = run("by-hand")
    assert (work.outcomes["by-hand"], code) == (None, 0)
    assert lines[0].startswith("Git: could not be read")
    assert lines[1].startswith("Docker: could not be read")


def test_by_hand_on_a_machine_without_any_of_it(machine: Machine, run: Run) -> None:
    lines, code = run("by-hand")
    assert (lines, code) == (
        [
            "Git worktrees: 0",
            "Local branches: 0",
        ],
        0,
    )


HOST = "aarch64-apple-darwin"


@pytest.fixture
def rust(machine: Machine) -> Machine:
    machine.output(
        "rustup toolchain list",
        f"stable-{HOST} (active, default)\nbeta-{HOST}\nnightly-{HOST}\n"
        f"1.100.0-{HOST}\n1.99.1-{HOST}\n",
    )
    return machine


def test_a_numbered_rust_toolchain_is_a_stray_and_a_channel_is_not(
    rust: Machine, run: Run
) -> None:
    lines, code = run(check=True)
    assert _listed(lines) == [
        f"rust-toolchain:1.100.0-{HOST}",
        f"rust-toolchain:1.99.1-{HOST}",
    ]
    assert code == 1


def _repos(machine: Machine, pins: dict[str, str]) -> None:
    """A repos root named in tidy.toml, with each file under it written as given."""
    root = machine.home / "repos"
    (machine.root / "src" / "lib" / "tidy.toml").write_text(f'repos = ["{root}"]\n')
    for relative, text in pins.items():
        (root / relative).parent.mkdir(parents=True, exist_ok=True)
        (root / relative).write_text(text)


def test_a_toolchain_a_repo_pins_is_kept(rust: Machine, run: Run) -> None:
    _repos(
        rust,
        {
            "me/app/rust-toolchain.toml": '[toolchain]\nchannel = "1.100"\n',
            "me/unpinned/Cargo.toml": "",
        },
    )
    lines, _ = run(check=True)
    assert _listed(lines) == [f"rust-toolchain:1.99.1-{HOST}"]


@pytest.mark.parametrize("mark", ["active, default", "active", "default"])
def test_an_unpinned_toolchain_in_use_stays(
    machine: Machine, run: Run, mark: str
) -> None:
    machine.output("rustup toolchain list", f"1.99.1-{HOST} ({mark})\n1.100.0-{HOST}\n")
    lines, _ = run("packages", check=True)
    assert _listed(lines) == [f"rust-toolchain:1.100.0-{HOST}"]


def test_a_missing_repos_root_fails_the_step_and_removes_no_toolchain(
    rust: Machine, managers: Machine, run: Run
) -> None:
    (rust.root / "src/lib/tidy.toml").write_text('repos = ["~/gone"]\n')
    lines, code = run("packages")
    assert "error: Rust toolchains: could not be read" in "\n".join(lines)
    assert code == 1
    assert not [c for c in managers.ran() if "uninstall" in c]


def test_the_legacy_pin_file_counts_and_a_minor_pin_keeps_only_its_own_patches(
    rust: Machine, run: Run
) -> None:
    _repos(rust, {"old/rust-toolchain": "1.99\n"})
    lines, _ = run(check=True)
    assert _listed(lines) == [f"rust-toolchain:1.100.0-{HOST}"]


def test_a_pin_below_a_repo_root_is_not_read(rust: Machine, run: Run) -> None:
    _repos(rust, {"me/app/crates/x/rust-toolchain": "1.99.1\n"})
    lines, _ = run(check=True)
    assert len(_listed(lines)) == 2


def test_an_unpinned_toolchain_is_uninstalled_with_rustup_and_a_failure_is_reported(
    rust: Machine, run: Run
) -> None:
    rust.ctx.failing.add(f"rustup toolchain uninstall 1.100.0-{HOST}")
    lines, code = run()
    assert [c for c in rust.ran() if c[:3] == ["rustup", "toolchain", "uninstall"]] == [
        ["rustup", "toolchain", "uninstall", f"1.100.0-{HOST}"],
        ["rustup", "toolchain", "uninstall", f"1.99.1-{HOST}"],
    ]
    assert f"warn: Could not remove rust-toolchain:1.100.0-{HOST}" in lines
    assert f"ok: Removed rust-toolchain:1.99.1-{HOST}" in lines
    assert code == 1


def test_a_kept_toolchain_is_left_alone(rust: Machine, run: Run) -> None:
    rust.keep(f'"rust-toolchain:1.99.1-{HOST}" = "builds an old release"\n')
    lines, _ = run(check=True)
    assert _listed(lines) == [f"rust-toolchain:1.100.0-{HOST}"]


def test_a_dated_nightly_is_kept_only_by_its_exact_pin(
    machine: Machine, run: Run
) -> None:
    machine.output(
        "rustup toolchain list",
        f"nightly-2026-01-01-{HOST}\nnightly-2026-02-01-{HOST}\nmy-local-build\n",
    )
    _repos(
        machine,
        {"x/rust-toolchain.toml": '[toolchain]\nchannel = "nightly-2026-01-01"\n'},
    )
    lines, _ = run(check=True)
    assert _listed(lines) == [f"rust-toolchain:nightly-2026-02-01-{HOST}"]


def test_no_rustup_means_no_toolchain_line(machine: Machine, run: Run) -> None:
    lines, code = run()
    assert not [line for line in lines if "Rust" in line]
    assert code == 0


@pytest.mark.parametrize(
    ("name", "content"),
    [
        ("rust-toolchain", b"\xff"),
        ("rust-toolchain", b"[toolchain\nchannel = '1.99.1'\n"),
        ("rust-toolchain.toml", b"[toolchain\n"),
        ("rust-toolchain.toml", b'toolchain = "1.99.1"\n'),
        ("rust-toolchain.toml", b"[toolchain]\nchannel = 1.99\n"),
    ],
    ids=["not_text", "bad_legacy", "bad_toml", "no_table", "not_a_string"],
)
def test_a_pin_file_that_cannot_be_read_fails_the_step_and_removes_nothing(
    rust: Machine, managers: Machine, run: Run, name: str, content: bytes
) -> None:
    _repos(rust, {"me/app/Cargo.toml": ""})
    (rust.home / "repos/me/app" / name).write_bytes(content)
    lines, code = run("packages")
    assert f"me/app/{name}" in next(
        line
        for line in lines
        if line.startswith("error: Rust toolchains: could not be read")
    )
    assert code == 1
    assert not [c for c in managers.ran() if "uninstall" in c]


def test_a_pin_file_without_permission_to_read_it_fails_the_step(
    rust: Machine, run: Run
) -> None:
    _repos(rust, {"me/app/rust-toolchain": "1.99.1\n"})
    pin = rust.home / "repos/me/app/rust-toolchain"
    pin.chmod(0o000)
    try:
        _, code = run("packages")
    finally:
        pin.chmod(0o644)
    assert code == 1
    assert not [c for c in rust.ran() if "uninstall" in c]


def test_a_pin_file_that_names_no_channel_pins_nothing(rust: Machine, run: Run) -> None:
    _repos(
        rust, {"me/app/rust-toolchain.toml": '[toolchain]\ncomponents = ["clippy"]\n'}
    )
    lines, _ = run("packages", check=True)
    assert len(_listed(lines)) == 2


SSH_KEYS = "gh api --paginate --slurp user/keys"
DELETE_SSH_KEY = "env -u GITHUB_TOKEN -u GH_TOKEN gh ssh-key delete"


def test_every_github_ssh_key_is_only_named_with_the_command_to_delete_it(
    ssh: Machine, run: Run
) -> None:
    lines, code = run(check=True)
    assert _by_hand(lines) == {
        "ssh-key:old-laptop": f"{DELETE_SSH_KEY} 7 --yes",
        "ssh-key:work-mac": f"{DELETE_SSH_KEY} 9 --yes",
    }
    assert code == 1
    run()
    assert not [c for c in ssh.ran() if "delete" in c]


def test_a_kept_ssh_key_is_not_listed(ssh: Machine, run: Run) -> None:
    ssh.keep('"ssh-key:work-mac" = "deploys over ssh"\n', private=True)
    lines, _ = run(check=True)
    assert _listed(lines) == ["ssh-key:old-laptop"]


NO_SCOPE = (
    "gh: Not Found (HTTP 404)\n"
    'gh: This API operation needs the "admin:public_key" scope. To request it, run:'
    "  gh auth refresh -h github.com -s admin:public_key\n"
)
SCOPE_ADVICE = (
    "gh needs the admin:public_key scope:"
    " run `gh auth refresh -h github.com -s admin:public_key`"
)


def _no_ssh_listing(machine: Machine, stderr: str) -> None:
    machine.output(SSH_KEYS, '{"message": "Not Found"}')
    machine.ctx.failing.add(SSH_KEYS)
    machine.ctx.stderr[SSH_KEYS] = stderr


def test_ssh_keys_gh_cannot_list_are_a_warning_and_the_signing_keys_still_go(
    github: Machine, run: Run
) -> None:
    _no_ssh_listing(github, NO_SCOPE)
    lines, code = run("github-keys")
    assert f"warn: GitHub SSH keys: could not be read ({SCOPE_ADVICE})" in lines
    assert "ok: Removed signing-key:dotfiles: old-mac (bbbbbb)" in lines
    assert not [line for line in lines if "GitHub SSH keys: clean" in line]
    assert github.outcomes["github-keys"] == Warn(
        "1 need you, GitHub SSH keys not checked",
        hint="run `bake tidy --check --no-tiers --include github-keys`",
    )
    assert code == 0


def test_ssh_keys_gh_cannot_list_are_a_warning_with_nothing_else_to_do(
    ssh: Machine, run: Run
) -> None:
    _no_ssh_listing(ssh, NO_SCOPE)
    _, code = run("github-keys")
    assert ssh.outcomes["github-keys"] == Warn("GitHub SSH keys not checked")
    assert code == 0


def test_the_check_fails_on_ssh_keys_gh_cannot_list(ssh: Machine, run: Run) -> None:
    _no_ssh_listing(ssh, NO_SCOPE)
    lines, code = run("github-keys", check=True)
    assert lines == [f"error: GitHub SSH keys: could not be read ({SCOPE_ADVICE})"]
    assert code == 1


@pytest.mark.parametrize(
    ("stderr", "reason"),
    [
        (
            "To get started with GitHub CLI, please run:  gh auth login\n",
            "To get started with GitHub CLI, please run:  gh auth login",
        ),
        (
            "error connecting to api.github.com\ncheck your internet connection\n",
            "error connecting to api.github.com",
        ),
        ("", "no error message"),
    ],
    ids=["logged_out", "offline", "silent"],
)
def test_an_ssh_listing_that_fails_for_another_reason_gives_that_reason(
    ssh: Machine, run: Run, stderr: str, reason: str
) -> None:
    _no_ssh_listing(ssh, stderr)
    lines, _ = run("github-keys", check=True)
    assert lines == [
        f"error: GitHub SSH keys: could not be read (`{SSH_KEYS}` exited 1: {reason})"
    ]


def test_a_broken_claude_skill_link_is_a_stray_tidy_removes(
    machine: Machine, run: Run
) -> None:
    link = machine.claude_link("gone")
    lines, code = run(check=True)
    assert (_listed(lines), code) == (["skill-link:gone"], 1)
    run()
    assert ["rm", str(link)] in machine.ran()


def test_a_claude_link_to_an_undeclared_skill_is_removed_and_a_declared_one_stays(
    machine: Machine, run: Run
) -> None:
    machine.declare_skills("grilling")
    for name in ("grilling", "old"):
        machine.skill_folder(name)
        machine.claude_link(name)
    lines, _ = run(check=True)
    assert "skill-link:old" in _listed(lines)
    assert "skill-link:grilling" not in _listed(lines)


def test_an_undeclared_skill_folder_in_either_skills_folder_is_only_named(
    machine: Machine, run: Run
) -> None:
    machine.declare_skills("grilling")
    machine.skill_folder("grilling")
    drafting = machine.skill_folder("drafting")
    synced = machine.skill_folder("synced", where=".claude/skills")
    lines, code = run(check=True)
    assert code == 1
    assert _by_hand(lines) == {
        "skill:drafting": f"rm -rf {drafting}",
        "skill:synced": f"rm -rf {synced}",
    }
    run()
    assert not [c for c in machine.ran() if c[0] == "rm"]


def test_a_skill_the_lock_deploys_is_not_a_stray(machine: Machine, run: Run) -> None:
    lock = machine.home / ".local/state/dotfiles/apm/apm.lock.yaml"
    lock.parent.mkdir(parents=True)
    # as apm 0.39.1 writes it at user scope: paths from HOME
    lock.write_text(
        "lockfile_version: '4'\n"
        "dependencies:\n"
        "- repo_url: owner/pack\n"
        "  deployed_files:\n"
        "  - .agents/skills/bundled\n"
        "  - .agents/skills/bundled/SKILL.md\n"
    )
    machine.skill_folder("bundled")
    machine.claude_link("bundled")
    assert run(check=True) == ([], 0)


def test_a_kept_skill_and_its_claude_link_are_left_alone(
    machine: Machine, run: Run
) -> None:
    machine.skill_folder("drafting")
    machine.claude_link("drafting")
    machine.keep('"skill:drafting" = "writing it before it gets a source"\n')
    assert run(check=True) == ([], 0)
    run()
    assert not [c for c in machine.ran() if c[0] == "rm"]


def test_a_kept_skill_with_a_broken_claude_link_still_loses_the_link(
    machine: Machine, run: Run
) -> None:
    machine.claude_link("drafting")
    machine.keep('"skill:drafting" = "writing it before it gets a source"\n')
    lines, _ = run(check=True)
    assert _listed(lines) == ["skill-link:drafting"]


def test_a_leftover_apm_folder_is_only_named(machine: Machine, run: Run) -> None:
    (machine.home / ".apm").mkdir()
    lines, code = run(check=True)
    assert code == 1
    assert _by_hand(lines) == {"apm:~/.apm": f"rm -rf {machine.home / '.apm'}"}
    run()
    assert not [c for c in machine.ran() if c[0] == "rm"]


def test_apm_folder_bake_uses_is_not_a_leftover(machine: Machine, run: Run) -> None:
    (machine.home / ".apm").mkdir()
    machine.monkeypatch.setattr(
        bakefile.MyBakebook, "_apm_home", lambda _: machine.home / ".apm"
    )
    assert run(check=True) == ([], 0)


def test_an_own_skill_linked_from_the_checkout_is_no_stray(
    machine: Machine, run: Run
) -> None:
    checkout = machine.root / "private/src/skills/drafting"
    checkout.mkdir(parents=True)
    machine.monkeypatch.setattr(
        bakefile.MyBakebook,
        "_get_own_skills",
        lambda _: {OwnSkill("drafting")},
    )
    link = machine.home / ".agents/skills/drafting"
    link.parent.mkdir(parents=True)
    link.symlink_to(checkout)
    machine.claude_link("drafting")
    assert run(check=True) == ([], 0)


def test_a_tool_skill_its_link_and_a_broken_link_to_it_are_never_strays(
    machine: Machine, run: Run
) -> None:
    machine.declare_tool_skills("orca-cli", "orchestration")
    machine.skill_folder("orca-cli")
    machine.claude_link("orca-cli")
    machine.claude_link("orchestration")
    assert run(check=True) == ([], 0)
