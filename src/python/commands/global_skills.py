from collections import Counter
from collections.abc import Collection, Mapping
from functools import partial
from pathlib import Path

from bake import console
from bakelib import LintStep, LintSteps

from src.python.commands.machine import MachineMixin
from src.python.core import repo, repo_links, skills
from src.python.core import tidy as tidy_core


class GlobalSkillsMixin(MachineMixin):
    """Global skills: Setup installs them with apm into the skill library, Apply links Own and Tool skills there, then each user skill into ~/.agents/skills and on for Claude Code."""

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

    def _get_own_skills(self) -> set[skills.OwnSkill]:
        return set()

    def _get_user_level_skills(self) -> set[str] | None:
        """The user-level list: all Apply links at user level; None links every library skill there."""
        return None

    def _get_repo_links(self) -> Mapping[str, Collection[str]]:
        """Library skills linked into each repo (`owner/name`); Apply links them into its main checkout."""
        return {}

    def _own_folder(self, name: str) -> Path:
        return repo.ROOT / "private" / skills.OWN_SKILLS / name

    def _private_apm_home(self) -> Path | None:
        """The private companion's folder holding the committed manifest and lock, when it is checked out."""
        if not (repo.ROOT / "private" / "src").is_dir():
            return None
        return repo.ROOT / "private" / "src" / "lib" / "apm"

    def _apm_home(self) -> Path:
        return self._private_apm_home() or skills.disposable_apm_home()

    def _install_global_skills(self) -> None:
        private, apm_home = self._private_apm_home(), self._apm_home()
        cmd = ["apm", "install", "-g"]
        if private and not skills.drift(private, self._get_global_skills()):
            cmd.append("--frozen")
        elif not self.ctx.dry_run:
            skills.write_manifest(apm_home, self._get_global_skills())
        # the manifest holds the target; a --target here would leave its others uninstalled
        self.ctx.run(
            skills.apm_command(skills.library_home(), *cmd[1:]),
            env={"APM_HOME": str(apm_home)},
        )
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
        home, lib_home = Path.home(), skills.library_home()
        tool_owned = {s.name for s in self._get_tool_skills()}
        own = {s.name for s in self._get_own_skills()}
        # a Tool skill is its tool's, and an Own link is Apply's: neither is a dropped skill
        previous = {
            name
            for name in skills.read_deployed(record)
            if name not in tool_owned
            and not (name in own and not self._installed_copy(name))
        }
        for name in skills.remove_dropped(home, lib_home, previous, current, own):
            folder = home / skills.AGENT_SKILLS / name
            if name in own and folder.is_dir() and not folder.is_symlink():
                console.warning(
                    f"Kept ~/{skills.AGENT_SKILLS / name}: dropped from the Global skills lock, "
                    "but a real folder under an Own skill's name may be its only copy; "
                    "move or delete it, then rerun `bake apply`"
                )
            else:
                console.warning(
                    f"Removed skill {name}: no longer in the Global skills lock"
                )
        if moved := skills.move_into_library(home, lib_home, previous & current):
            console.info(
                f"Moved {len(moved)} skills from ~/{skills.AGENT_SKILLS} into the skill library"
            )
        skills.write_deployed(record, current)

    def _installed_copy(self, name: str) -> bool:
        """A real folder under the name, in the library or ~/.agents/skills, which only an install makes."""
        return any(
            (folder := where / skills.AGENT_SKILLS / name).is_dir()
            and not folder.is_symlink()
            for where in (skills.library_home(), Path.home())
        )

    def _update_global_skills(self) -> None:
        private, apm_home = self._private_apm_home(), self._apm_home()
        if not self.ctx.dry_run and (
            not private or skills.drift(private, self._get_global_skills())
        ):
            skills.write_manifest(apm_home, self._get_global_skills())
        before = self._global_skills_snapshot(apm_home)
        self.ctx.run(
            skills.apm_command(skills.library_home(), "update", "-g", "--yes"),
            env={"APM_HOME": str(apm_home)},
        )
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
        return skills.snapshot(
            Path.home(),
            skills.library_home(),
            apm_home,
            self._installed_skill_names(apm_home),
        )

    def _installed_skill_names(self, apm_home: Path) -> set[str]:
        """Each declared skill by name, and every skill the lock deploys (a package's are named only there)."""
        return {
            s.name for s in self._get_global_skills() if not s.is_package
        } | skills.deployed_skills(apm_home / skills.LOCK_FILE)

    def _lint_global_skills(self) -> None:
        if (private := self._private_apm_home()) and (
            drift := skills.drift(private, self._get_global_skills())
        ):
            console.error(
                f"{drift}; run `bake setup-dev`", markup=False, highlight=False
            )
            raise SystemExit(1)

    def _link_global_skills(self) -> None:
        if self.ctx.dry_run:
            console.warning(
                "Not covered by this dry run: skill links. The Assert below names each "
                "missing link, but not the links Apply would remove"
            )
            return
        home, lib_home = Path.home(), skills.library_home()
        own = sorted(self._get_own_skills(), key=lambda s: s.name)
        for skill in own:
            if not skills.link_own(lib_home, skill.name, self._own_folder(skill.name)):
                console.warning(
                    f"Not linking Own skill {skill.name}: "
                    f"{skills.shown(lib_home / skills.AGENT_SKILLS / skill.name, home)} is something else"
                )
        for tool in sorted(s.name for s in self._get_tool_skills()):
            skills.link_tool_into_library(home, lib_home, tool)
        names = sorted(
            self._installed_skill_names(self._apm_home()) | {s.name for s in own}
        )
        user = self._user_level(set(names), warn=True)
        earlier = skills.read_deployed(skills.deployed_record())
        not_moved = []
        for name in names:
            if name in user and skills.link_from_library(home, lib_home, name):
                continue
            folder = home / skills.AGENT_SKILLS / name
            if name in earlier and folder.is_dir() and not folder.is_symlink():
                not_moved.append(name)
            elif name in user:
                console.warning(
                    f"Not linking skill {name}: ~/{skills.AGENT_SKILLS / name} is something else"
                )
        if not_moved:
            console.warning(
                f"{len(not_moved)} skills still sit in ~/{skills.AGENT_SKILLS} from an install "
                "before the skill library; run `bake setup-dev` to move them"
            )
        for name in sorted(user):
            if not skills.link_for_claude(home, name):
                console.warning(
                    f"Not linking skill {name}: ~/.claude/skills/{name} is something else"
                )
        self._remove_orphan_skill_links()
        repo_links.apply(
            home,
            lib_home,
            self._get_repo_links(),
            info=console.info,
            warn=console.warning,
        )

    def _user_level(self, declared: set[str], *, warn: bool = False) -> set[str]:
        """The declared skills linked at user level."""
        if (listed := self._get_user_level_skills()) is None:
            return declared
        if warn and (unknown := sorted(listed - declared)):
            console.warning(
                f"Not linking {', '.join(unknown)} at user level: the user-level list "
                "names it, but no Global skill is declared by that name"
            )
        return listed & declared

    def _declared_skill_names(self) -> set[str]:
        """Skills in the bakebook or deployed by the lock."""
        return self._installed_skill_names(self._apm_home()) | {
            s.name for s in self._get_own_skills()
        }

    def _remove_orphan_skill_links(self) -> None:
        """Removes the links Tidy would (of undeclared skills, and user-level ones of unlisted skills), so a skill dropped from the bakebook or the user-level list leaves no link behind."""
        home, declared = Path.home(), self._declared_skill_names()
        tool_owned = {s.name for s in self._get_tool_skills()}
        # a declared skill's broken link waits for Setup to install it, and the Assert names it
        orphans = [
            link
            for link in skills.orphan_links(
                home, skills.library_home(), declared, tool_owned
            )
            if link.name not in declared
        ] + self._unplaced_links(declared)
        if not orphans:
            return
        keep = tidy_core.keep_list(repo.ROOT, self._roles())
        kept = {k.partition(":")[2] for k in keep if k.startswith("skill:")}
        for link in orphans:
            if link.name in kept or f"skill-link:{link.name}" in keep:
                continue
            link.unlink()
            console.info(
                f"Removed skill link {skills.shown(link, home)}: "
                + (
                    "not on the user-level list"
                    if link.name in declared
                    else "broken or undeclared"
                )
            )

    def _unplaced_links(self, declared: set[str]) -> list[Path]:
        """User-level links of declared skills that are not on the user-level list."""
        user = self._user_level(declared)
        tool_owned = {s.name for s in self._get_tool_skills()}
        own = {s.name: self._own_folder(s.name) for s in self._get_own_skills()}
        return skills.unplaced_links(
            Path.home(), skills.library_home(), declared - user - tool_owned, own
        )

    def _get_lint_steps(self, **options: object) -> LintSteps:
        check = partial(LintStep, tier="fast", at="check", parallel=True)
        return (
            super()
            ._get_lint_steps(**options)
            .add(
                {
                    "global-skills": check(self._lint_global_skills),
                    "skills-declared-once": check(self._lint_skills_declared_once),
                    "own-skills": check(self._lint_own_skills),
                    "skill-lists": check(self._lint_skill_lists),
                }
            )
        )

    def _lint_own_skills(self) -> None:
        if missing := sorted(
            s.name
            for s in self._get_own_skills()
            if not (self._own_folder(s.name) / "SKILL.md").is_file()
        ):
            console.error(
                f"Own skill with no private/{skills.OWN_SKILLS}/<name>/SKILL.md: {', '.join(missing)}",
                markup=False,
                highlight=False,
            )
            raise SystemExit(1)

    def _lint_skills_declared_once(self) -> None:
        counts = Counter(
            s.name
            for s in (
                *(s for s in self._get_global_skills() if not s.is_package),
                *self._get_tool_skills(),
                *self._get_own_skills(),
            )
        )
        if twice := sorted(name for name, n in counts.items() if n > 1):
            console.error(
                f"Declared more than once (with a source, as a Tool skill or as an Own skill): {', '.join(twice)}",
                markup=False,
                highlight=False,
            )
            raise SystemExit(1)

    def _lint_skill_lists(self) -> None:
        listed = self._get_user_level_skills() or set()
        linked = self._get_repo_links()
        declared = self._declared_skill_names()
        tool_owned = {s.name for s in self._get_tool_skills()}
        errors = []
        if unknown := sorted(listed - declared - tool_owned):
            errors.append(
                f"The user-level list names no declared Global skill: {', '.join(unknown)}"
            )
        if tools := sorted(listed & tool_owned):
            errors.append(
                f"Tool skill on the user-level list, which its tool links itself: {', '.join(tools)}"
            )
        for key, names in sorted(linked.items()):
            if not repo_links.KEY.fullmatch(key):
                errors.append(f"A repo link list's key is not owner/name: {key}")
            if unknown := sorted(set(names) - declared - tool_owned):
                errors.append(
                    f"The repo link list of {key} names no declared Global skill: {', '.join(unknown)}"
                )
            if both := sorted(set(names) & listed):
                errors.append(
                    f"On the user-level list and in the repo link list of {key}: {', '.join(both)}"
                )
        self._fail_lint(errors)

    def _fail_lint(self, errors: list[str]) -> None:
        for error in errors:
            console.error(error, markup=False, highlight=False)
        if errors:
            raise SystemExit(1)

    def _skill_strays(self, kept: set[str]) -> list[tidy_core.Stray]:
        # apm can't see Strays at user scope, so the folders are compared here
        return tidy_core.skill_strays(
            Path.home(),
            skills.library_home(),
            self._declared_skill_names(),
            kept,
            self._apm_home(),
            tool_owned={s.name for s in self._get_tool_skills()},
            unplaced=self._unplaced_links(self._declared_skill_names()),
        )

    def _global_skills_failures(self) -> list[str]:
        """What an agent won't find, by skill name only; reads, never writes."""
        home, lib_home = Path.home(), skills.library_home()
        library = lib_home / skills.AGENT_SKILLS
        failures: list[str] = []
        own = {s.name: self._own_folder(s.name) for s in self._get_own_skills()}
        installed = self._installed_skill_names(self._apm_home())
        user = self._user_level(installed | set(own))
        for name in sorted(installed | set(own)):
            if not (library / name).is_dir():
                failures.append(
                    f"skill {name} is missing from the skill library {skills.shown(library, home)}"
                )
            elif failure := self._skill_link_failure(
                home,
                lib_home,
                name,
                own.get(name),
                at_user_level=name in user,
            ):
                failures.append(failure)
        failures += repo_links.failures(home, lib_home, self._get_repo_links())
        if self._get_global_skills():
            failures += self._global_skills_audit_failures()
        return failures

    def _skill_link_failure(
        self,
        home: Path,
        lib_home: Path,
        name: str,
        own_folder: Path | None,
        *,
        at_user_level: bool,
    ) -> str | None:
        if own_folder and (
            failure := skills.own_link_failure(home, lib_home, name, own_folder)
        ):
            return failure
        if not at_user_level:
            return skills.unlisted_user_link_failure(home, name)
        if failure := skills.agent_link_failure(home, lib_home, name):
            return failure
        return skills.claude_link_failure(home, name)

    def _global_skills_audit_failures(self) -> list[str]:
        apm_home = self._apm_home()
        if not (apm_home / skills.LOCK_FILE).is_file():
            return ["Global skills lock is missing"]
        # audit has no -g: run from APM_HOME it checks the user scope, offline
        result = self.ctx.run(
            skills.apm_command(skills.library_home(), "audit", "--ci"),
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
