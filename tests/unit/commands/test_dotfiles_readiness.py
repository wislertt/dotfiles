from collections.abc import Iterator
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from bakelib.refreshable_cache import SecretError

from src.python import bakefile
from src.python.commands import secrets
from tests.unit.conftest import FakeVault

SEEDS = dict.fromkeys(bakefile.MyBakebook.fnox_seed_secrets, "fake-seed")


@pytest.fixture(autouse=True)
def no_global_skills() -> Iterator[None]:
    """Keeps these secret checks off the real HOME; the skills Assert has its own tests."""
    with patch.object(bakefile.MyBakebook, "_global_skills_failures", return_value=[]):
        yield


@pytest.fixture
def seeds() -> Iterator[Mock]:
    with patch.object(
        bakefile.MyBakebook, "get_seed_secrets", return_value=SEEDS
    ) as mock:
        yield mock


@pytest.fixture
def resolve() -> Iterator[Mock]:
    """What fnox answers for a secret that is not cached; a value unless a test says not."""
    with patch.object(
        bakefile.MyBakebook, "resolve_secret", return_value="fake-value"
    ) as mock:
        yield mock


@pytest.fixture
def set_up_machine(
    bakebook: bakefile.MyBakebook, seeds: Mock, resolve: Mock, tmp_path: Path
) -> bakefile.MyBakebook:
    """Age key present and the seed secret stored; secrets resolve unless a test says not."""
    del seeds, resolve
    key = tmp_path / "age.txt"
    key.write_text("key")
    bakebook.fnox_age_key_file = key
    return bakebook


def _assert_fails(bakebook: bakefile.MyBakebook) -> None:
    with pytest.raises(SystemExit) as exc:
        bakebook._assert_dotfiles_readiness()
    assert exc.value.code == 1


def test_missing_age_key_fails_the_assert(
    set_up_machine: bakefile.MyBakebook,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    set_up_machine.fnox_age_key_file = tmp_path / "no-age-key.txt"
    _assert_fails(set_up_machine)
    assert "age key not found" in capsys.readouterr().err


def test_missing_seed_secret_fails_the_assert(
    set_up_machine: bakefile.MyBakebook,
    seeds: Mock,
    capsys: pytest.CaptureFixture[str],
) -> None:
    seeds.return_value = {}
    _assert_fails(set_up_machine)
    assert "seed secret FNOX_BWS_ACCESS_TOKEN not set" in capsys.readouterr().err


def test_an_unreadable_store_fails_the_assert_with_its_cause(
    set_up_machine: bakefile.MyBakebook,
    seeds: Mock,
    capsys: pytest.CaptureFixture[str],
) -> None:
    seeds.side_effect = SecretError("the store is broken")
    _assert_fails(set_up_machine)
    assert "the store is broken" in capsys.readouterr().err


def test_unresolved_secret_fails_the_assert_with_the_reason(
    set_up_machine: bakefile.MyBakebook,
    resolve: Mock,
    capsys: pytest.CaptureFixture[str],
) -> None:
    resolve.side_effect = SecretError("no network")
    _assert_fails(set_up_machine)
    err = " ".join(capsys.readouterr().err.split())
    assert f"secret {secrets.SECRET_KEYS[0]} does not resolve: no network" in err


def test_a_cached_secret_passes_without_a_fetch(
    set_up_machine: bakefile.MyBakebook, fake_vault: FakeVault, resolve: Mock
) -> None:
    fake_vault.values.update(secrets.SECRET_KEYS)
    set_up_machine._assert_dotfiles_readiness()
    resolve.assert_not_called()


def test_ready_machine_passes_the_assert(set_up_machine: bakefile.MyBakebook) -> None:
    set_up_machine._assert_dotfiles_readiness()
