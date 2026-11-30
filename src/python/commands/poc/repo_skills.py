import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import typer
import yaml
from bake import GroupKwargs, command, console
from bakelib import BaseSpace

from src.python.core import skills
from src.python.core.poc import repo_skills

# PoC: nothing composes it; it moves to bakelib when a repo first needs Repo skills
SKILLS_GROUP = "skills"
REVIEW_PATHS = (
    skills.MANIFEST_FILE,
    skills.LOCK_FILE,
    str(skills.AGENT_SKILLS),
    str(repo_skills.CLAUDE_SETTINGS),
)


class RepoSkillsMixin(BaseSpace):
    """Repo skills: declared in the bakebook, installed by apm into the repo's committed .agents/skills.

    A library mixin for other repos' bakebooks (dotfiles doesn't compose it) until it moves to bakelib.
    A converting repo adds `apm.yml`, `apm.lock.yaml`, `.agents/skills/**` and `.claude/skills/**`
    to the editable ignore region of its managed `oxfmt.config.ts`: bakelib has no hook for it, and a
    reformatted skill file no longer matches the lock's hashes. A private repo overrides
    `_repo_is_private`; `_private_skill_sources` names the repos whose skills it must never publish.
    """

    def _get_repo_skills(self) -> set[skills.Skill]:
        return set()

    def _private_skill_sources(self) -> set[str]:
        """Repos whose skills must never be committed to a public repo (`owner/repo`, or `host/path` off GitHub)."""
        return set()

    def _repo_is_private(self) -> bool:
        """Override in a private repo's bakebook; a public repo refuses skills from a private source."""
        return False

    def _get_mise_tools(self) -> set[str]:
        return {*super()._get_mise_tools(), "apm"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        tools["apm"] = None
        return tools

    def _get_gitignore_lines(self) -> set[str]:
        # apm's download cache; the installed skills themselves are committed
        return {*super()._get_gitignore_lines(), "apm_modules/"}

    def get_group_kwargs(self) -> dict[str, GroupKwargs]:
        group_kwargs = super().get_group_kwargs()
        group_kwargs[SKILLS_GROUP] = GroupKwargs(help="Repo skills, installed by apm")
        return group_kwargs

    def _setup_project(self) -> None:
        super()._setup_project()
        console.start("Syncing Repo skills")
        self.repo_skills_sync()

    def _update_project(self) -> None:
        super()._update_project()
        console.start("Updating Repo skills")
        self.repo_skills_update()

    def _lint_fast(self) -> None:
        super()._lint_fast()
        self.repo_skills_check()

    def _repo_skills_apm(
        self,
        *args: str,
        check: bool = True,
        quiet: bool = False,
        read_only: bool = False,
    ) -> subprocess.CompletedProcess:
        # stdin closed so apm never waits on a prompt; read-only probes run under --dry-run too
        return self.ctx.run(
            ["apm", *args],
            check=check,
            stdin=subprocess.DEVNULL,
            capture_output=quiet,
            dry_run=False if read_only else None,
        )

    def _repo_skills_changes(self) -> None:
        console.start("Repo skill changes to review and commit")
        self.ctx.run(["git", "status", "--short", "--", *REVIEW_PATHS], dry_run=False)
        self.ctx.run(["git", "diff", "--stat", "--", *REVIEW_PATHS], dry_run=False)

    def _repo_skills_manifest(
        self, root: Path
    ) -> tuple[dict[str, Any] | None, dict[str, Any]]:
        """The committed manifest (None when there is none) and the one the bakebook declares."""
        path = root / skills.MANIFEST_FILE
        committed = (yaml.safe_load(path.read_text()) or {}) if path.is_file() else None
        declared = repo_skills.repo_manifest(
            committed or {}, self._get_repo_skills(), root.name
        )
        return committed, declared

    def _repo_claude_settings(self, root: Path) -> tuple[dict[str, Any], list[str]]:
        path = root / repo_skills.CLAUDE_SETTINGS
        existing = json.loads(path.read_text()) if path.is_file() else {}
        return repo_skills.claude_settings(existing, self._get_repo_skills())

    def _render_repo_skill_levels(self, root: Path) -> None:
        path = root / repo_skills.CLAUDE_SETTINGS
        settings, downgraded = self._repo_claude_settings(root)
        if settings or path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(settings, indent=4) + "\n")
        for name in downgraded:
            console.warning(skills.downgraded_warning(skills.CLAUDE, name))

    def _refuse_repo_skills(self) -> None:
        if found := repo_skills.refusals(
            self._get_repo_skills(),
            private_repo=self._repo_is_private(),
            private_sources=self._private_skill_sources(),
        ):
            for reason in found:
                console.error(reason)
            raise typer.Exit(1)

    @command(
        name="sync",
        group_name=SKILLS_GROUP,
        help="Match apm.yml to the bakebook and each skill to the lock (discards local edits)",
    )
    def repo_skills_sync(self) -> None:
        root = Path.cwd()
        if not self._has_repo_skills(root):
            return
        self._refuse_repo_skills()
        dry_run = self.ctx.dry_run
        if not dry_run:
            self._write_repo_skills_files(root)
        committed, declared = self._repo_skills_manifest(root)
        if committed != declared:
            console.start(
                f"Writing the bakebook's Repo skills to {skills.MANIFEST_FILE}"
            )
            if not dry_run:
                (root / skills.MANIFEST_FILE).write_text(
                    yaml.safe_dump(declared, sort_keys=False)
                )
            # a plain install adds new entries and removes skills no longer listed
            self._repo_skills_apm("install")
            self._repo_skills_changes()
        elif self._repo_skills_audit(quiet=True):
            console.success("Repo skills match the bakebook and the lock")
            return
        else:
            # a frozen install restores deleted files but never overwrites an edited one
            for skill_dir in sorted(repo_skills.drifted_skill_dirs(root)):
                console.warning(f"Discarding local changes in {skill_dir}")
                if not dry_run:
                    shutil.rmtree(root / skill_dir)
            self._repo_skills_apm("install", "--frozen")
        if not dry_run:
            self.repo_skills_check()

    def _has_repo_skills(self, root: Path) -> bool:
        """False for a repo that declares none and never did: it gets no files."""
        return bool(self._get_repo_skills()) or (root / skills.MANIFEST_FILE).is_file()

    def _write_repo_skills_files(self, root: Path) -> None:
        (root / repo_skills.POLICY_FILE).write_text(
            yaml.safe_dump(repo_skills.POLICY, sort_keys=False)
        )
        if not repo_skills.link_claude_skills(root):
            console.warning(
                f"Not linking {skills.CLAUDE_SKILLS}: something else is there"
            )
        self._render_repo_skill_levels(root)

    def _repo_skills_drift(self, root: Path) -> list[str]:
        """What sync would rewrite: each file the bakebook generates that differs from it."""
        drift: list[str] = []
        committed, declared = self._repo_skills_manifest(root)
        if committed != declared:
            drift.append(
                f"{skills.MANIFEST_FILE} differs from the bakebook's Repo skills"
            )
        policy = root / repo_skills.POLICY_FILE
        if (
            not policy.is_file()
            or yaml.safe_load(policy.read_text()) != repo_skills.POLICY
        ):
            drift.append(f"{repo_skills.POLICY_FILE} is not the Repo skills policy")
        link = root / skills.CLAUDE_SKILLS
        if not link.is_symlink() or link.readlink() != repo_skills.CLAUDE_LINK:
            drift.append(
                f"{skills.CLAUDE_SKILLS} is not a link to {skills.AGENT_SKILLS}"
            )
        path = root / repo_skills.CLAUDE_SETTINGS
        settings, _ = self._repo_claude_settings(root)
        if settings.get("skillOverrides") != (
            json.loads(path.read_text()) if path.is_file() else {}
        ).get("skillOverrides"):
            drift.append(
                f"{repo_skills.CLAUDE_SETTINGS} skillOverrides differ from the declared levels"
            )
        return drift

    def _repo_skills_audit(self, *, quiet: bool = False) -> bool:
        result = self._repo_skills_apm(
            "audit",
            "--ci",
            "--policy",
            repo_skills.POLICY_FILE,
            check=False,
            quiet=quiet,
            read_only=True,
        )
        return result.returncode == 0

    @command(
        name="check",
        group_name=SKILLS_GROUP,
        help="Fail if apm.yml differs from the bakebook or a skill drifts from the lock (offline)",
    )
    def repo_skills_check(self) -> None:
        root = Path.cwd()
        if not self._has_repo_skills(root):
            return
        self._refuse_repo_skills()
        if copies := repo_skills.global_copies(
            Path.home(), (s.name for s in self._get_repo_skills())
        ):
            for path in copies:
                console.error(f"{path} is a Global copy of a Repo skill: drop one")
            raise typer.Exit(1)
        if drift := self._repo_skills_drift(root):
            for reason in drift:
                console.error(reason)
            console.error("run `bake skills sync`")
            raise typer.Exit(1)
        if not self._repo_skills_audit():
            console.error("Repo skills drifted from apm.lock.yaml")
            raise typer.Exit(1)

    @command(
        name="update",
        group_name=SKILLS_GROUP,
        help="Move each Repo skill to the newest version its pin allows, then show what changed",
    )
    def repo_skills_update(self) -> None:
        if not self._has_repo_skills(Path.cwd()):
            return
        self._repo_skills_apm("update", "--yes")
        self._repo_skills_changes()

    @command(
        name="outdated",
        group_name=SKILLS_GROUP,
        help="List Repo skills with a newer version upstream (informational)",
    )
    def repo_skills_outdated(self) -> None:
        if not self._has_repo_skills(Path.cwd()):
            return
        self._repo_skills_apm("outdated", check=False, read_only=True)
