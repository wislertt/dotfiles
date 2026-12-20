from pathlib import Path

from src.python.core import tidy
from src.python.core.tidy import Stray


def _folder(home: Path, where: str, name: str) -> Path:
    folder = home / where / name
    folder.mkdir(parents=True)
    return folder


def _lib(home: Path) -> Path:
    return home / "library-home"


def _link(home: Path, name: str, to: Path) -> Path:
    link = home / ".claude/skills" / name
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(to, target_is_directory=True)
    return link


def test_a_broken_or_undeclared_claude_link_is_removed(tmp_path: Path) -> None:
    grilling = _folder(tmp_path, ".agents/skills", "grilling")
    _link(tmp_path, "grilling", grilling)
    gone = _link(tmp_path, "gone", tmp_path / "nowhere")
    old = _link(tmp_path, "old", grilling)
    assert tidy.skill_strays(
        tmp_path, _lib(tmp_path), {"grilling"}, set(), tmp_path / "apm"
    ) == [
        Stray("skill-link", "gone", remove=(("rm", str(gone)),)),
        Stray("skill-link", "old", remove=(("rm", str(old)),)),
    ]


def test_an_undeclared_folder_is_only_named_once_with_every_copy(
    tmp_path: Path,
) -> None:
    agents = _folder(tmp_path, ".agents/skills", "draft")
    claude = _folder(tmp_path, ".claude/skills", "draft")
    _folder(tmp_path, ".agents/skills", "kept")
    assert tidy.skill_strays(
        tmp_path, _lib(tmp_path), set(), {"kept"}, tmp_path / "apm"
    ) == [
        Stray("skill", "draft", manual=f"rm -rf {agents} {claude}"),
    ]


def test_a_tool_skill_is_never_a_stray(tmp_path: Path) -> None:
    _folder(tmp_path, ".agents/skills", "orca-cli")
    _link(tmp_path, "orca-cli", tmp_path / "nowhere")
    assert (
        tidy.skill_strays(
            tmp_path,
            _lib(tmp_path),
            set(),
            set(),
            tmp_path / "apm",
            tool_owned={"orca-cli"},
        )
        == []
    )


def test_the_default_apm_folder_is_named_unless_it_is_apm_home(tmp_path: Path) -> None:
    (tmp_path / ".apm").mkdir()
    assert tidy.skill_strays(
        tmp_path, _lib(tmp_path), set(), set(), tmp_path / "apm"
    ) == [
        Stray("apm", "~/.apm", manual=f"rm -rf {tmp_path / '.apm'}"),
    ]
    assert (
        tidy.skill_strays(tmp_path, _lib(tmp_path), set(), set(), tmp_path / ".apm")
        == []
    )


def test_a_broken_agent_skills_link_is_removed(tmp_path: Path) -> None:
    own = tmp_path / ".agents/skills/drafting"
    own.parent.mkdir(parents=True)
    own.symlink_to(tmp_path / "checkout/src/skills/drafting")
    assert tidy.skill_strays(
        tmp_path, _lib(tmp_path), set(), set(), tmp_path / "apm"
    ) == [
        Stray("skill-link", "drafting", remove=(("rm", str(own)),)),
    ]


def test_a_broken_or_undeclared_library_link_is_removed_and_a_folder_only_named(
    tmp_path: Path,
) -> None:
    library = _lib(tmp_path) / ".agents/skills"
    grilling = _folder(_lib(tmp_path), ".agents/skills", "grilling")
    draft = _folder(_lib(tmp_path), ".agents/skills", "draft")
    gone = library / "gone"
    gone.symlink_to(tmp_path / "nowhere")
    old = library / "old"
    old.symlink_to(grilling)
    own = library / "drafting"
    own.symlink_to(grilling)
    assert tidy.skill_strays(
        tmp_path, _lib(tmp_path), {"grilling", "drafting"}, set(), tmp_path / "apm"
    ) == [
        Stray("skill-link", "gone", remove=(("rm", str(gone)),)),
        Stray("skill-link", "old", remove=(("rm", str(old)),)),
        Stray("skill", "draft", manual=f"rm -rf {draft}"),
    ]
