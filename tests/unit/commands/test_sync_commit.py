import pytest

from src.python import bakefile
from tests.unit.commands.sync_repos import TAG, WORKING, Repos


def test_commits_private_then_public_with_the_new_pointer(
    git_book: bakefile.MyBakebook, repos: Repos
) -> None:
    repos.edit(repos.private, "notes.md")
    repos.edit(repos.public, "README.md")
    git_book.commit()
    assert repos.branch(repos.private) == WORKING
    assert repos.branch(repos.public) == WORKING
    assert repos.subjects(repos.private)[0] == f"chore(wip): 1 file on {TAG}"
    assert repos.subjects(repos.public)[0] == f"chore(wip): 2 files on {TAG}"
    assert repos.pointer() == repos.head(repos.private)
    assert repos.uncommitted(repos.public) == ""


def test_public_gets_a_bump_when_the_pointer_is_its_only_change(
    git_book: bakefile.MyBakebook, repos: Repos
) -> None:
    repos.edit(repos.private, "notes.md")
    git_book.commit(message="feat: add notes")
    assert repos.subjects(repos.private)[0] == "feat: add notes"
    assert repos.subjects(repos.public)[0] == "chore: bump private"
    assert repos.files(repos.public) == ["private"]


def test_a_repo_with_no_changes_is_skipped(
    git_book: bakefile.MyBakebook, repos: Repos
) -> None:
    repos.edit(repos.public, "README.md")
    private_head = repos.head(repos.private)
    git_book.commit(message="docs: readme")
    assert repos.head(repos.private) == private_head
    assert repos.branches(repos.private) == {"main"}
    assert repos.subjects(repos.public)[0] == "docs: readme"


def test_nothing_to_commit_changes_nothing(
    git_book: bakefile.MyBakebook, repos: Repos
) -> None:
    public_head = repos.head(repos.public)
    git_book.commit()
    assert repos.head(repos.public) == public_head
    assert repos.branches(repos.public) == {"main"}
    assert repos.branch(repos.private) is None


def test_lists_the_files_it_commits(
    git_book: bakefile.MyBakebook, repos: Repos, capsys: pytest.CaptureFixture[str]
) -> None:
    repos.edit(repos.private, "notes.md")
    repos.edit(repos.public, "todo.md")
    git_book.commit()
    out = capsys.readouterr()
    text = out.out + out.err
    assert "notes.md" in text
    assert "todo.md" in text


def test_nothing_leaves_the_machine_without_push(
    git_book: bakefile.MyBakebook, repos: Repos
) -> None:
    repos.edit(repos.private, "notes.md")
    git_book.commit()
    assert repos.remote_branches(repos.private_origin) == {"main"}
    assert repos.remote_branches(repos.public_origin) == {"main"}


def test_push_sends_the_working_branch_in_both_repos(
    git_book: bakefile.MyBakebook, repos: Repos
) -> None:
    repos.edit(repos.private, "notes.md")
    git_book.commit(push=True)
    assert repos.remote_branches(repos.private_origin) == {"main", WORKING}
    assert repos.remote_branches(repos.public_origin) == {"main", WORKING}
    assert repos.subjects(repos.public_origin, WORKING)[0] == "chore: bump private"


def test_push_with_nothing_new_still_pushes_earlier_commits(
    git_book: bakefile.MyBakebook, repos: Repos
) -> None:
    repos.edit(repos.private, "notes.md")
    git_book.commit()
    git_book.commit(push=True)
    assert repos.remote_branches(repos.private_origin) == {"main", WORKING}
    assert repos.remote_branches(repos.public_origin) == {"main", WORKING}


def test_the_first_run_renames_an_old_working_branch(
    git_book: bakefile.MyBakebook, repos: Repos
) -> None:
    repos.on_branch(repos.private, "working")
    repos.commit(repos.private, "draft.md")
    repos.edit(repos.private, "notes.md")
    git_book.commit()
    assert repos.branches(repos.private) == {"main", WORKING}
    assert repos.subjects(repos.private)[1] == "add draft.md"


def test_the_first_run_keeps_uncommitted_changes_on_a_new_branch(
    git_book: bakefile.MyBakebook, repos: Repos
) -> None:
    repos.edit(repos.public, "README.md", "mine\n")
    git_book.commit()
    assert repos.branches(repos.public) == {"main", WORKING}
    assert (repos.public / "README.md").read_text() == "mine\n"
    assert repos.subjects(repos.public, "main") == repos.subjects(
        repos.public_origin, "main"
    )


def test_a_detached_private_is_put_back_on_its_working_branch(
    git_book: bakefile.MyBakebook, repos: Repos
) -> None:
    repos.on_branch(repos.private, WORKING)
    repos.commit(repos.private, "draft.md")
    repos.detach(repos.private)
    repos.edit(repos.private, "notes.md")
    git_book.commit()
    assert repos.branch(repos.private) == WORKING
    assert repos.subjects(repos.private)[:2] == [
        f"chore(wip): 1 file on {TAG}",
        "add draft.md",
    ]


def test_commits_only_on_a_detached_head_stop_the_run(
    git_book: bakefile.MyBakebook, repos: Repos
) -> None:
    repos.on_branch(repos.private, WORKING)
    repos.detach(repos.private)
    repos.commit(repos.private, "stranded.md")
    stranded = repos.head(repos.private)
    repos.edit(repos.private, "notes.md")
    with pytest.raises(SystemExit, match="detached"):
        git_book.commit()
    assert repos.head(repos.private) == stranded
    assert repos.branch(repos.private) is None
    assert repos.branches(repos.public) == {"main"}
