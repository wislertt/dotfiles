from collections.abc import Sequence
from enum import Enum

from src.python.core.sync import POINTER, Repo, RepoSnapshot

OLD_BRANCH = "working"  # the one branch every machine shared before working-<tag>


class BranchStep(Enum):
    STAY = "stay"
    SWITCH = "switch"
    RENAME = "rename"
    RENAME_AND_SWITCH = "rename and switch"
    CREATE = "create"


class StrandedCommitsError(Exception):
    """A detached HEAD holds commits its branch lacks, so switching would leave them behind."""


def branch_step(snap: RepoSnapshot, target: str) -> BranchStep:
    """How to get onto the working branch without discarding anything."""
    if snap.branch == target:
        return BranchStep.STAY
    if target in snap.branches:
        _check_not_stranded(snap, target)
        return BranchStep.SWITCH
    if OLD_BRANCH in snap.branches:
        if snap.branch == OLD_BRANCH:
            return BranchStep.RENAME
        _check_not_stranded(snap, OLD_BRANCH)
        return BranchStep.RENAME_AND_SWITCH
    return BranchStep.CREATE


def _check_not_stranded(snap: RepoSnapshot, branch: str) -> None:
    if snap.branch is None and not snap.containing:
        raise StrandedCommitsError(
            f"HEAD is detached at commits no branch has; put them on a branch before moving to {branch}"
        )


def commit_message(
    staged: Sequence[str], tag: str, given: str | None, *, repo: Repo
) -> str:
    if repo is Repo.PUBLIC and list(staged) == [POINTER]:
        return "chore: bump private"
    if given:
        return given
    count = len(staged)
    return f"chore(wip): {count} file{'' if count == 1 else 's'} on {tag}"
