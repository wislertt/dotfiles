import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from src.python import bakefile
from src.python.commands.sync import SyncMixin
from src.python.core import sync_status as sync
from src.python.core.sync import Repo
from tests.unit.commands.sync_repos import WORKING, Repos, git

RUN = sync.CdRun(
    "success", datetime(2026, 12, 15, 12, 0, tzinfo=UTC), "https://example.test/run/1"
)


@pytest.fixture
def github(
    repos: Repos, monkeypatch: pytest.MonkeyPatch
) -> dict[Repo, sync.GitHubFacts]:
    """Canned gh facts per repo, since the fixture's origins are not on GitHub."""
    facts = {
        Repo.PRIVATE: sync.GitHubFacts(cd=RUN),
        Repo.PUBLIC: sync.GitHubFacts(cd=RUN),
    }

    def fake(_self: SyncMixin, path: Path, _branch: str | None) -> sync.GitHubFacts:
        return facts[Repo.PRIVATE if path == repos.private else Repo.PUBLIC]

    monkeypatch.setattr(SyncMixin, "_github", fake)
    return facts


def _status(
    book: bakefile.MyBakebook, capsys: pytest.CaptureFixture[str]
) -> dict[str, Any]:
    capsys.readouterr()
    book.sync_status(json_output=True)
    return json.loads(capsys.readouterr().out)


def test_a_fresh_clone_is_up_to_date(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del github
    shown = _status(git_book, capsys)
    assert shown["next"] == "up-to-date"
    assert shown["working_branch"] == WORKING
    assert shown["public"]["branch"] == "main"
    assert shown["private"]["branch"] is None
    for name in ("private", "public"):
        assert shown[name]["ahead"] == 0
        assert shown[name]["behind"] == 0
        assert shown[name]["uncommitted"] == 0
        assert shown[name]["pr"] is None
        assert shown[name]["cd"]["status"] == "success"
        assert shown[name]["cd"]["url"] == "https://example.test/run/1"
    assert shown["pointer"] == {
        "pinned": repos.head(repos.private),
        "main_pinned": repos.head(repos.private),
        "private_main": repos.head(repos.private),
        "stale": False,
    }


def test_uncommitted_files_mean_commit(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del github
    repos.edit(repos.private, "notes.md")
    repos.edit(repos.public, "README.md")
    repos.edit(repos.public, "todo.md")
    shown = _status(git_book, capsys)
    assert shown["private"]["uncommitted"] == 1
    # the two files, and private's own changes show as a modified submodule
    assert shown["public"]["uncommitted"] == 3
    assert shown["next"] == "commit"


def test_committed_private_work_is_ahead_and_lands_first(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del github
    repos.edit(repos.private, "notes.md")
    git_book.commit()
    shown = _status(git_book, capsys)
    assert shown["private"]["branch"] == WORKING
    assert shown["private"]["ahead"] == 1
    assert shown["public"]["ahead"] == 1
    assert shown["pointer"]["stale"] is True
    assert shown["next"] == "sync-private"


def test_public_work_alone_is_synced(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del github
    repos.edit(repos.public, "todo.md")
    git_book.commit()
    shown = _status(git_book, capsys)
    assert shown["public"]["ahead"] == 1
    assert shown["private"]["ahead"] == 0
    assert shown["next"] == "sync-public"


def test_work_landed_elsewhere_shows_as_behind_after_the_fetch(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del github
    repos.land_elsewhere(repos.public_origin, "other.md")
    shown = _status(git_book, capsys)
    assert shown["public"]["behind"] == 1
    assert shown["public"]["ahead"] == 0


def test_the_fetch_moves_a_tag_origin_moved_and_drops_one_origin_deleted(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del github
    for tag in ("v0", "v0.0.1"):
        git(repos.public_origin, "tag", tag, "main")
    git(repos.public, "fetch", "-q", "--tags")
    moved = repos.land_elsewhere(repos.public_origin, "other.md")
    git(repos.public_origin, "tag", "-f", "v0", "main")
    git(repos.public_origin, "tag", "-d", "v0.0.1")
    _status(git_book, capsys)
    assert git(repos.public, "rev-parse", "v0") == moved
    assert git(repos.public, "tag", "--list") == "v0"


def test_no_fetch_reads_origin_main_as_last_fetched(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del github
    repos.land_elsewhere(repos.public_origin, "other.md")
    capsys.readouterr()
    git_book.sync_status(json_output=True, fetch=False)
    assert json.loads(capsys.readouterr().out)["public"]["behind"] == 0


def test_private_landed_elsewhere_without_public_means_repoint(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del github
    pinned = repos.pointer()
    landed = repos.land_elsewhere(repos.private_origin, "other.md")
    shown = _status(git_book, capsys)
    assert shown["pointer"] == {
        "pinned": pinned,
        "main_pinned": pinned,
        "private_main": landed,
        "stale": True,
    }
    assert shown["private"]["behind"] == 1
    assert shown["next"] == "repoint"


def test_both_landed_elsewhere_means_pull_not_repoint(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del github
    pinned = repos.pointer()
    landed = repos.land_both_elsewhere("other.md")
    shown = _status(git_book, capsys)
    assert shown["pointer"] == {
        "pinned": pinned,
        "main_pinned": landed,
        "private_main": landed,
        "stale": False,
    }
    assert shown["private"]["behind"] == 1
    assert shown["public"]["behind"] == 1
    assert shown["next"] == "pull"


def test_private_commits_off_the_working_branch_still_count_as_unlanded(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del github
    repos.on_branch(repos.private, WORKING)
    repos.commit(repos.private, "draft.md")
    repos.detach(repos.private, "origin/main")
    shown = _status(git_book, capsys)
    assert shown["private"]["branch"] is None
    assert shown["private"]["ahead"] == 1
    assert shown["next"] == "sync-private"


def test_an_open_pr_means_waiting_for_the_owner(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    repos.edit(repos.private, "notes.md")
    git_book.commit()
    pr = sync.PullRequest(12, "OPEN", "https://example.test/pull/12")
    github[Repo.PRIVATE] = sync.GitHubFacts(pr=pr, cd=RUN)
    shown = _status(git_book, capsys)
    assert shown["private"]["pr"] == {
        "number": 12,
        "state": "OPEN",
        "url": "https://example.test/pull/12",
        "head_sha": None,
    }
    assert shown["next"] == "wait-for-pr"


def test_a_failed_cd_run_is_reported(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del repos
    failed = sync.CdRun("failure", RUN.created, "https://example.test/run/2")
    github[Repo.PUBLIC] = sync.GitHubFacts(cd=failed)
    shown = _status(git_book, capsys)
    assert shown["public"]["cd"]["status"] == "failure"
    assert shown["next"] == "report-cd"


def test_gh_that_cannot_answer_is_marked_unknown(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del repos
    github[Repo.PUBLIC] = sync.GitHubFacts(known=False)
    shown = _status(git_book, capsys)
    assert shown["public"]["github"] is False
    assert shown["public"]["cd"] is None
    assert shown["next"] == "up-to-date"


def test_the_default_output_is_the_table(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    del github
    repos.edit(repos.public, "todo.md")
    capsys.readouterr()
    git_book.sync_status()
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].split() == ["private", "public"]
    assert lines[1].split() == ["branch", "(detached)", "main"]
    assert lines[4].split() == ["uncommitted", "0", "1"]
    assert f"matches private main ({repos.pointer()[:7]})" in lines[7]
    assert lines[8].startswith("next         commit")
    assert lines[-1] == "public cd    https://example.test/run/1"


def _merged_pr(
    book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    *,
    review_fix: str | None = None,
) -> str:
    """Private's working commit, squash merged as PR 1 with gh reporting it merged."""
    repos.edit(repos.private, "notes.md")
    book.commit()
    head = repos.squash_merge_pr(
        repos.private, repos.private_origin, 1, review_fix=review_fix
    )
    pr = sync.PullRequest(1, "MERGED", "https://example.test/pull/1", head)
    github[Repo.PRIVATE] = sync.GitHubFacts(pr=pr, cd=RUN)
    return head


def test_a_squash_merged_pr_means_finishing_it_not_landing_again(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    head = _merged_pr(git_book, repos, github)
    shown = _status(git_book, capsys)
    assert shown["private"]["ahead"] == 0
    assert shown["private"]["landed_by_pr"] == 1
    assert shown["private"]["pr"]["head_sha"] == head
    assert shown["next"] == "finish-pr"


def test_work_after_the_merged_pr_counts_as_ahead(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    _merged_pr(git_book, repos, github)
    repos.edit(repos.private, "later.md")
    git_book.commit()
    shown = _status(git_book, capsys)
    assert shown["private"]["ahead"] == 1
    assert shown["private"]["landed_by_pr"] == 1
    assert shown["next"] == "finish-pr"


def test_an_old_merged_pr_does_not_hide_new_work(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    _merged_pr(git_book, repos, github)
    repos.finish(repos.private)
    repos.edit(repos.private, "later.md")
    git_book.commit()
    shown = _status(git_book, capsys)
    assert shown["private"]["ahead"] == 1
    assert shown["private"]["landed_by_pr"] == 0
    assert shown["next"] == "sync-private"


def test_a_head_only_on_the_pr_ref_is_fetched(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    _merged_pr(git_book, repos, github, review_fix="fix.md")
    shown = _status(git_book, capsys)
    assert shown["private"]["ahead"] == 0
    assert shown["private"]["landed_by_pr"] == 1
    assert shown["next"] == "finish-pr"


def test_a_merged_head_not_fetched_holds_the_landing(
    git_book: bakefile.MyBakebook,
    repos: Repos,
    github: dict[Repo, sync.GitHubFacts],
    capsys: pytest.CaptureFixture[str],
) -> None:
    _merged_pr(git_book, repos, github, review_fix="fix.md")
    capsys.readouterr()
    git_book.sync_status(json_output=True, fetch=False)
    shown = json.loads(capsys.readouterr().out)
    assert shown["private"]["ahead"] == 1
    assert shown["private"]["landed_by_pr"] is None
    assert shown["next"] == "github-unknown"
