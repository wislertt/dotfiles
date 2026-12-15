import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import Enum, StrEnum

from src.python.core.sync import Repo, RepoSnapshot


class NextStep(Enum):
    COMMIT = "commit"
    WAIT_FOR_PR = "wait-for-pr"
    FINISH_PR = "finish-pr"
    GITHUB_UNKNOWN = "github-unknown"
    SYNC_PRIVATE = "sync-private"
    REPOINT = "repoint"
    SYNC_PUBLIC = "sync-public"
    PULL = "pull"
    WATCH_CD = "watch-cd"
    REPORT_CD = "report-cd"
    UP_TO_DATE = "up-to-date"


class PrState(StrEnum):
    """gh's PR states."""

    OPEN = "OPEN"
    MERGED = "MERGED"
    CLOSED = "CLOSED"


# gh's run status before it completes, and the conclusions that count as a pass
CD_RUNNING = frozenset({"queued", "in_progress", "waiting", "requested", "pending"})
CD_PASSED = frozenset({"success", "skipped", "neutral"})


@dataclass(frozen=True)
class PullRequest:
    number: int
    state: str  # a PrState
    url: str
    head_sha: str | None = None


@dataclass(frozen=True)
class CdRun:
    status: str  # gh's conclusion once completed, else its status
    created: datetime
    url: str

    @property
    def running(self) -> bool:
        return self.status in CD_RUNNING

    @property
    def failed(self) -> bool:
        return not self.running and self.status not in CD_PASSED


@dataclass(frozen=True)
class GitHubFacts:
    pr: PullRequest | None = None
    cd: CdRun | None = None
    known: bool = True  # False when gh could not answer, so None means unknown


@dataclass(frozen=True)
class RepoStatus:
    repo: Repo
    snapshot: RepoSnapshot
    github: GitHubFacts


@dataclass(frozen=True)
class Status:
    public: RepoStatus
    private: RepoStatus | None = None  # None when the submodule is not checked out

    @classmethod
    def from_snapshots(
        cls,
        snapshots: Mapping[Repo, RepoSnapshot],
        github: Mapping[Repo, GitHubFacts],
    ) -> Status:
        statuses = {
            repo: RepoStatus(repo, snap, github.get(repo, GitHubFacts(known=False)))
            for repo, snap in snapshots.items()
        }
        return cls(public=statuses[Repo.PUBLIC], private=statuses.get(Repo.PRIVATE))

    @property
    def repos(self) -> list[RepoStatus]:
        return [r for r in (self.private, self.public) if r is not None]

    @property
    def pinned(self) -> str | None:
        """The private commit public's HEAD records."""
        return self.public.snapshot.pinned

    @property
    def main_pinned(self) -> str | None:
        """The private commit public's origin/main records."""
        return self.public.snapshot.main_pinned

    @property
    def private_main(self) -> str | None:
        return self.private.snapshot.main if self.private else None

    @property
    def landing_pin(self) -> str | None:
        """The pin main will hold: HEAD's when public has work to land, else main's own."""
        return self.pinned if self.public.snapshot.ahead else self.main_pinned

    @property
    def pointer_stale(self) -> bool | None:
        if not self.landing_pin or not self.private_main:
            return None
        return self.landing_pin != self.private_main


def next_step(status: Status) -> NextStep:
    """The fixed rule: the first match wins."""
    snaps = [r.snapshot for r in status.repos]
    if any(snap.uncommitted for snap in snaps):
        return NextStep.COMMIT
    if any(r.github.pr and r.github.pr.state == PrState.OPEN for r in status.repos):
        return NextStep.WAIT_FOR_PR
    if any(snap.landed_by_pr for snap in snaps):
        return NextStep.FINISH_PR
    # unlanded work may be a merged PR in disguise, so landing it waits for gh
    if any(
        r.snapshot.ahead and (not r.github.known or r.snapshot.landed_by_pr is None)
        for r in status.repos
    ):
        return NextStep.GITHUB_UNKNOWN
    if status.private and status.private.snapshot.ahead:
        return NextStep.SYNC_PRIVATE
    if status.pointer_stale:
        return NextStep.REPOINT
    if status.public.snapshot.ahead:
        return NextStep.SYNC_PUBLIC
    if any(snap.behind for snap in snaps):
        return NextStep.PULL
    runs = [r.github.cd for r in status.repos if r.github.cd]
    if any(run.running for run in runs):
        return NextStep.WATCH_CD
    if any(run.failed for run in runs):
        return NextStep.REPORT_CD
    return NextStep.UP_TO_DATE


def parse_pull_request(text: str) -> PullRequest | None:
    """The newest PR from `gh pr list --json number,state,url,headRefOid`."""
    prs = json.loads(text or "[]")
    if not prs:
        return None
    pr = prs[0]
    return PullRequest(pr["number"], pr["state"], pr["url"], pr.get("headRefOid"))


def parse_cd_run(text: str) -> CdRun | None:
    """The newest run from `gh run list --json status,conclusion,createdAt,url`."""
    runs = json.loads(text or "[]")
    if not runs:
        return None
    run = runs[0]
    return CdRun(
        run["conclusion"] if run["status"] == "completed" else run["status"],
        datetime.fromisoformat(run["createdAt"]),
        run["url"],
    )


def age(created: datetime, now: datetime) -> str:
    seconds = max(0, int((now - created).total_seconds()))
    for unit, size in (("d", 86400), ("h", 3600), ("m", 60)):
        if seconds >= size:
            return f"{seconds // size}{unit}"
    return f"{seconds}s"


def _repo_json(status: RepoStatus, now: datetime) -> dict[str, object]:
    snap = status.snapshot
    pr = status.github.pr
    cd = status.github.cd
    return {
        "branch": snap.branch,
        "ahead": snap.ahead,
        "behind": snap.behind,
        "landed_by_pr": snap.landed_by_pr,
        "uncommitted": snap.uncommitted,
        "pr": pr
        and {
            "number": pr.number,
            "state": pr.state,
            "url": pr.url,
            "head_sha": pr.head_sha,
        },
        "cd": cd
        and {
            "status": cd.status,
            "created_at": cd.created.isoformat(),
            "age": age(cd.created, now),
            "url": cd.url,
        },
        "github": status.github.known,
    }


def to_json(
    status: Status, now: datetime, working_branch: str | None = None
) -> dict[str, object]:
    return {
        "working_branch": working_branch,
        "private": status.private and _repo_json(status.private, now),
        "public": _repo_json(status.public, now),
        "pointer": {
            "pinned": status.pinned,
            "main_pinned": status.main_pinned,
            "private_main": status.private_main,
            "stale": status.pointer_stale,
        },
        "next": next_step(status).value,
    }


_NEXT_TEXT = {
    NextStep.COMMIT: "commit: run `bake -g commit`",
    NextStep.WAIT_FOR_PR: "merge the open PR once CI passes: run /dotfiles-sync",
    NextStep.FINISH_PR: "finish the merged PR: run /dotfiles-sync",
    NextStep.GITHUB_UNKNOWN: "rerun once gh answers, since a merged PR may hold the work",
    NextStep.SYNC_PRIVATE: "sync private: run /dotfiles-sync",
    NextStep.REPOINT: "repoint public at private main: run /dotfiles-sync",
    NextStep.SYNC_PUBLIC: "sync public: run /dotfiles-sync",
    NextStep.PULL: "bring main back: run /dotfiles-sync",
    NextStep.WATCH_CD: "watch the CD run",
    NextStep.REPORT_CD: "report the failed CD run",
    NextStep.UP_TO_DATE: "up to date",
}
_UNKNOWN = "? (gh did not answer)"
_LABEL_WIDTH = 13


def _cells(status: RepoStatus | None, now: datetime) -> list[str]:
    if status is None:
        return ["not checked out", "-", "-", "-", "-", "-"]
    snap = status.snapshot
    pr, cd = status.github.pr, status.github.cd
    known = status.github.known
    return [
        snap.branch or "(detached)",
        str(snap.ahead),
        str(snap.behind),
        str(snap.uncommitted),
        (f"#{pr.number} {pr.state.lower()}" if pr else "-") if known else _UNKNOWN,
        (f"{cd.status}, {age(cd.created, now)} ago" if cd else "-")
        if known
        else _UNKNOWN,
    ]


def _pointer_text(status: Status) -> str:
    pinned = (status.landing_pin or "")[:7]
    main = (status.private_main or "")[:7]
    if status.private is None:
        return "unknown: private is not checked out"
    if status.pointer_stale is None:
        return "unknown: no pin or no private main"
    if status.pointer_stale:
        return f"stale: public pins {pinned}, private main is {main}"
    return f"matches private main ({main})"


def table(status: Status, now: datetime) -> str:
    """The owner's view: one column per repo, then the pointer, the next step and the links."""
    labels = ["branch", "ahead", "behind", "uncommitted", "pr", "cd on main"]
    private = _cells(status.private, now)
    public = _cells(status.public, now)
    width = max(len(cell) for cell in ["private", *private]) + 2
    rows = [f"{'':{_LABEL_WIDTH}}{'private':{width}}public"]
    rows += [
        f"{label:{_LABEL_WIDTH}}{left:{width}}{right}"
        for label, left, right in zip(labels, private, public, strict=True)
    ]
    rows.append(f"{'pointer':{_LABEL_WIDTH}}{_pointer_text(status)}")
    rows.append(f"{'next':{_LABEL_WIDTH}}{_NEXT_TEXT[next_step(status)]}")
    links = [
        f"{f'{each.repo.value} {kind}':{_LABEL_WIDTH}}{link.url}"
        for each in status.repos
        for kind, link in (("pr", each.github.pr), ("cd", each.github.cd))
        if link
    ]
    return "\n".join([*rows, "", *links] if links else rows)
