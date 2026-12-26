from collections.abc import Iterator
from pathlib import Path
from subprocess import CompletedProcess
from unittest.mock import patch

import pytest
from bakelib.refreshable_cache import fnox as bake_fnox

from src.python import bakefile
from src.python.commands import secrets
from tests.unit.commands.conftest import SECRET_VALUE
from tests.unit.conftest import FakeVault


@pytest.fixture(autouse=True)
def no_global_skills() -> Iterator[None]:
    """Keeps these secret checks off the real HOME; the skills Assert has its own tests."""
    with patch.object(bakefile.MyBakebook, "_global_skills_failures", return_value=[]):
        yield


@pytest.fixture
def set_up_machine(
    bakebook: bakefile.MyBakebook, fake_vault: FakeVault, tmp_path: Path
) -> bakefile.MyBakebook:
    """Age key present and the seed secret stored; secrets resolve unless a test says not."""
    key = tmp_path / "age.txt"
    key.write_text("key")
    bakebook.fnox_age_key_file = key
    fake_vault.values.update(bakefile.MyBakebook.fnox_seed_secrets)
    return bakebook


@pytest.fixture
def fnox_returncode(monkeypatch: pytest.MonkeyPatch) -> dict[str, int]:
    """What `fnox get` answers for a secret that is not cached; keyed per run, default success."""
    answer = {"code": 0}

    def run(cmd: list[str], **_kwargs: object) -> CompletedProcess[str]:
        if cmd[1] == "config-files":
            return CompletedProcess(cmd, 0, "", "")
        return CompletedProcess(cmd, answer["code"], "fake-value", "")

    monkeypatch.setattr(bake_fnox, "run", run)
    return answer


def test_missing_age_key_fails_the_assert(
    bakebook: bakefile.MyBakebook,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    bakebook.fnox_age_key_file = tmp_path / "no-age-key.txt"
    for name in ("FNOX_BWS_ACCESS_TOKEN", "BWS_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit) as exc:
        bakebook._assert_dotfiles_readiness()
    assert exc.value.code == 1
    err = capsys.readouterr().err
    assert "age key not found" in err
    # the other failures are still reported, and none says how to fix it
    assert "seed secret FNOX_BWS_ACCESS_TOKEN not set" in err
    assert "setup-fnox" not in err


def test_missing_seed_secret_fails_the_assert(
    set_up_machine: bakefile.MyBakebook,
    fake_vault: FakeVault,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_vault.values.clear()
    for name in ("FNOX_BWS_ACCESS_TOKEN", "BWS_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit) as exc:
        set_up_machine._assert_dotfiles_readiness()
    assert exc.value.code == 1
    assert "seed secret FNOX_BWS_ACCESS_TOKEN not set" in capsys.readouterr().err


def test_seed_secret_in_env_passes_the_assert(
    set_up_machine: bakefile.MyBakebook,
    fake_vault: FakeVault,
    fnox_returncode: dict[str, int],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del fnox_returncode
    fake_vault.values.clear()
    monkeypatch.setenv("FNOX_BWS_ACCESS_TOKEN", "dummy")
    set_up_machine._assert_dotfiles_readiness()


def test_unresolved_secret_fails_the_assert(
    set_up_machine: bakefile.MyBakebook,
    fnox_returncode: dict[str, int],
    capsys: pytest.CaptureFixture[str],
) -> None:
    fnox_returncode["code"] = 1
    with pytest.raises(SystemExit) as exc:
        set_up_machine._assert_dotfiles_readiness()
    assert exc.value.code == 1
    assert secrets.SECRET_KEYS[0] in capsys.readouterr().err


def test_ready_machine_passes_the_assert(
    set_up_machine: bakefile.MyBakebook, fnox_returncode: dict[str, int]
) -> None:
    del fnox_returncode
    set_up_machine._assert_dotfiles_readiness()


def test_saved_token_resolves_secrets_without_being_exported(
    saved_token_book: bakefile.MyBakebook, tmp_path: Path
) -> None:
    key = tmp_path / "age.txt"
    key.write_text("key")
    saved_token_book.fnox_age_key_file = key
    saved_token_book._assert_dotfiles_readiness()


def test_secret_get_of_an_uncached_secret_uses_the_saved_token(
    saved_token_book: bakefile.MyBakebook,
) -> None:
    assert saved_token_book.get_secret(secrets.SECRET_KEYS[0]) == SECRET_VALUE


def test_unresolved_secret_is_reported_with_the_other_failures(
    set_up_machine: bakefile.MyBakebook,
    fnox_returncode: dict[str, int],
    capsys: pytest.CaptureFixture[str],
) -> None:
    fnox_returncode["code"] = 1
    with (
        patch.object(
            bakefile.MyBakebook,
            "_global_skills_failures",
            return_value=["skill missing"],
        ),
        pytest.raises(SystemExit),
    ):
        set_up_machine._assert_dotfiles_readiness()
    captured = capsys.readouterr()
    assert f"secret {secrets.SECRET_KEYS[0]} does not resolve" in captured.err
    assert "skill missing" in captured.err
    assert "fake-value" not in captured.out + captured.err
