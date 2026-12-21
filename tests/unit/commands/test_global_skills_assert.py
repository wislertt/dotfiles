import shutil
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import patch

import pytest

from src.python import bakefile
from src.python.core.skills import OwnSkill, Skill, ToolSkill
from tests.unit.conftest import FakeCtx

GRILLING = Skill("mattpocock/skills/skills/productivity/grilling#^1.3.0")
TDD = Skill("mattpocock/skills/skills/engineering/tdd#^1.3.0")
LIBRARY = ".local/share/dotfiles/skill-library/.agents/skills"
MISSING = f"is missing from the skill library ~/{LIBRARY}"


@pytest.fixture
def home(
    fake_repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[Path]:
    """A temp HOME where both declared skills are installed, linked and locked; secrets pass."""
    del fake_repo
    home = tmp_path / "home"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
    for name in ("grilling", "tdd"):
        installed = home / LIBRARY / name
        installed.mkdir(parents=True)
        (installed / "SKILL.md").write_text(f"---\nname: {name}\n---\n")
    apm_home = _apm_home(home)
    apm_home.mkdir(parents=True)
    (apm_home / "apm.lock.yaml").write_text("lockfile_version: '1'\n")
    with (
        patch.object(bakefile.MyBakebook, "_bakelib_assert_failures", return_value=[]),
        patch.object(
            bakefile.MyBakebook, "_unresolved_secret_failures", return_value=[]
        ),
        patch.object(
            bakefile.MyBakebook, "_get_global_skills", return_value={GRILLING, TDD}
        ),
        patch.object(bakefile.MyBakebook, "_get_own_skills", return_value=set()),
        patch.object(bakefile.MyBakebook, "_placement_manifest", return_value=None),
    ):
        yield home


def _apm_home(home: Path) -> Path:
    return home / ".local" / "state" / "dotfiles" / "apm"


def _audit(home: Path) -> str:
    return (
        f"mise exec apm -- env HOME={home / '.local/share/dotfiles/skill-library'} "
        f"XDG_CONFIG_HOME={home / '.config'} apm audit --ci"
    )


def _apply_fails(bakebook: bakefile.MyBakebook) -> None:
    with pytest.raises(SystemExit) as exc:
        bakebook._apply()
    assert exc.value.code == 1


def test_apply_reports_a_declared_skill_missing_from_the_library(
    bakebook: bakefile.MyBakebook, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.rmtree(home / LIBRARY / "tdd")
    _apply_fails(bakebook)
    err = capsys.readouterr().err
    assert f"skill tdd {MISSING}" in err
    assert "grilling" not in err


def test_apply_reports_a_real_folder_where_the_agent_skills_link_belongs(
    bakebook: bakefile.MyBakebook, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = home / ".agents" / "skills" / "tdd"
    copy.mkdir(parents=True)
    (copy / "SKILL.md").write_text("---\nname: tdd\n---\n")
    _apply_fails(bakebook)
    err = capsys.readouterr().err
    assert f"~/.agents/skills/tdd is not a link to ~/{LIBRARY}/tdd" in err
    assert "grilling" not in err


def test_apply_reports_an_own_skill_whose_checkout_folder_is_gone(
    bakebook: bakefile.MyBakebook, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    with patch.object(
        bakefile.MyBakebook,
        "_get_own_skills",
        return_value={OwnSkill("drafting")},
    ):
        _apply_fails(bakebook)
    assert f"skill drafting {MISSING}" in capsys.readouterr().err


def test_apply_reports_a_claude_link_that_does_not_resolve(
    bakebook: bakefile.MyBakebook, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dangling = home / ".claude" / "skills" / "tdd"
    dangling.parent.mkdir(parents=True)
    dangling.symlink_to(home / "gone")
    _apply_fails(bakebook)
    err = capsys.readouterr().err
    assert "~/.claude/skills/tdd does not resolve" in err
    assert "grilling" not in err


def test_apply_reports_a_real_folder_where_the_claude_link_belongs(
    bakebook: bakefile.MyBakebook, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    copy = home / ".claude" / "skills" / "tdd"
    copy.mkdir(parents=True)
    (copy / "SKILL.md").write_text("---\nname: tdd\n---\n")
    _apply_fails(bakebook)
    err = capsys.readouterr().err
    assert "~/.claude/skills/tdd is not a link to ~/.agents/skills/tdd" in err
    assert "grilling" not in err


def test_apply_reports_a_claude_link_to_another_skill(
    bakebook: bakefile.MyBakebook, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    wrong = home / ".claude" / "skills" / "tdd"
    wrong.parent.mkdir(parents=True)
    wrong.symlink_to(home / LIBRARY / "grilling", target_is_directory=True)
    _apply_fails(bakebook)
    assert "~/.claude/skills/tdd is not a link to ~/.agents/skills/tdd" in (
        capsys.readouterr().err
    )


def _own_checkout_folder(home: Path) -> Path:
    return home.parent / "private" / "src" / "skills" / "drafting"


def _own_checkout(home: Path) -> Path:
    # a checkout folder under private/src sends the apm home private, so its lock must exist
    folder = _own_checkout_folder(home)
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text("---\nname: drafting\n---\n")
    apm_home = home.parent / "private" / "src" / "lib" / "apm"
    apm_home.mkdir(parents=True)
    (apm_home / "apm.lock.yaml").write_text("lockfile_version: '1'\n")
    return folder


def test_apply_reports_a_real_folder_where_the_own_skill_link_belongs(
    bakebook: bakefile.MyBakebook, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    drifted = home / LIBRARY / "drafting"
    drifted.mkdir(parents=True)
    (drifted / "SKILL.md").write_text("---\nname: drifted\n---\n")
    with patch.object(
        bakefile.MyBakebook,
        "_get_own_skills",
        return_value={OwnSkill("drafting")},
    ):
        _apply_fails(bakebook)
    err = capsys.readouterr().err
    assert (
        f"~/{LIBRARY}/drafting is a real folder, not a link to the Own skill's "
        f"checkout folder {_own_checkout_folder(home)}"
    ) in err
    assert "move or delete it, then rerun `bake apply`" in err
    assert "grilling" not in err


def test_apply_reports_an_own_skill_link_pointing_elsewhere(
    bakebook: bakefile.MyBakebook, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    elsewhere = home / "elsewhere" / "drafting"
    elsewhere.mkdir(parents=True)
    link = home / LIBRARY / "drafting"
    link.symlink_to(elsewhere, target_is_directory=True)
    with patch.object(
        bakefile.MyBakebook,
        "_get_own_skills",
        return_value={OwnSkill("drafting")},
    ):
        _apply_fails(bakebook)
    err = capsys.readouterr().err
    assert (
        f"~/{LIBRARY}/drafting is a link to {elsewhere.resolve()}, not a link to "
        f"the Own skill's checkout folder {_own_checkout_folder(home)}"
    ) in err
    assert "move or delete it, then rerun `bake apply`" in err


def test_an_own_skill_linked_to_its_checkout_folder_passes(
    bakebook: bakefile.MyBakebook, home: Path, fake_ctx: FakeCtx
) -> None:
    folder = _own_checkout(home)
    link = home / LIBRARY / "drafting"
    link.symlink_to(folder, target_is_directory=True)
    with patch.object(
        bakefile.MyBakebook,
        "_get_own_skills",
        return_value={OwnSkill("drafting")},
    ):
        bakebook._apply()


def test_an_own_skill_still_fails_on_its_claude_link(
    bakebook: bakefile.MyBakebook, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    link = home / LIBRARY / "drafting"
    link.symlink_to(_own_checkout(home), target_is_directory=True)
    copy = home / ".claude" / "skills" / "drafting"
    copy.mkdir(parents=True)
    (copy / "SKILL.md").write_text("---\nname: drifted\n---\n")
    with patch.object(
        bakefile.MyBakebook,
        "_get_own_skills",
        return_value={OwnSkill("drafting")},
    ):
        _apply_fails(bakebook)
    assert "~/.claude/skills/drafting is not a link to ~/.agents/skills/drafting" in (
        capsys.readouterr().err
    )


def test_a_missing_skill_is_reported_once_not_again_as_its_link(
    bakebook: bakefile.MyBakebook, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    shutil.rmtree(home / LIBRARY / "tdd")
    _apply_fails(bakebook)
    err = capsys.readouterr().err
    assert "~/.claude/skills/tdd" not in err
    assert "~/.agents/skills/tdd" not in err


def _audits(fake_ctx: FakeCtx) -> list[tuple[dict[str, str], str | None]]:
    return [
        (env, cwd)
        for cmd, env, cwd in zip(
            fake_ctx.commands, fake_ctx.envs, fake_ctx.cwds, strict=True
        )
        if " ".join(cmd) == _audit(Path.home())
    ]


def test_a_ready_machine_passes_after_an_offline_audit_from_apm_home(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    bakebook._apply()
    apm_home = str(_apm_home(home))
    assert _audits(fake_ctx) == [({"APM_HOME": apm_home}, apm_home)]


EDITED = """\
[x] 2 of 11 check(s) failed
  modified (1):
    - .agents/skills/grilling/SKILL.md  [mattpocock/skills/skills/productivity/grilling]
  unintegrated (1):
    - .agents/skills/tdd/SKILL.md  [mattpocock/skills/skills/engineering/tdd]
  [i] Move the edited files aside, then run 'apm install' to restore the locked content
"""


def test_apply_reports_the_skills_a_failed_audit_names_without_its_advice(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_ctx.failing.add(_audit(home))
    fake_ctx.stdout[_audit(home)] = EDITED
    _apply_fails(bakebook)
    err = capsys.readouterr().err
    assert "skill grilling has edited or missing files" in err
    assert "skill tdd has edited or missing files" in err
    assert "apm install" not in err


def test_a_failed_audit_that_names_no_skill_still_fails(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_ctx.failing.add(_audit(home))
    _apply_fails(bakebook)
    assert "apm audit failed" in capsys.readouterr().err


def test_a_missing_lock_is_reported_without_running_the_audit(
    bakebook: bakefile.MyBakebook,
    fake_ctx: FakeCtx,
    home: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    (_apm_home(home) / "apm.lock.yaml").unlink()
    _apply_fails(bakebook)
    assert "Global skills lock is missing" in capsys.readouterr().err
    assert _audits(fake_ctx) == []


def test_the_assert_writes_nothing(
    bakebook: bakefile.MyBakebook, fake_ctx: FakeCtx, home: Path
) -> None:
    bakebook._apply()
    shutil.rmtree(home / LIBRARY / "tdd")
    fake_ctx.failing.add(_audit(home))
    before = sorted(home.rglob("*"))
    with pytest.raises(SystemExit):
        bakebook._assert_dotfiles_readiness()
    assert sorted(home.rglob("*")) == before


def test_a_machine_without_the_tool_passes_with_its_tool_skills_declared(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    del home
    orca = ToolSkill("orca-cli", owner="Orca")
    with patch.object(bakefile.MyBakebook, "_get_tool_skills", return_value={orca}):
        bakebook._apply()


def test_a_package_is_checked_by_each_skill_its_lock_deploys(
    bakebook: bakefile.MyBakebook, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (_apm_home(home) / "apm.lock.yaml").write_text(
        "dependencies:\n"
        "- repo_url: mattpocock/skills\n"
        "  deployed_files:\n"
        "  - .agents/skills/grilling\n"
        "  - .agents/skills/teach\n"
    )
    with patch.object(
        bakefile.MyBakebook,
        "_get_global_skills",
        return_value={Skill("mattpocock/skills#^1.3.0")},
    ):
        _apply_fails(bakebook)
    err = capsys.readouterr().err
    assert f"skill teach {MISSING}" in err
    assert "skill skills" not in err


@pytest.fixture
def grilling_for_the_user(home: Path) -> Iterator[Path]:
    manifest = home / "agent-home" / "placement-manifest"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("[skills]\ngrilling user\ntdd coo-main\n")
    with patch.object(
        bakefile.MyBakebook, "_placement_manifest", return_value=manifest
    ):
        yield home


def test_a_skill_outside_the_user_group_passes_with_no_user_level_link(
    bakebook: bakefile.MyBakebook, grilling_for_the_user: Path
) -> None:
    bakebook._apply()
    assert not (grilling_for_the_user / ".agents/skills/tdd").exists()


def test_apply_reports_a_real_folder_at_user_level_for_a_skill_outside_the_user_group(
    bakebook: bakefile.MyBakebook,
    grilling_for_the_user: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    copy = grilling_for_the_user / ".claude" / "skills" / "tdd"
    copy.mkdir(parents=True)
    _apply_fails(bakebook)
    err = capsys.readouterr().err
    assert "~/.claude/skills/tdd is at user level, outside the user group" in err
    assert "grilling" not in err


def test_a_placement_manifest_with_no_skills_section_skips_the_user_level_checks(
    bakebook: bakefile.MyBakebook, home: Path
) -> None:
    bakebook._apply()
    manifest = home / "agent-home" / "placement-manifest"
    manifest.parent.mkdir(parents=True)
    manifest.write_text("[mcp]\n")
    with patch.object(
        bakefile.MyBakebook, "_placement_manifest", return_value=manifest
    ):
        bakebook._apply()
    assert (home / ".claude/skills/tdd").is_symlink()
