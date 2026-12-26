from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from src.python import bakefile
from src.python.commands import apply, secrets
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
    monkeypatch.setattr(
        apply, "run_fnox", lambda _args: SimpleNamespace(returncode=answer["code"])
    )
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
