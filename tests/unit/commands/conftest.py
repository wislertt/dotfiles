import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from unittest.mock import PropertyMock, patch

import pytest
from bakelib.refreshable_cache import fnox as bake_fnox
from bakelib.refreshable_cache.cache import MemoryCache
from bakelib.refreshable_cache.registry import RefreshableCacheRegistry

from src.python import bakefile
from src.python.core import repo, signing
from tests.unit.commands.sync_repos import TAG, GitCtx, Repos, isolate
from tests.unit.conftest import FakeCtx


@pytest.fixture(scope="session")
def git_env(tmp_path_factory: pytest.TempPathFactory) -> dict[str, str]:
    return isolate(tmp_path_factory.mktemp("git") / "gitconfig")


@pytest.fixture(scope="session")
def repos_template(
    tmp_path_factory: pytest.TempPathFactory, git_env: dict[str, str]
) -> Repos:
    with pytest.MonkeyPatch.context() as env:
        for key, value in git_env.items():
            env.setenv(key, value)
        return Repos.create(tmp_path_factory.mktemp("template") / "repos")


@pytest.fixture
def repos(
    repos_template: Repos,
    git_env: dict[str, str],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> Repos:
    for key, value in git_env.items():
        monkeypatch.setenv(key, value)
    found = repos_template.copy(tmp_path / "repos")
    monkeypatch.setattr(repo, "ROOT", found.public)
    monkeypatch.setattr(signing, "read_machine_tag", lambda _ctx: TAG)
    return found


@pytest.fixture
def git_book(repos: Repos) -> Iterator[bakefile.MyBakebook]:
    """The bakebook against the fixture's repos, running real git."""
    del repos
    with patch.object(bakefile.MyBakebook, "ctx", new_callable=PropertyMock) as ctx:
        # construction runs its own setup commands, so only the command itself gets real git
        ctx.return_value = FakeCtx()
        found = bakefile.MyBakebook()
        ctx.return_value = GitCtx()
        yield found


SAVED_TOKEN = "fake-saved-token"
SECRET_VALUE = "fake-secret-value"


def fake_fnox_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
    """fnox whose provider answers only when it is handed the saved token."""
    if cmd[1] == "config-files":
        return subprocess.CompletedProcess(cmd, 0, "", "")
    if kwargs["env"].get("FNOX_BWS_ACCESS_TOKEN") == SAVED_TOKEN:
        return subprocess.CompletedProcess(cmd, 0, f"{SECRET_VALUE}\n", "")
    return subprocess.CompletedProcess(cmd, 1, "", "no token")


@pytest.fixture
def saved_token_book(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[bakefile.MyBakebook]:
    """The real secret lookup, with the token saved on the machine and not exported."""
    for name in ("FNOX_BWS_ACCESS_TOKEN", "BWS_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(MemoryCache, "_storage", {})
    monkeypatch.setattr(bake_fnox, "run", fake_fnox_run)
    with (
        patch.object(bakefile.MyBakebook, "ctx", new_callable=PropertyMock) as ctx,
        patch.object(
            bakefile.MyBakebook,
            "_build_registry",
            return_value=RefreshableCacheRegistry(
                namespace="test", backends=[MemoryCache]
            ),
        ),
    ):
        ctx.return_value = FakeCtx()
        book = bakefile.MyBakebook()
        book.vault().set("FNOX_BWS_ACCESS_TOKEN", SAVED_TOKEN)
        yield book
