from pathlib import Path

import yaml
from bake import console
from bakelib import BaseSpace

from src.python.core import repo, skills
from src.python.core import tidy as tidy_core


class GlobalSkillsMixin(BaseSpace):
    """Global skills: Setup installs them with apm into ~/.agents/skills, Apply links each for Claude Code."""

    def _get_mise_tools(self) -> set[str]:
        return {*super()._get_mise_tools(), "apm"}

    def _get_required_cli_tools(self) -> dict[str, set[Path] | None]:
        tools = super()._get_required_cli_tools()
        tools["apm"] = None
        return tools

    def _get_global_skills(self) -> set[skills.Skill]:
        return set()

    def _get_tool_skills(self) -> set[skills.ToolSkill]:
        return set()

    def _private_apm_home(self) -> Path | None:
        """The private companion's folder holding the committed manifest and lock, when it is checked out."""
        if not (repo.ROOT / "private" / "src").is_dir():
            return None
        return repo.ROOT / "private" / "src" / "lib" / "apm"

    def _apm_home(self) -> Path:
        return self._private_apm_home() or skills.disposable_apm_home()

    def _global_skills_drift(self, apm_home: Path) -> str | None:
        """Why the committed manifest or lock is not what the declarations generate, if it is not."""
        manifest = apm_home / skills.MANIFEST_FILE
        lock = apm_home / skills.LOCK_FILE
        generated = skills.manifest_text(self._get_global_skills())
        if not manifest.is_file() or manifest.read_text() != generated:
            return f"{manifest} differs from the declared Global skills"
        if not lock.is_file() or not skills.lock_matches(
            yaml.safe_load(generated), yaml.safe_load(lock.read_text()) or {}
        ):
            return f"{lock} does not match {manifest.name}"
        return None

    def _install_global_skills(self) -> None:
        console.start("Installing Global skills")
        private, apm_home = self._prepare_global_skills()
        cmd = ["apm", "install", "-g"]
        if private and not self._global_skills_drift(private):
            cmd.append("--frozen")
        elif not self.ctx.dry_run:
            skills.write_manifest(apm_home, self._get_global_skills())
        # the manifest holds the target; a --target here would leave its others uninstalled
        self.ctx.run(cmd, env={"APM_HOME": str(apm_home)})
        self._remove_dropped_global_skills(apm_home)
        if private and "--frozen" not in cmd:
            console.warning(
                f"Relocked Global skills in {private.relative_to(repo.ROOT)}; commit the private repo"
            )

    def _remove_dropped_global_skills(self, apm_home: Path) -> None:
        """After an install or update: apm leaves a skill a pulled lock dropped, so Setup deletes it here."""
        lock = apm_home / skills.LOCK_FILE
        if self.ctx.dry_run or not lock.is_file():
            return
        record = skills.deployed_record()
        current = skills.deployed_skills(lock)
        home, checkout = Path.home(), repo.ROOT / "private"
        tool_owned = {s.name for s in self._get_tool_skills()}
        # a trial link replaced the copy, and a Tool skill is its tool's: neither is a dropped skill
        previous = {
            name
            for name in skills.read_deployed(record)
            if name not in tool_owned and not skills.is_trial_link(home, name, checkout)
        }
        for name in skills.remove_dropped(home, previous, current):
            console.warning(
                f"Removed skill {name}: no longer in the Global skills lock"
            )
        skills.write_deployed(record, current)

    def _prepare_global_skills(self) -> tuple[Path | None, Path]:
        """Checks the trial flags and unlinks a promoted trial skill; returns the private and the used APM_HOME."""
        trial = self._trial_folders()
        if not self.ctx.dry_run:
            self._unlink_promoted(trial)
        return self._private_apm_home(), self._apm_home()

    def _unlink_promoted(self, trial: dict[str, Path]) -> None:
        checkout = repo.ROOT / "private"
        for skill in self._get_global_skills():
            if skill.name not in trial and skills.unlink_trial(
                Path.home(), skill.name, checkout
            ):
                console.info(f"Skill {skill.name} is off trial: installing it")

    def _update_global_skills(self) -> None:
        console.start("Updating Global skills")
        private, apm_home = self._prepare_global_skills()
        if not self.ctx.dry_run and (not private or self._global_skills_drift(private)):
            skills.write_manifest(apm_home, self._get_global_skills())
        before = self._global_skills_snapshot(apm_home)
        self.ctx.run(["apm", "update", "-g", "--yes"], env={"APM_HOME": str(apm_home)})
        if self.ctx.dry_run:
            return
        # the owner reviews the content that moved, not a version number
        if changes := skills.diff(before, self._global_skills_snapshot(apm_home)):
            console.echo(changes, markup=False, highlight=False, end="")
            if private:
                console.warning(
                    f"Global skills moved in {private.relative_to(repo.ROOT)}; commit the private repo"
                )
        else:
            console.echo("Global skills unchanged")
        self._remove_dropped_global_skills(apm_home)

    def _global_skills_snapshot(self, apm_home: Path) -> dict[str, str]:
        names = {s.name for s in self._get_global_skills()} | skills.deployed_skills(
            apm_home / skills.LOCK_FILE
        )
        return skills.snapshot(Path.home(), apm_home, names)

    def _lint_global_skills(self) -> None:
        if (private := self._private_apm_home()) and (
            drift := self._global_skills_drift(private)
        ):
            raise SystemExit(f"{drift}; run `bake setup-dev`")

    def _trial_folders(self) -> dict[str, Path]:
        """Each trial skill's folder in the private checkout; a trial flag on anything but an Own skill is refused."""
        companion = repo.private_companion()
        folders: dict[str, Path] = {}
        refused: list[str] = []
        for skill in self._get_global_skills():
            if not skill.trial:
                continue
            if companion and (folder := skills.own_folder(skill, companion)):
                folders[skill.name] = repo.ROOT / "private" / folder
            else:
                refused.append(skill.name)
        if refused:
            raise SystemExit(
                f"trial is only for Own skills (private companion, {skills.OWN_SKILLS}/<name>): "
                + ", ".join(sorted(refused))
            )
        return folders

    def _link_global_skills(self) -> None:
        if self.ctx.dry_run:
            return
        home = Path.home()
        for name, folder in sorted(self._trial_folders().items()):
            if not skills.link_trial(home, name, folder):
                console.warning(
                    f"Not linking trial skill {name}: ~/{skills.AGENT_SKILLS / name} is something else;"
                    " run `bake setup-dev`"
                )
        for skill in sorted(self._get_global_skills(), key=lambda s: s.name):
            if not skills.link_for_claude(home, skill.name):
                console.warning(
                    f"Not linking skill {skill.name}: ~/.claude/skills/{skill.name} is something else"
                )

    def _render_skill_levels(self) -> None:
        if self.ctx.dry_run:
            return
        rendering = skills.write_claude_levels(
            self._get_global_skills() | self._get_tool_skills()
        )
        for name in rendering.downgraded:
            console.warning(
                f"Skill {name} is Shown in {skills.CLAUDE.name}: it can't express its level"
            )

    def _lint_fast(self) -> None:
        super()._lint_fast()
        self._lint_global_skills()
        self._lint_skill_levels()
        self._lint_trial_skills()

    def _lint_trial_skills(self) -> None:
        for name in sorted(self._trial_folders()):
            console.warning(
                f"Skill {name} is on trial: drop the flag and run `bake setup-dev` to promote it"
            )

    def _lint_skill_levels(self) -> None:
        sourced = {s.name for s in self._get_global_skills()}
        if both := sorted(sourced & {s.name for s in self._get_tool_skills()}):
            raise SystemExit(
                f"Declared both with a source and as a Tool skill: {', '.join(both)}"
            )
        if off := skills.off_on_their_own(self._get_global_skills()):
            raise SystemExit(
                f"Off only for a skill inside a package that can't be split (off_inside): {', '.join(off)}"
            )

    def _skill_strays(self, kept: set[str]) -> list[tidy_core.Stray]:
        # apm can't see Strays at user scope, so the folders are compared here
        apm_home = self._apm_home()
        declared = {s.name for s in self._get_global_skills()} | skills.deployed_skills(
            apm_home / skills.LOCK_FILE
        )
        return [
            *tidy_core.skill_strays(
                Path.home(),
                declared,
                kept,
                apm_home,
                tool_owned={s.name for s in self._get_tool_skills()},
            ),
            *(tidy_core.Stray("trial", name) for name in sorted(self._trial_folders())),
        ]

    def _global_skills_failures(self) -> list[str]:
        """What an agent won't find, by skill name only; reads, never writes."""
        home = Path.home()
        failures: list[str] = []
        names = sorted(s.name for s in self._get_global_skills())
        for name in names:
            if not (home / skills.AGENT_SKILLS / name).is_dir():
                failures.append(f"skill {name} is missing from ~/{skills.AGENT_SKILLS}")
            elif not (home / skills.CLAUDE_SKILLS / name).exists():
                failures.append(f"~/{skills.CLAUDE_SKILLS / name} does not resolve")
        if names:
            failures += self._global_skills_audit_failures()
        return failures

    def _global_skills_audit_failures(self) -> list[str]:
        apm_home = self._apm_home()
        if not (apm_home / skills.LOCK_FILE).is_file():
            return ["Global skills lock is missing"]
        # audit has no -g: run from APM_HOME it checks the user scope, offline
        result = self.ctx.run(
            ["apm", "audit", "--ci"],
            env={"APM_HOME": str(apm_home)},
            cwd=apm_home,
            capture_output=True,
            check=False,
        )
        if result.returncode == 0:
            return []
        # its report says how to fix; the Assert only names what differs
        names = skills.skills_in_audit(f"{result.stdout or ''}{result.stderr or ''}")
        return [f"skill {name} has edited or missing files" for name in names] or [
            "apm audit failed"
        ]
