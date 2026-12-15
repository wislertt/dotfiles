from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

POINTER = "private"  # public's gitlink to the private companion
WORKING_PREFIX = "working-"

# Runs git with these arguments in one repo and returns its stdout, "" when git fails
Git = Callable[..., str]


class Repo(Enum):
    """The two repos sync handles, private first so public records the private commit just made."""

    PRIVATE = "private"
    PUBLIC = "public"


@dataclass(frozen=True)
class RepoSnapshot:
    """One repo's git facts, read once so the commit plan and the status are pure."""

    branch: str | None  # None when HEAD is detached
    branches: frozenset[str]
    uncommitted: int
    containing: frozenset[str]  # local and remote branches that already hold HEAD
    ahead: int = 0  # unlanded commits, on HEAD or the working branch
    landed_by_pr: int | None = 0  # None when the merged PR's head is not here
    behind: int = 0
    main: str | None = None  # origin/main as last fetched
    pinned: str | None = None  # the private commit HEAD records, public only
    main_pinned: str | None = None  # the private commit origin/main records


def working_branch(tag: str) -> str:
    return f"{WORKING_PREFIX}{tag}"


def _lines(text: str) -> list[str]:
    return [line for line in text.splitlines() if line.strip()]


def _count(text: str) -> int:
    return int(text.strip() or 0)


def _gitlink(entry: str) -> str | None:
    """The commit in an `ls-tree` line, when the entry is a submodule."""
    fields = entry.split()
    return fields[2] if len(fields) >= 3 and fields[1] == "commit" else None


def read_snapshot(
    git: Git, working: str | None = None, merged_head: str | None = None
) -> RepoSnapshot:
    """Commits `merged_head` (a merged PR's head) holds count as landed, not ahead."""
    heads = ("--format=%(refname:short)", "refs/heads")
    branches = frozenset(_lines(git("for-each-ref", *heads)))
    # commits on the working branch count even when HEAD is detached or on main
    tips = ["HEAD", *([working] if working in branches else [])]
    off_main = _count(git("rev-list", "--count", *tips, "^origin/main"))
    known_head = bool(
        merged_head
        and git("rev-parse", "--verify", "--quiet", f"{merged_head}^{{commit}}")
    )
    ahead = (
        _count(git("rev-list", "--count", *tips, "^origin/main", f"^{merged_head}"))
        if known_head
        else off_main
    )
    landed_by_pr = None if merged_head and not known_head else off_main - ahead
    return RepoSnapshot(
        branch=git("symbolic-ref", "--quiet", "--short", "HEAD").strip() or None,
        branches=branches,
        uncommitted=len(_lines(git("status", "--porcelain"))),
        containing=frozenset(
            _lines(git("for-each-ref", "--contains=HEAD", *heads, "refs/remotes"))
        ),
        ahead=ahead,
        landed_by_pr=landed_by_pr,
        behind=_count(git("rev-list", "--count", "origin/main", "^HEAD")),
        main=git("rev-parse", "--verify", "--quiet", "origin/main").strip() or None,
        pinned=_gitlink(git("ls-tree", "HEAD", "--", POINTER)),
        main_pinned=_gitlink(git("ls-tree", "origin/main", "--", POINTER)),
    )
