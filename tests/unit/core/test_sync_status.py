from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from src.python.core import sync_status as sync
from src.python.core.sync import Repo, RepoSnapshot

MAIN = "a" * 40
OTHER = "b" * 40
WHEN = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)


def _repo(
    repo: Repo,
    *,
    uncommitted: int = 0,
    ahead: int = 0,
    behind: int = 0,
    landed_by_pr: int | None = 0,
    pr: str | None = None,
    cd: str | None = "success",
    known: bool = True,
) -> sync.RepoStatus:
    snapshot = RepoSnapshot(
        branch="working-a1b2c3",
        branches=frozenset({"main", "working-a1b2c3"}),
        uncommitted=uncommitted,
        containing=frozenset({"working-a1b2c3"}),
        ahead=ahead,
        landed_by_pr=landed_by_pr,
        behind=behind,
        main=MAIN,
        pinned=MAIN if repo is Repo.PUBLIC else None,
        main_pinned=MAIN if repo is Repo.PUBLIC else None,
    )
    github = sync.GitHubFacts(
        pr=sync.PullRequest(7, pr, "https://example.test/pull/7") if pr else None,
        cd=sync.CdRun(cd, WHEN, "https://example.test/run/1") if cd else None,
        known=known,
    )
    return sync.RepoStatus(repo, snapshot, github)


def _status(
    private: sync.RepoStatus | None = None,
    public: sync.RepoStatus | None = None,
    pinned: str = MAIN,
    main_pinned: str = MAIN,
) -> sync.Status:
    public = public or _repo(Repo.PUBLIC)
    snapshot = replace(public.snapshot, pinned=pinned, main_pinned=main_pinned)
    return sync.Status(
        public=replace(public, snapshot=snapshot),
        private=private or _repo(Repo.PRIVATE),
    )


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (_status(), sync.NextStep.UP_TO_DATE),
        (_status(private=_repo(Repo.PRIVATE, uncommitted=1)), sync.NextStep.COMMIT),
        (_status(public=_repo(Repo.PUBLIC, uncommitted=2)), sync.NextStep.COMMIT),
        (_status(private=_repo(Repo.PRIVATE, ahead=1)), sync.NextStep.SYNC_PRIVATE),
        (
            _status(
                public=_repo(Repo.PUBLIC, ahead=1), pinned=OTHER, main_pinned=OTHER
            ),
            sync.NextStep.REPOINT,
        ),
        (_status(main_pinned=OTHER), sync.NextStep.REPOINT),
        (
            _status(public=_repo(Repo.PUBLIC, behind=1), pinned=OTHER),
            sync.NextStep.PULL,
        ),
        (
            _status(public=_repo(Repo.PUBLIC, ahead=1), main_pinned=OTHER),
            sync.NextStep.SYNC_PUBLIC,
        ),
        (_status(private=_repo(Repo.PRIVATE, behind=1)), sync.NextStep.PULL),
        (_status(public=_repo(Repo.PUBLIC, ahead=1)), sync.NextStep.SYNC_PUBLIC),
        (_status(public=_repo(Repo.PUBLIC, cd="in_progress")), sync.NextStep.WATCH_CD),
        (_status(private=_repo(Repo.PRIVATE, cd="queued")), sync.NextStep.WATCH_CD),
        (_status(private=_repo(Repo.PRIVATE, cd="failure")), sync.NextStep.REPORT_CD),
        (_status(public=_repo(Repo.PUBLIC, cd="cancelled")), sync.NextStep.REPORT_CD),
        (_status(public=_repo(Repo.PUBLIC, cd=None)), sync.NextStep.UP_TO_DATE),
        (
            _status(private=_repo(Repo.PRIVATE, pr="OPEN", ahead=1)),
            sync.NextStep.WAIT_FOR_PR,
        ),
        (
            _status(public=_repo(Repo.PUBLIC, pr="OPEN", ahead=1)),
            sync.NextStep.WAIT_FOR_PR,
        ),
        (
            _status(private=_repo(Repo.PRIVATE, pr="MERGED", ahead=1)),
            sync.NextStep.SYNC_PRIVATE,
        ),
        (_status(private=_repo(Repo.PRIVATE, pr="CLOSED")), sync.NextStep.UP_TO_DATE),
        (
            _status(private=_repo(Repo.PRIVATE, pr="MERGED", landed_by_pr=2)),
            sync.NextStep.FINISH_PR,
        ),
        (
            _status(public=_repo(Repo.PUBLIC, pr="MERGED", landed_by_pr=1)),
            sync.NextStep.FINISH_PR,
        ),
        (
            _status(private=_repo(Repo.PRIVATE, pr="MERGED", behind=1)),
            sync.NextStep.PULL,
        ),
        (
            _status(private=_repo(Repo.PRIVATE, ahead=1, known=False)),
            sync.NextStep.GITHUB_UNKNOWN,
        ),
        (
            _status(public=_repo(Repo.PUBLIC, pr="MERGED", ahead=1, landed_by_pr=None)),
            sync.NextStep.GITHUB_UNKNOWN,
        ),
        (_status(public=_repo(Repo.PUBLIC, known=False)), sync.NextStep.UP_TO_DATE),
    ],
    ids=[
        "up-to-date",
        "dirty-private",
        "dirty-public",
        "private-ahead",
        "stale-pointer",
        "main-pins-an-old-private",
        "landed-elsewhere",
        "repointed-locally",
        "private-behind",
        "public-ahead",
        "cd-in-progress",
        "cd-queued",
        "cd-failed",
        "cd-cancelled",
        "no-cd-run-known",
        "open-pr-in-private",
        "open-pr-in-public",
        "merged-pr-lands-next",
        "closed-pr-ignored",
        "merged-pr-in-private-finishes",
        "merged-pr-in-public-finishes",
        "old-merged-pr-ignored",
        "unlanded-work-with-gh-unknown",
        "unlanded-work-with-merged-head-unknown",
        "gh-unknown-with-nothing-to-land",
    ],
)
def test_next_step(status: sync.Status, expected: sync.NextStep) -> None:
    assert sync.next_step(status) is expected


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (
            _status(private=_repo(Repo.PRIVATE, uncommitted=1, ahead=1), pinned=OTHER),
            sync.NextStep.COMMIT,
        ),
        (
            _status(private=_repo(Repo.PRIVATE, ahead=1, pr="OPEN"), pinned=OTHER),
            sync.NextStep.WAIT_FOR_PR,
        ),
        (
            _status(
                private=_repo(Repo.PRIVATE, landed_by_pr=1),
                public=_repo(Repo.PUBLIC, pr="OPEN"),
            ),
            sync.NextStep.WAIT_FOR_PR,
        ),
        (
            _status(
                private=_repo(Repo.PRIVATE, ahead=1, landed_by_pr=1, pr="MERGED"),
                pinned=OTHER,
            ),
            sync.NextStep.FINISH_PR,
        ),
        (
            _status(private=_repo(Repo.PRIVATE, ahead=1), pinned=OTHER),
            sync.NextStep.SYNC_PRIVATE,
        ),
        (
            _status(
                public=_repo(Repo.PUBLIC, ahead=1, cd="failure"),
                pinned=OTHER,
                main_pinned=OTHER,
            ),
            sync.NextStep.REPOINT,
        ),
        (
            _status(public=_repo(Repo.PUBLIC, ahead=1, cd="failure")),
            sync.NextStep.SYNC_PUBLIC,
        ),
        (
            _status(public=_repo(Repo.PUBLIC, ahead=1, behind=1)),
            sync.NextStep.SYNC_PUBLIC,
        ),
        (
            _status(public=_repo(Repo.PUBLIC, behind=1, cd="in_progress")),
            sync.NextStep.PULL,
        ),
        (
            _status(
                private=_repo(Repo.PRIVATE, cd="failure"),
                public=_repo(Repo.PUBLIC, cd="in_progress"),
            ),
            sync.NextStep.WATCH_CD,
        ),
    ],
    ids=[
        "commit-before-anything",
        "open-pr-before-landing",
        "open-pr-before-finishing",
        "finish-before-landing",
        "private-before-repoint",
        "repoint-before-public",
        "public-before-cd",
        "landing-before-pull",
        "pull-before-cd",
        "watch-before-report",
    ],
)
def test_the_first_matching_rule_wins(
    status: sync.Status, expected: sync.NextStep
) -> None:
    assert sync.next_step(status) is expected


def test_status_from_snapshots_pairs_each_repo_with_its_github_facts() -> None:
    private, public = _repo(Repo.PRIVATE), _repo(Repo.PUBLIC, ahead=1)
    status = sync.Status.from_snapshots(
        {Repo.PRIVATE: private.snapshot, Repo.PUBLIC: public.snapshot},
        {Repo.PUBLIC: public.github},
    )
    assert status.public == public
    assert status.private == replace(private, github=sync.GitHubFacts(known=False))
    assert status.private_main == MAIN


def test_without_private_checked_out_only_public_counts() -> None:
    public = _repo(Repo.PUBLIC, ahead=1)
    status = sync.Status.from_snapshots(
        {Repo.PUBLIC: public.snapshot}, {Repo.PUBLIC: public.github}
    )
    assert status.private is None
    assert status.pointer_stale is None
    assert sync.next_step(status) is sync.NextStep.SYNC_PUBLIC


def test_parse_pull_request_reads_the_newest() -> None:
    text = (
        '[{"number":12,"state":"MERGED","url":"https://example.test/pull/12",'
        f'"headRefOid":"{OTHER}"}},'
        '{"number":3,"state":"MERGED","url":"https://example.test/pull/3"}]'
    )
    assert sync.parse_pull_request(text) == sync.PullRequest(
        12, "MERGED", "https://example.test/pull/12", OTHER
    )


@pytest.mark.parametrize("text", ["[]", ""])
def test_parse_pull_request_finds_none(text: str) -> None:
    assert sync.parse_pull_request(text) is None


@pytest.mark.parametrize(
    ("status", "conclusion", "expected"),
    [("completed", "failure", "failure"), ("in_progress", "", "in_progress")],
    ids=["completed", "running"],
)
def test_parse_cd_run(status: str, conclusion: str, expected: str) -> None:
    text = (
        f'[{{"status":"{status}","conclusion":"{conclusion}",'
        '"createdAt":"2026-12-15T12:00:00Z","url":"https://example.test/run/1"}]'
    )
    assert sync.parse_cd_run(text) == sync.CdRun(
        expected, WHEN, "https://example.test/run/1"
    )


@pytest.mark.parametrize("text", ["[]", ""])
def test_parse_cd_run_finds_none(text: str) -> None:
    assert sync.parse_cd_run(text) is None


def test_table() -> None:
    status = _status(
        private=_repo(Repo.PRIVATE, ahead=2, pr="OPEN"),
        public=_repo(Repo.PUBLIC, uncommitted=1, cd="failure"),
        pinned=OTHER,
        main_pinned=OTHER,
    )
    now = datetime(2026, 12, 15, 15, 30, tzinfo=UTC)
    assert sync.table(status, now) == (
        "             private          public\n"
        "branch       working-a1b2c3   working-a1b2c3\n"
        "ahead        2                0\n"
        "behind       0                0\n"
        "uncommitted  0                1\n"
        "pr           #7 open          -\n"
        "cd on main   success, 3h ago  failure, 3h ago\n"
        "pointer      stale: public pins bbbbbbb, private main is aaaaaaa\n"
        "next         commit: run `bake -g commit`\n"
        "\n"
        "private pr   https://example.test/pull/7\n"
        "private cd   https://example.test/run/1\n"
        "public cd    https://example.test/run/1"
    )


def test_table_without_private_or_gh() -> None:
    public = _repo(Repo.PUBLIC, behind=1)
    snapshot = replace(public.snapshot, branch=None)
    status = sync.Status(
        public=sync.RepoStatus(Repo.PUBLIC, snapshot, sync.GitHubFacts(known=False))
    )
    assert sync.table(status, WHEN) == (
        "             private          public\n"
        "branch       not checked out  (detached)\n"
        "ahead        -                0\n"
        "behind       -                1\n"
        "uncommitted  -                0\n"
        "pr           -                ? (gh did not answer)\n"
        "cd on main   -                ? (gh did not answer)\n"
        "pointer      unknown: private is not checked out\n"
        "next         bring main back: run /dotfiles-sync"
    )


def test_table_resumes_an_open_pr() -> None:
    status = _status(public=_repo(Repo.PUBLIC, ahead=1, pr="OPEN"))
    assert sync.table(status, WHEN).splitlines()[8] == (
        "next         merge the open PR once CI passes: run /dotfiles-sync"
    )


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [(-5, "0s"), (42, "42s"), (60, "1m"), (7199, "1h"), (3 * 86400 + 5, "3d")],
)
def test_age(seconds: int, expected: str) -> None:
    assert sync.age(WHEN, WHEN + timedelta(seconds=seconds)) == expected
