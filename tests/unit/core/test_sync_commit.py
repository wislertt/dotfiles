import pytest

from src.python.core import sync_commit
from src.python.core.sync import Repo, RepoSnapshot

TAG = "a1b2c3"
TARGET = "working-a1b2c3"


@pytest.mark.parametrize(
    ("staged", "given", "repo", "expected"),
    [
        (["a.md", "b.md"], None, Repo.PRIVATE, "chore(wip): 2 files on a1b2c3"),
        (["a.md"], None, Repo.PRIVATE, "chore(wip): 1 file on a1b2c3"),
        (["a.md"], "feat: add a", Repo.PRIVATE, "feat: add a"),
        (["private"], None, Repo.PUBLIC, "chore: bump private"),
        (["private"], "feat: add a", Repo.PUBLIC, "chore: bump private"),
        (["private", "a.md"], None, Repo.PUBLIC, "chore(wip): 2 files on a1b2c3"),
        (["private"], None, Repo.PRIVATE, "chore(wip): 1 file on a1b2c3"),
    ],
    ids=[
        "default",
        "one-file",
        "given",
        "pointer-only",
        "pointer-only-ignores-given",
        "pointer-and-more",
        "a-private-file-named-private",
    ],
)
def test_commit_message(
    staged: list[str], given: str | None, repo: Repo, expected: str
) -> None:
    assert sync_commit.commit_message(staged, TAG, given, repo=repo) == expected


def _snap(
    branch: str | None,
    branches: set[str],
    containing: set[str] | None = None,
) -> RepoSnapshot:
    return RepoSnapshot(
        branch=branch,
        branches=frozenset(branches),
        uncommitted=1,
        containing=frozenset(branches if containing is None else containing),
    )


@pytest.mark.parametrize(
    ("snap", "expected"),
    [
        (_snap(TARGET, {"main", TARGET}), sync_commit.BranchStep.STAY),
        (_snap("main", {"main", TARGET}), sync_commit.BranchStep.SWITCH),
        (_snap(None, {"main", TARGET}), sync_commit.BranchStep.SWITCH),
        (_snap("working", {"main", "working"}), sync_commit.BranchStep.RENAME),
        (_snap(None, {"main", "working"}), sync_commit.BranchStep.RENAME_AND_SWITCH),
        (_snap("main", {"main", "working"}), sync_commit.BranchStep.RENAME_AND_SWITCH),
        (_snap("main", {"main"}), sync_commit.BranchStep.CREATE),
        (_snap(None, set()), sync_commit.BranchStep.CREATE),
        (_snap("main", {"main", "working", TARGET}), sync_commit.BranchStep.SWITCH),
    ],
    ids=[
        "on-it",
        "from-main",
        "detached",
        "old-working-checked-out",
        "old-working-detached",
        "old-working-from-main",
        "first-run",
        "first-run-detached",
        "old-working-left-alone",
    ],
)
def test_branch_step(snap: RepoSnapshot, expected: sync_commit.BranchStep) -> None:
    assert sync_commit.branch_step(snap, TARGET) == expected


@pytest.mark.parametrize("existing", [TARGET, "working"])
def test_a_detached_head_with_commits_off_the_branch_is_not_left_behind(
    existing: str,
) -> None:
    snap = _snap(None, {"main", existing}, containing=set())
    with pytest.raises(sync_commit.StrandedCommitsError, match=existing):
        sync_commit.branch_step(snap, TARGET)


@pytest.mark.parametrize(
    ("branch", "containing"),
    [("main", set()), (None, {"origin/main"})],
    ids=["named-branch", "detached-on-a-landed-commit"],
)
def test_switching_is_safe_when_a_branch_still_holds_head(
    branch: str | None, containing: set[str]
) -> None:
    snap = _snap(branch, {"main", TARGET}, containing=containing)
    assert sync_commit.branch_step(snap, TARGET) == sync_commit.BranchStep.SWITCH
