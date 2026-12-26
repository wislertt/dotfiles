import json
import logging
import os
import stat
import traceback
from pathlib import Path

import pytest

from src.python import bakefile
from src.python.core import bws
from tests.unit.commands.conftest import SAVED_TOKEN

TOKEN = "fake-token"
VALUE = "fake-value-do-not-show"
NOTE = "fake-note-do-not-show"
PROJECTS = [{"id": "p1", "name": "alpha"}, {"id": "p2", "name": "beta"}]
SECRETS = [
    {
        "id": "s2",
        "projectId": "p2",
        "key": "zeta-key",
        "value": VALUE,
        "note": NOTE,
        "creationDate": "2026-01-01T00:00:00Z",
        "revisionDate": "2026-03-04T05:06:07.123456789Z",
    },
    {
        "id": "s1",
        "projectId": "p1",
        "key": "eta-key",
        "value": VALUE,
        "note": NOTE,
        "creationDate": "2026-01-01T00:00:00Z",
        "revisionDate": "2026-02-03T04:05:06Z",
    },
]


@pytest.fixture
def token(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FNOX_BWS_ACCESS_TOKEN", TOKEN)
    monkeypatch.delenv("BWS_ACCESS_TOKEN", raising=False)


class FakeBws:
    """A bws on PATH that records its arguments and token, then answers as told."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.answer("project", json.dumps(PROJECTS))
        self.answer("secret", json.dumps(SECRETS))
        script = folder / "bws"
        script.write_text(
            f"""#!/bin/sh
echo "$@" >> "{folder}/argv"
echo "$BWS_ACCESS_TOKEN" >> "{folder}/token"
cat "{folder}/$3.out"
cat "{folder}/$3.err" >&2
exit "$(cat "{folder}/$3.code")"
"""
        )
        script.chmod(script.stat().st_mode | stat.S_IXUSR)

    def answer(self, kind: str, out: str, err: str = "", code: int = 0) -> None:
        (self.folder / f"{kind}.out").write_text(out)
        (self.folder / f"{kind}.err").write_text(err)
        (self.folder / f"{kind}.code").write_text(str(code))


@pytest.fixture
def fake_bws(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, token: None) -> FakeBws:
    del token
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    return FakeBws(tmp_path)


def test_lists_name_project_and_date_sorted_by_name(
    bakebook: bakefile.MyBakebook,
    fake_bws: FakeBws,
    capsys: pytest.CaptureFixture[str],
) -> None:
    del fake_bws
    bakebook.list_bws()
    assert [line.split() for line in capsys.readouterr().out.splitlines()] == [
        ["name", "project", "changed"],
        ["eta-key", "alpha", "2026-02-03"],
        ["zeta-key", "beta", "2026-03-04"],
    ]


def test_the_token_reaches_bws_by_environment_only(
    bakebook: bakefile.MyBakebook, fake_bws: FakeBws
) -> None:
    bakebook.list_bws()
    assert (fake_bws.folder / "token").read_text().split() == [TOKEN, TOKEN]
    assert TOKEN not in (fake_bws.folder / "argv").read_text()


SECRETS_JSON = json.dumps(SECRETS)


@pytest.mark.parametrize(
    ("out", "err", "code", "message"),
    [
        pytest.param(SECRETS_JSON, "", 0, None, id="success"),
        pytest.param(SECRETS_JSON[:-1], "", 0, "did not print JSON", id="malformed"),
        pytest.param(
            json.dumps([{"value": VALUE, "note": NOTE}]),
            "",
            0,
            "format this command does not know",
            id="unknown fields",
        ),
        pytest.param(
            json.dumps([{**SECRETS[0], "revisionDate": VALUE}]),
            "",
            0,
            "format this command does not know",
            id="value in the date",
        ),
        pytest.param(
            SECRETS_JSON, f"error: {VALUE} {NOTE}", 3, "exit code 3", id="failure"
        ),
    ],
)
def test_no_value_or_note_is_ever_shown(
    bakebook: bakefile.MyBakebook,
    fake_bws: FakeBws,
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    out: str,
    err: str,
    code: int,
    message: str | None,
) -> None:
    fake_bws.answer("secret", out, err, code)
    caplog.set_level(logging.DEBUG)
    shown = ""
    if message is None:
        bakebook.list_bws()
    else:
        with pytest.raises(SystemExit) as exc:
            bakebook.list_bws()
        assert message in str(exc.value.code)
        error: BaseException | None = exc.value
        while error:
            shown += "".join(traceback.format_exception(error)) + repr(vars(error))
            error = error.__cause__ or error.__context__
    captured = capfd.readouterr()
    shown += captured.out + captured.err + caplog.text
    assert VALUE not in shown
    assert NOTE not in shown


def test_missing_token_says_how_to_store_it(
    bakebook: bakefile.MyBakebook, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("FNOX_BWS_ACCESS_TOKEN", "BWS_ACCESS_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(SystemExit, match="No Bitwarden access token"):
        bakebook.list_bws()


def test_the_saved_token_is_used_when_none_is_exported(
    saved_token_book: bakefile.MyBakebook,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ['PATH']}")
    fake_bws = FakeBws(tmp_path)
    saved_token_book.list_bws()
    assert (fake_bws.folder / "token").read_text().split() == [SAVED_TOKEN] * 2


def test_missing_bws_says_so(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    with pytest.raises(bws.BwsError, match="bws not found"):
        bws.list_names(TOKEN)
