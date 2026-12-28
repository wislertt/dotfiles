import re
import subprocess
from collections.abc import Callable, Generator, Iterator
from contextlib import AbstractContextManager, contextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import PropertyMock, patch

import pytest
import typer
from bake import Steps
from bake.ui import console as bake_console
from bake.ui.look import MARKS
from bake.utils.settings import PlatformType

from src.python import bakefile
from src.python.core import repo


class FakeCtx:
    """Stands in for the bake command context: records commands, runs none."""

    def __init__(
        self, returncode: int = 0, stdout: dict[str, str] | None = None
    ) -> None:
        self.returncode = returncode
        self.stdout = (
            stdout or {}
        )  # canned output, keyed by the command joined with spaces
        self.stderr: dict[str, str] = {}  # canned stderr, keyed the same way
        self.failing: set[str] = set()  # commands (joined with spaces) that exit 1
        self.not_starting: set[str] = set()
        self.hanging: set[str] = set()
        self.dry_run = False
        self.platform: PlatformType = "macos"
        self.obj = SimpleNamespace(is_standalone_bakefile=False)
        self.commands: list[list[str]] = []
        self.envs: list[dict[str, str]] = []
        self.cwds: list[str | None] = []
        self.stdins: list[int | None] = []
        self.timeouts: dict[str, float | None] = {}  # keyed like stdout
        self.dry_commands: list[list[str]] = []

    @contextmanager
    def override_dry_run(self, dry_run: bool) -> Generator[None]:
        original, self.dry_run = self.dry_run, dry_run
        try:
            yield
        finally:
            self.dry_run = original

    def run(self, cmd: list[str] | str, **kwargs: Any) -> SimpleNamespace:
        self.commands.append(cmd.split() if isinstance(cmd, str) else cmd)
        self.envs.append(kwargs.get("env") or {})
        cwd = kwargs.get("cwd")
        self.cwds.append(None if cwd is None else str(cwd))
        self.stdins.append(kwargs.get("stdin"))
        dry_run = kwargs.get("dry_run")
        if self.dry_run if dry_run is None else dry_run:
            self.dry_commands.append(self.commands[-1])
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        key = " ".join(self.commands[-1])
        self.timeouts[key] = kwargs.get("timeout")
        if key in self.not_starting:
            raise FileNotFoundError(2, "No such file or directory", key)
        if key in self.hanging:
            assert kwargs.get("timeout"), f"{key} would hang the run"
            raise subprocess.TimeoutExpired(key, kwargs["timeout"])
        returncode = 1 if key in self.failing else self.returncode
        if kwargs.get("check", True) and returncode:
            raise typer.Exit(returncode)  # like bake, raising on failure by default
        return SimpleNamespace(
            returncode=returncode,
            stdout=self.stdout.get(key, ""),
            stderr=self.stderr.get(key, ""),
        )

    def step(self, name: str, **kwargs: Any) -> AbstractContextManager[None]:
        del name, kwargs
        return nullcontext()


def run_steps(steps: Steps[Any], *names: str, tier: str | None = None) -> None:
    # in plan order, as bake runs them: the named steps, or every step of the tier
    for batch in steps.run_order():
        for name in batch:
            if name in names or (tier is not None and steps[name].tier == tier):
                steps[name].run()


class FakeVault:
    """Stands in for the secret cache, so no test reads the real fnox cache or keychain."""

    on_value = None

    def __init__(self) -> None:
        self.values: set[str] = set()

    def __contains__(self, key: str) -> bool:
        del key
        return False  # so bakelib finds no unreadable store to blame

    def get(self, key: str) -> str:
        return f"fake-{key}"

    def has_value(self, key: str) -> bool:
        return key in self.values


@pytest.fixture(autouse=True)
def plain_console(monkeypatch: pytest.MonkeyPatch) -> None:
    # `bake test` forces colour, and rich's path highlighting splits the text tests match
    for console in (bake_console.out, bake_console.err):
        monkeypatch.setattr(console, "no_color", True)


@pytest.fixture(autouse=True)
def no_repo_links(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    # the private list and the link record name real repos: no test may reach either
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    with patch.object(bakefile.MyBakebook, "_get_repo_links", return_value={}):
        yield


@pytest.fixture
def failed_with(
    capsys: pytest.CaptureFixture[str],
) -> Callable[[str], AbstractContextManager[None]]:
    """Expects the block to exit 1 after an error line (the fail mark, or ::error:: on GitHub Actions) matching the pattern."""

    @contextmanager
    def expect(pattern: str) -> Generator[None]:
        with pytest.raises(SystemExit) as exc:
            yield
        assert exc.value.code == 1
        err = " ".join(capsys.readouterr().err.split())
        mark = re.escape(MARKS.fail)
        assert re.search(rf"({mark} |::error::).*{pattern}", err), err

    return expect


@pytest.fixture
def fake_vault() -> FakeVault:
    return FakeVault()


@pytest.fixture
def fake_ctx() -> FakeCtx:
    return FakeCtx()


@pytest.fixture
def bakebook(fake_ctx: FakeCtx, fake_vault: FakeVault) -> Iterator[bakefile.MyBakebook]:
    with (
        patch.object(bakefile.MyBakebook, "ctx", new_callable=PropertyMock) as ctx,
        patch.object(bakefile.MyBakebook, "vault", return_value=fake_vault),
    ):
        ctx.return_value = fake_ctx
        book = bakefile.MyBakebook()
        fake_ctx.commands.clear()  # construction runs its own setup commands
        fake_ctx.envs.clear()
        fake_ctx.cwds.clear()
        yield book


@pytest.fixture
def fake_repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A repo root without the private companion, in place of `repo.ROOT`."""
    monkeypatch.setattr(repo, "ROOT", tmp_path)
    (tmp_path / "src" / "lib").mkdir(parents=True)
    return tmp_path
