import os
import re
import shutil
import subprocess
from collections.abc import Callable, Generator, Iterator
from contextlib import AbstractContextManager, contextmanager
from pathlib import Path
from unittest.mock import patch

import pytest

from src.python import bakefile
from src.python.commands import global_skills, machine
from src.python.core import repo_links, signing
from src.python.core.skills import Skill, ToolSkill
from tests.unit.conftest import FakeCtx, run_steps

GRILLING = Skill("mattpocock/skills/skills/productivity/grilling#^1.3.0")
TDD = Skill("mattpocock/skills/skills/engineering/tdd#^1.3.0")
REPO = "someone/widgets"
LIBRARY = ".local/share/dotfiles/skill-library/.agents/skills"
GIT_LOCATION = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_COMMON_DIR",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
)


@pytest.fixture
def home(
    fake_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """A temp HOME whose library holds grilling and tdd, with no repo cloned yet."""
    del fake_repo
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(home / ".gitconfig"))
    monkeypatch.setenv(machine.NAME_VAR, "test-mac")
    for name in ("grilling", "tdd"):
        _add_to_library(home, name)
    with (
        patch.object(bakefile.MyBakebook, "_assert_dotfiles_readiness"),
        patch.object(
            bakefile.MyBakebook, "_global_skills_audit_failures", return_value=[]
        ),
        patch.object(signing.SigningKey, "for_this_machine"),
        patch.object(
            bakefile.MyBakebook, "_get_global_skills", return_value={GRILLING, TDD}
        ),
        patch.object(bakefile.MyBakebook, "_get_tool_skills", return_value=set()),
        patch.object(bakefile.MyBakebook, "_get_own_skills", return_value=set()),
        patch.object(bakefile.MyBakebook, "_get_user_level_skills", return_value=set()),
    ):
        yield home


def _add_to_library(home: Path, name: str) -> None:
    folder = home / LIBRARY / name
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\n---\n")


def _git(repo: Path, *args: str) -> str:
    identity = ["-c", "user.name=t", "-c", "user.email=t@example.com"]
    env = {k: v for k, v in os.environ.items() if k not in GIT_LOCATION}
    return subprocess.run(
        ["git", "-C", str(repo), *identity, *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    ).stdout


def _clone(home: Path, key: str = REPO, files: tuple[str, ...] = ()) -> Path:
    repo = home / "vault/repos" / key
    repo.mkdir(parents=True)
    _git(repo, "init", "-q", "-b", "main")
    for file in ("README.md", *files):
        (repo / file).parent.mkdir(parents=True, exist_ok=True)
        (repo / file).write_text("committed\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


@contextmanager
def _listed(links: dict[str, set[str]]) -> Generator[None]:
    with patch.object(bakefile.MyBakebook, "_get_repo_links", return_value=links):
        yield


def _apply(bakebook: bakefile.MyBakebook, links: dict[str, set[str]]) -> list[str]:
    """Applies with this list and returns the warnings."""
    with _listed(links), patch.object(global_skills, "console") as console:
        bakebook._apply()
    return [c.args[0] for c in console.warning.call_args_list]


def _links(repo: Path) -> dict[str, str]:
    """Every link in the repo's two skills folders, by path, with its target."""
    return {
        str(entry.relative_to(repo)): str(entry.readlink())
        for folder in (".agents/skills", ".claude/skills")
        if (repo / folder).is_dir() and not (repo / folder).is_symlink()
        for entry in sorted((repo / folder).iterdir())
        if entry.is_symlink()
    }


def _exclude(repo: Path) -> Path:
    return repo / ".git/info/exclude"


def _excluded(repo: Path) -> list[str]:
    return [line for line in _exclude(repo).read_text().splitlines() if line[:1] == "/"]


def _linked(home: Path, *names: str) -> dict[str, str]:
    return {f".agents/skills/{n}": str(home / LIBRARY / n) for n in names} | {
        f".claude/skills/{n}": f"../../.agents/skills/{n}" for n in names
    }


def test_a_listed_skill_is_linked_and_leaves_no_trace_in_git(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    repo = _clone(home)
    worktree = home / "worktree"
    _git(repo, "worktree", "add", "-q", str(worktree))
    assert _apply(bakebook, {REPO: {"tdd"}}) == []
    assert _links(repo) == _linked(home, "tdd")
    assert not (repo / ".claude/skills").is_symlink()
    assert (repo / ".claude/skills/tdd/SKILL.md").is_file()
    assert _git(repo, "status", "--porcelain") == ""
    assert _git(worktree, "status", "--porcelain") == ""


def test_a_claude_folder_that_is_the_agents_folder_gets_one_link_per_skill(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    repo = _clone(home, files=(".agents/skills/own/SKILL.md",))
    (repo / ".claude").mkdir()
    (repo / ".claude/skills").symlink_to("../.agents/skills")
    assert _apply(bakebook, {REPO: {"tdd"}}) == []
    assert _links(repo) == {".agents/skills/tdd": str(home / LIBRARY / "tdd")}
    assert _excluded(repo) == ["/.agents/skills/tdd"]


def test_a_second_apply_changes_nothing_and_the_owners_exclude_lines_survive(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    repo = _clone(home)
    _exclude(repo).write_text("# mine\n*.log")
    links = {REPO: {"grilling", "tdd"}}
    _apply(bakebook, links)
    first = (_exclude(repo).read_bytes(), _links(repo))
    stamp = _exclude(repo).stat().st_mtime_ns
    _apply(bakebook, links)
    assert (_exclude(repo).read_bytes(), _links(repo)) == first
    assert _exclude(repo).stat().st_mtime_ns == stamp
    with _exclude(repo).open("a") as file:
        file.write("after\n")
    _apply(bakebook, {REPO: {"tdd"}})
    text = _exclude(repo).read_text()
    assert text.startswith("# mine\n*.log\n")
    assert text.endswith("after\n")
    assert _excluded(repo) == ["/.agents/skills/tdd", "/.claude/skills/tdd"]
    _apply(bakebook, {})
    assert _exclude(repo).read_text() == "# mine\n*.log\nafter\n"


def test_a_correct_link_already_there_is_adopted_and_later_removed(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    repo = _clone(home)
    (repo / ".agents/skills").mkdir(parents=True)
    (repo / ".agents/skills/tdd").symlink_to(home / LIBRARY / "tdd")
    assert _apply(bakebook, {REPO: {"tdd"}}) == []
    _apply(bakebook, {})
    assert _links(repo) == {}


def test_dropping_a_skill_or_a_repo_removes_only_the_recorded_links(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    repo, other = _clone(home), _clone(home, "someone/gadgets")
    _apply(bakebook, {REPO: {"grilling", "tdd"}, "someone/gadgets": {"tdd"}})
    hand_made = other / ".agents/skills/grilling"
    hand_made.symlink_to(home / LIBRARY / "grilling")
    _apply(bakebook, {REPO: {"tdd"}})
    assert _links(repo) == _linked(home, "tdd")
    assert _excluded(repo) == ["/.agents/skills/tdd", "/.claude/skills/tdd"]
    assert _links(other) == {
        ".agents/skills/grilling": str(home / LIBRARY / "grilling")
    }
    assert _excluded(other) == []


def _commit_a_skill(home: Path, repo: Path) -> None:
    (repo / ".agents/skills/tdd").mkdir(parents=True)
    (repo / ".agents/skills/tdd/SKILL.md").write_text("theirs\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "skill")


def _commit_the_same_link(home: Path, repo: Path) -> None:
    (repo / ".agents/skills").mkdir(parents=True)
    (repo / ".agents/skills/tdd").symlink_to(home / LIBRARY / "tdd")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "link")


def _real_folder(home: Path, repo: Path) -> None:
    (repo / ".claude/skills/tdd").mkdir(parents=True)
    (repo / ".claude/skills/tdd/SKILL.md").write_text("theirs\n")


def _foreign_link(home: Path, repo: Path) -> None:
    (repo / ".agents/skills").mkdir(parents=True)
    (repo / ".agents/skills/tdd").symlink_to(home / "elsewhere")


def _folder_outside(home: Path, repo: Path) -> None:
    (home / "outside").mkdir()
    (repo / ".agents").symlink_to(home / "outside")


def _state(repo: Path) -> list[tuple[str, str]]:
    return sorted(
        (
            str(entry.relative_to(repo)),
            str(entry.readlink())
            if entry.is_symlink()
            else (entry.read_text() if entry.is_file() else ""),
        )
        for entry in repo.rglob("*")
        if ".git" not in entry.parts
    )


@pytest.mark.parametrize(
    ("occupy", "why"),
    [
        (_commit_a_skill, "is committed"),
        (_commit_the_same_link, "is committed"),
        (_real_folder, "is a real file or folder"),
        (_foreign_link, "links elsewhere"),
        (_folder_outside, "leads outside the repo"),
    ],
)
def test_what_is_already_there_survives_and_is_named(
    bakebook: bakefile.MyBakebook,
    home: Path,
    occupy: Callable[[Path, Path], None],
    why: str,
) -> None:
    repo = _clone(home)
    occupy(home, repo)
    before = _state(repo)
    (warning,) = _apply(bakebook, {REPO: {"tdd"}})
    assert f"skill tdd into {REPO}" in warning and why in warning
    assert _state(repo) == before
    assert not _exclude(repo).exists() or _excluded(repo) == []
    with _listed({REPO: {"tdd"}}):
        (failure,) = bakebook._global_skills_failures()
    assert f"skill tdd is not linked into {REPO}" in failure and why in failure
    _apply(bakebook, {})
    assert _state(repo) == before


@pytest.mark.parametrize("committed", [True, False])
def test_removal_keeps_what_has_taken_a_recorded_links_place(
    bakebook: bakefile.MyBakebook, home: Path, committed: bool
) -> None:
    repo = _clone(home)
    _apply(bakebook, {REPO: {"tdd"}})
    link = repo / ".agents/skills/tdd"
    if committed:
        _git(repo, "add", "-f", str(link))
        _git(repo, "commit", "-q", "-m", "link")
    else:
        link.unlink()
        link.mkdir()
    warnings = _apply(bakebook, {})
    assert link.is_symlink() if committed else link.is_dir()
    assert any("tdd" in w and REPO in w for w in warnings)
    # Claude's link goes while it still leads into the library, and stays once it leads to their folder
    assert (repo / ".claude/skills/tdd").is_symlink() is not committed


def test_a_repo_not_cloned_gives_one_info_line_and_keeps_its_record(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    repo = _clone(home)
    _apply(bakebook, {REPO: {"tdd"}})
    away = home / "away"
    repo.rename(away)
    with patch.object(global_skills, "console") as console, _listed({REPO: {"tdd"}}):
        bakebook._apply()
        assert bakebook._global_skills_failures() == []
    assert console.warning.call_args_list == []
    assert [REPO in c.args[0] for c in console.info.call_args_list] == [True]
    _apply(bakebook, {})
    away.rename(repo)
    _apply(bakebook, {})
    assert _links(repo) == {}


def test_a_skill_missing_from_the_library_is_warned_and_its_link_stays(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    repo = _clone(home)
    _apply(bakebook, {REPO: {"tdd"}})
    shutil.rmtree(home / LIBRARY / "tdd")
    warnings = _apply(bakebook, {REPO: {"tdd", "ghost"}})
    assert [w for w in warnings if "missing from the skill library" in w and REPO in w]
    assert len(warnings) == 2
    assert _links(repo) == _linked(home, "tdd")
    _apply(bakebook, {})
    assert _links(repo) == {}


def test_the_assert_names_a_wanted_link_that_is_absent(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    _clone(home)
    with _listed({REPO: {"tdd"}}):
        (failure,) = bakebook._global_skills_failures()
    assert f"skill tdd is not linked into {REPO}" in failure


def test_a_dry_run_writes_no_link_record_or_exclude_line(
    bakebook: bakefile.MyBakebook, home: Path, fake_ctx: FakeCtx
) -> None:
    repo = _clone(home)
    before = (_state(repo), _exclude(repo).read_bytes())
    fake_ctx.dry_run = True
    _apply(bakebook, {REPO: {"tdd"}})
    assert (_state(repo), _exclude(repo).read_bytes()) == before
    assert not (home / ".local/state/dotfiles/skills/repo-links.json").exists()


@pytest.mark.parametrize(
    ("links", "names"),
    [
        ({REPO: {"ghost"}}, "repo link list.*ghost"),
        ({REPO: {"grilling"}}, "user-level list and.*grilling"),
        ({"widgets": {"tdd"}}, "owner/name.*widgets"),
        ({"../widgets": {"tdd"}}, "owner/name"),
    ],
)
def test_lint_fails_on_a_bad_repo_link_list(
    bakebook: bakefile.MyBakebook,
    home: Path,
    failed_with: Callable[[str], AbstractContextManager[None]],
    links: dict[str, set[str]],
    names: str,
) -> None:
    with (
        patch.object(
            bakefile.MyBakebook, "_get_user_level_skills", return_value={"grilling"}
        ),
        _listed(links),
        failed_with(names),
    ):
        run_steps(bakebook._get_lint_steps(), "skill-lists")


def test_lint_passes_a_tool_skill_listed_for_a_repo(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    with (
        patch.object(
            bakefile.MyBakebook,
            "_get_tool_skills",
            return_value={ToolSkill("orca-cli", "orca")},
        ),
        _listed({REPO: {"orca-cli", "tdd"}}),
    ):
        run_steps(bakebook._get_lint_steps(), "skill-lists")


def test_the_owners_own_link_to_their_own_skill_is_never_adopted(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    repo = _clone(home)
    (repo / ".agents/skills/tdd").mkdir(parents=True)
    (repo / ".agents/skills/tdd/SKILL.md").write_text("theirs\n")
    (repo / ".claude/skills").mkdir(parents=True)
    (repo / ".claude/skills/tdd").symlink_to("../../.agents/skills/tdd")
    before = _state(repo)
    _apply(bakebook, {REPO: {"tdd"}})
    assert not _exclude(repo).exists() or _excluded(repo) == []
    assert not repo_links.record_file().exists()
    _apply(bakebook, {})
    assert _state(repo) == before


@pytest.mark.parametrize("left", [None, '{"someone/widgets": {'])
def test_a_lost_record_keeps_the_exclude_lines_of_links_into_the_library(
    bakebook: bakefile.MyBakebook, home: Path, left: str | None
) -> None:
    repo = _clone(home)
    _apply(bakebook, {REPO: {"grilling", "tdd"}})
    if left is None:
        repo_links.record_file().unlink()
    else:
        repo_links.record_file().write_text(left)
    _apply(bakebook, {REPO: {"grilling"}})
    assert _links(repo) == _linked(home, "grilling", "tdd")
    assert _git(repo, "status", "--porcelain") == ""
    (repo / ".agents/skills/tdd").unlink()
    _apply(bakebook, {REPO: {"grilling"}})
    assert _excluded(repo) == ["/.agents/skills/grilling", "/.claude/skills/grilling"]


def _git_file_to_nowhere(home: Path, folder: Path) -> None:
    folder.mkdir(parents=True)
    (folder / ".git").write_text("gitdir: /nonexistent\n")


def _empty_git_folder_in_a_repo(home: Path, folder: Path) -> None:
    _git(home, "init", "-q")
    (folder / ".git").mkdir(parents=True)


@pytest.mark.parametrize(
    ("broken", "why"),
    [
        # git's own words, which change between versions
        (_git_file_to_nowhere, r"\S"),
        (_empty_git_folder_in_a_repo, "git reads it as part of"),
    ],
)
def test_a_repo_git_cannot_use_is_skipped_and_named(
    bakebook: bakefile.MyBakebook,
    home: Path,
    broken: Callable[[Path, Path], None],
    why: str,
) -> None:
    repo = _clone(home)
    key = "someone/broken"
    folder = home / "vault/repos" / key
    broken(home, folder)
    links = {key: {"tdd"}, REPO: {"tdd"}}
    (warning,) = _apply(bakebook, links)
    named = re.compile(
        rf"(?:Linking no skill into|no skill is linked into) {re.escape(key)}: {why}"
    )
    assert named.search(warning)
    assert _links(repo) == _linked(home, "tdd")
    assert not (folder / ".agents").exists()
    exclude = home / ".git/info/exclude"
    assert not exclude.exists() or "dotfiles" not in exclude.read_text()
    with _listed(links):
        (failure,) = bakebook._global_skills_failures()
    assert named.search(failure)


@pytest.mark.parametrize(
    "record",
    ["null", '["someone/widgets"]', '{"someone/widgets": []}', '{"a/b": {"c": 1}}'],
)
def test_a_record_of_the_wrong_shape_is_read_as_lost(
    bakebook: bakefile.MyBakebook, home: Path, record: str
) -> None:
    repo = _clone(home)
    repo_links.record_file().parent.mkdir(parents=True, exist_ok=True)
    repo_links.record_file().write_text(record)
    assert _apply(bakebook, {REPO: {"tdd"}}) == []
    assert _links(repo) == _linked(home, "tdd")


def test_no_test_reaches_the_real_link_record(tmp_path: Path) -> None:
    assert repo_links.record_file().is_relative_to(tmp_path)


def test_the_git_helper_ignores_a_callers_git_location(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "elsewhere"))
    assert (_clone(home) / ".git").is_dir()
