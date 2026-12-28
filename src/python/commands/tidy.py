import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Iterable, Mapping, Sequence
from functools import partial
from pathlib import Path
from typing import Annotated, NamedTuple, Unpack

import typer
from bake import (
    Skip,
    Step,
    StepOutcome,
    SteppedOptions,
    Steps,
    Warn,
    console,
    stepped_command,
)

from src.python.commands.global_skills import GlobalSkillsMixin
from src.python.core import brewfiles, by_hand, machines, repo, signing, skills
from src.python.core import tidy as core
from src.python.core.tidy import Stray, Unread

APPLICATIONS = Path("/Applications")
IS_MACOS = sys.platform == "darwin"
# System directories are read-only even to sudo, so nothing in them is reported
SYSTEM_BIN_DIRS = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")
# seconds; Homebrew's cleanup listing is the slowest read
READ_TIMEOUT = 300
FACT_TIMEOUT = 10
# the mise tool that ships a command, for one that may be installed with no config naming it
MISE_PACKAGES = {"go": "go", "pip": "python", "trivy": "trivy", "uv": "uv"}


class Search(NamedTuple):
    roles: list[str]
    path: list[Path]
    keep: Mapping[str, str]
    may_ask: bool


class Source(NamedTuple):
    label: str
    find: Callable[[Search], list[Stray]]
    tool: str | None = None
    quiet_when_missing: bool = False
    # bake removes nothing it finds, so a plain run goes on without it
    only_names: bool = False


class Absent(NamedTuple):
    """A tool that cannot be run, which is a skip and not a failure."""

    tool: str
    why: str


NOT_INSTALLED = "not installed"
INACTIVE = "not active in mise"


class Look(NamedTuple):
    source: Source
    strays: Sequence[Stray] = ()
    absent: Absent | None = None
    unread: str | None = None


class StrayStep(NamedTuple):
    help: str
    sources: tuple[Source, ...]
    macos_only: bool = False


class Cleaner(NamedTuple):
    clean: tuple[str, ...]
    preview: tuple[str, ...] | None = None
    env: Mapping[str, str | None] | None = None
    stdin: int | None = None


GO = Cleaner(
    ("go", "clean", "-cache", "-modcache"),
    preview=("go", "clean", "-n", "-cache", "-modcache"),
)


def _tilde(path: Path) -> str:
    return skills.shown(path, Path.home())


def _skip(absent: Iterable[Absent]) -> Skip:
    tools: dict[str, list[str]] = {}
    for tool, why in dict.fromkeys(absent):
        tools.setdefault(why, []).append(tool)
    return Skip(
        ", ".join(
            f"{', '.join(names)} {'is' if len(names) == 1 else 'are'} {why}"
            for why, names in tools.items()
        )
    )


def _print_skipped(label: str, absent: Absent) -> None:
    console.info(f"{label}: skipped, {_skip([absent]).reason}")


class TidyMixin(GlobalSkillsMixin):
    @stepped_command(
        help="Remove every Stray bake can remove, list the rest, and clear caches in the slower tiers"
    )
    def tidy(
        self,
        check: Annotated[
            bool,
            typer.Option(
                help="Remove nothing: list the Strays, failing on any, and what each cache step would clear"
            ),
        ] = False,
        **_: Unpack[SteppedOptions],
    ) -> Steps[Step]:
        def cache(
            run: Callable[[bool], StepOutcome | None], help: str, tier: str = "caches"
        ) -> Step:
            return Step(partial(run, check), tier=tier, fold=not check, help=help)

        def tool_cache(help: str, *clean: str) -> Step:
            return cache(partial(self._clear, Cleaner(clean)), help)

        return Steps(
            {
                **{
                    name: Step(
                        partial(self._tidy_strays, name, step, check),
                        tier="strays",
                        fold=False,
                        help=step.help,
                    )
                    for name, step in self._stray_steps().items()
                },
                "by-hand": Step(
                    self._print_by_hand,
                    tier="strays",
                    fold=False,
                    help="Count the worktrees, branches and folders only you can judge",
                ),
                "uv": tool_cache(
                    "Prune the uv cache entries not in use", "uv", "cache", "prune"
                ),
                "docker-build": cache(
                    self._clear_docker_build, "Clear the Docker build cache"
                ),
                "homebrew": cache(
                    partial(
                        self._clear,
                        Cleaner(
                            ("brew", "cleanup", "--prune=all"),
                            preview=("brew", "cleanup", "--prune=all", "--dry-run"),
                            # it also uninstalls formulae nothing needs, which `packages` decides
                            env={"HOMEBREW_NO_AUTOREMOVE": "1"},
                        ),
                    ),
                    "Remove Homebrew downloads and old versions",
                ),
                "npm": tool_cache(
                    "Clear the npm cache", "npm", "cache", "clean", "--force"
                ),
                "mise": tool_cache("Clear the mise cache", "mise", "cache", "clear"),
                "trivy": tool_cache(
                    "Clear the Trivy caches", "trivy", "clean", "--all"
                ),
                "pre-commit": tool_cache(
                    "Clear the pre-commit cache", "pre-commit", "clean"
                ),
                "languages": cache(
                    self._clear_languages, "Clear the Poetry, pip and Go caches"
                ),
                "mole": cache(
                    self._clear_mole,
                    "Clear user caches with Mole, which also empties the Trash unless Mole's whitelist names ~/.Trash",
                    tier="heavy",
                ),
            },
            tiers=("strays", "caches", "heavy"),
            default_tier="strays",
        )

    def _stray_steps(self) -> dict[str, StrayStep]:
        def manager(
            tool: str,
            label: str,
            listing: tuple[str, ...],
            parse: Callable[[str], list[str]],
            uninstall: tuple[str, ...],
        ) -> Source:
            find = partial(self._manager_strays, tool, listing, parse, uninstall)
            return Source(label, find, tool)

        return {
            "packages": StrayStep(
                "Uninstall Homebrew, uv, cargo, npm, pnpm and Rust Strays",
                (
                    Source("Homebrew", self._brew_strays, "brew"),
                    manager(
                        "uv",
                        "uv tools",
                        ("tool", "list"),
                        core.uv_tools,
                        ("tool", "uninstall"),
                    ),
                    manager(
                        "cargo",
                        "cargo crates",
                        ("install", "--list"),
                        core.cargo_crates,
                        ("uninstall",),
                    ),
                    manager(
                        "npm",
                        "npm globals",
                        ("ls", "-g", "--depth=0", "--json"),
                        core.npm_globals,
                        ("uninstall", "-g"),
                    ),
                    manager(
                        "pnpm",
                        "pnpm globals",
                        ("ls", "-g", "--json"),
                        core.pnpm_globals,
                        ("remove", "-g"),
                    ),
                    Source(
                        "Rust toolchains",
                        self._rust_toolchain_strays,
                        "rustup",
                        quiet_when_missing=True,
                    ),
                    Source("Copies of mise tools", self._duplicate_strays, "mise"),
                ),
            ),
            "leftovers": StrayStep(
                "Remove dead links and old tool-manager folders",
                (
                    Source(
                        "PATH",
                        lambda search: core.dead_links(
                            search.path, Path.home(), map(Path, SYSTEM_BIN_DIRS)
                        ),
                    ),
                    Source(
                        "Old tool-manager folders",
                        lambda _: core.leftover_folders(Path.home()),
                    ),
                    Source("~/.local/bin", lambda _: core.local_bin_files(Path.home())),
                ),
            ),
            "apps": StrayStep(
                "List the apps no cask installed",
                (Source("Apps", self._app_strays),),
                macos_only=True,
            ),
            "github-keys": StrayStep(
                "Delete expired signing keys and list SSH keys",
                (
                    Source("GitHub signing keys", self._signing_key_strays, "gh"),
                    Source(
                        "GitHub SSH keys", self._ssh_key_strays, "gh", only_names=True
                    ),
                ),
            ),
            "skills": StrayStep(
                "Remove links to undeclared skills",
                (
                    Source(
                        "Skills",
                        lambda search: self._skill_strays(
                            {
                                key.removeprefix("skill:")
                                for key in search.keep
                                if key.startswith("skill:")
                            }
                        ),
                    ),
                ),
            ),
        }

    def _tidy_strays(
        self, name: str, step: StrayStep, check: bool
    ) -> StepOutcome | None:
        if step.macos_only and not IS_MACOS:
            return Skip("macOS only")
        looks = [self._look_for_tool(source) for source in step.sources]
        absent = [look.absent for look in looks if look.absent]
        if len(absent) == len(looks):
            return _skip(absent)
        may_ask = not (check or self.ctx.dry_run)
        try:
            # finding only reads, so a dry run finds them too
            with self.ctx.override_dry_run(False):
                looks = self._find_strays(looks, may_ask)
        except SystemExit as exc:
            # bake's runner keeps only the exit code
            if isinstance(exc.code, str):
                console.error(exc.code, markup=False)
            raise
        strays = [stray for look in looks for stray in look.strays]
        if check:
            for line in core.check_report(strays):
                console.text(line, stderr=False)
            for look in looks:
                if look.absent and look.absent.why == INACTIVE:
                    _print_skipped(look.source.label, look.absent)
        failed = check and bool(strays)
        for look in looks:
            if not look.unread:
                continue
            line = f"{look.source.label}: could not be read ({look.unread})"
            if look.source.only_names and not check:
                console.warning(line, markup=False)
            else:
                console.error(line, markup=False)
                failed = True
        if failed:
            raise typer.Exit(1)
        return None if check else self._remove_strays(name, looks)

    def _look_for_tool(self, source: Source) -> Look:
        try:
            absent = self._absent(source.tool) if source.tool else None
        except Unread as exc:
            return Look(source, unread=str(exc))
        return Look(source, absent=absent)

    def _find_strays(self, looks: Sequence[Look], may_ask: bool) -> list[Look]:
        """Adds to each source that can be read its Strays that no Keep list names, or why it could not be read after all."""
        roles = self._declared_roles()
        keep = core.keep_list(repo.ROOT, roles)
        path = [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
        search = Search(roles, path, keep, may_ask)

        def find(look: Look) -> Look:
            if look.absent or look.unread:
                return look
            try:
                strays = look.source.find(search)
            except Unread as exc:
                return look._replace(unread=str(exc))
            return look._replace(strays=[s for s in strays if s.key not in keep])

        return [find(look) for look in looks]

    def _declared_roles(self) -> list[str]:
        """This machine's roles, failing where a private declaration may be out of sight: what it declares would read as a Stray."""
        if repo.private_is_missing():
            raise SystemExit(
                "private/ is not checked out, so what it declares is unknown:"
                " run `git submodule update --init private`"
            )
        if not machines.machine_list(repo.ROOT):
            return []
        machine_id = self._machine_id()
        if machine_id is None:
            raise SystemExit(
                "This machine ID could not be read, so what its roles declare is unknown"
            )
        return machines.roles(repo.ROOT, machine_id)

    def _remove_strays(self, name: str, looks: list[Look]) -> StepOutcome | None:
        failed = left = 0
        brew_uninstalled = False
        for source, strays, absent, unread in looks:
            label = source.label
            if unread:
                continue
            if absent:
                if absent.why == INACTIVE or not source.quiet_when_missing:
                    _print_skipped(label, absent)
                continue
            need_you = sum(1 for s in strays if not s.remove)
            removable = [s for s in strays if s.remove]
            for stray in removable:
                if not self._remove(stray):
                    console.warning(f"Could not remove {stray.key}", markup=False)
                    failed += 1
                    need_you += 1
                    continue
                brew_uninstalled |= stray.kind in ("brew", "cask")
                if not self.ctx.dry_run:
                    console.success(f"Removed {stray.key}", markup=False)
            if self.ctx.dry_run and removable:
                console.info(f"{label}: would remove {len(removable)}")
            if need_you:
                console.info(f"{label}: {need_you} need you")
            elif not (self.ctx.dry_run and removable):
                console.success(f"{label}: clean")
            left += need_you
        # an uninstall can leave dependencies nothing needs any more
        if brew_uninstalled:
            self.ctx.run(["brew", "autoremove"])
        if failed:
            raise typer.Exit(1)
        notes = [f"{look.source.label} not checked" for look in looks if look.unread]
        if left:
            notes.insert(0, f"{left} need you")
        if not notes:
            return None
        hint = f"run `bake tidy --check --no-tiers --include {name}`" if left else ""
        return Warn(", ".join(notes), hint=hint)

    def _clear(self, cleaner: Cleaner, check: bool) -> Skip | None:
        tool, *_ = cleaner.clean
        command = self._command(tool)
        if isinstance(command, Absent):
            return _skip([command])
        shown = cleaner.preview if check else cleaner.clean
        if shown:
            self.ctx.run([*command, *shown[1:]], env=cleaner.env, stdin=cleaner.stdin)
        else:
            line = shlex.join((*command, *cleaner.clean[1:]))
            console.text(f"Would run `{line}`", stderr=False)
        return None

    def _clear_docker_build(self, check: bool) -> StepOutcome | None:
        if not self._absent("docker") and not self._docker_runs():
            return Skip("Docker is not running")
        # --all adds the build's helper and frontend images, never an image of the user's
        clean = ("docker", "builder", "prune", "--all", "--force")
        return self._clear(Cleaner(clean), check)

    def _clear_languages(self, check: bool) -> StepOutcome | None:
        languages: tuple[tuple[str, str, Callable[[], list[Cleaner]]], ...] = (
            ("Poetry", "poetry", self._poetry_cleaners),
            ("pip", "pip", lambda: [Cleaner(("pip", "cache", "purge"))]),
            ("Go", "go", lambda: [GO]),
        )
        absent: dict[str, Absent] = {}
        failed = False
        for label, tool, cleaners in languages:
            try:
                if gone := self._absent(tool):
                    absent[label] = gone
                    continue
                for cleaner in cleaners():
                    failed |= not self._clears(label, cleaner, check)
            except Unread as exc:
                console.error(f"{label}: could not be read ({exc})", markup=False)
                failed = True
        if len(absent) == len(languages):
            return _skip(absent.values())
        for label, gone in absent.items():
            _print_skipped(label, gone)
        if failed:
            raise typer.Exit(1)
        return None

    def _clears(self, label: str, cleaner: Cleaner, check: bool) -> bool:
        try:
            self._clear(cleaner, check)
        except typer.Exit:
            return False
        except OSError as exc:
            console.error(f"{label}: could not start ({exc})", markup=False)
            return False
        return True

    def _poetry_cleaners(self) -> list[Cleaner]:
        listing = self._listing("poetry", "cache", "list")
        return [
            Cleaner(("poetry", "cache", "clear", name, "--all", "--no-interaction"))
            for name in core.poetry_caches(listing)
        ]

    def _clear_mole(self, check: bool) -> StepOutcome | None:
        if not IS_MACOS:
            return Skip("macOS only")
        mole = Cleaner(
            ("mo", "clean"),
            preview=("mo", "clean", "--dry-run"),
            # on a terminal Mole asks for sudo, and the folded step hides the question
            stdin=subprocess.DEVNULL,
        )
        return self._clear(mole, check)

    def _absent(self, tool: str) -> Absent | None:
        command = self._command(tool)
        return command if isinstance(command, Absent) else None

    def _command(self, tool: str) -> tuple[str, ...] | Absent:
        """How to run a tool. The mise shim of a tool no config names fails, so that tool is run at its installed version."""
        found = shutil.which(tool)
        if found and not self._is_inactive_shim(tool, Path(found)):
            return (tool,)
        absent = Absent(tool, INACTIVE if found else NOT_INSTALLED)
        package = MISE_PACKAGES.get(tool)
        if package is None or not shutil.which("mise"):
            return absent
        listing = self._listing("mise", "ls", "--installed", "--json", package)
        installed = json.loads(listing or "[]")
        if not installed:
            return absent
        return ("mise", "x", f"{package}@{installed[-1]['version']}", "--", tool)

    def _is_inactive_shim(self, tool: str, found: Path) -> bool:
        if found.parts[-3:-1] != ("mise", "shims"):
            return False
        result = self._read(["mise", "which", tool])
        if result.returncode == 0:
            return False
        if "not currently active" in result.stderr:
            return True
        raise Unread(f"`mise which {tool}` exited {result.returncode}")

    def _print_by_hand(self) -> None:
        facts = (
            ("Git", self._repo_facts),
            ("Scratch folder", self._scratch_facts),
            ("Docker", self._docker_facts),
            ("Cargo registry", self._cargo_registry_facts),
        )
        for label, read in facts:
            try:
                lines = read()
            # these are only facts, so none may fail the run
            except (
                OSError,
                ValueError,
                LookupError,
                TypeError,
                RuntimeError,
                SystemExit,
            ) as exc:
                lines = [f"{label}: could not be read ({exc})"]
            for line in lines:
                console.text(line, stderr=False)

    def _repo_facts(self) -> list[str]:
        folders: list[Path] = []
        worktrees: list[tuple[float | None, str]] = []
        branches: list[tuple[float | None, str]] = []
        unread: list[str] = []
        for git_repo in by_hand.git_repos(core.repos_roots(repo.ROOT)):
            folders.append(git_repo)
            git = ("git", "-C", str(git_repo))
            try:
                trees = self._listing(
                    *git, "worktree", "list", "--porcelain", timeout=FACT_TIMEOUT
                )
                heads = self._listing(
                    *git,
                    "for-each-ref",
                    f"--format={by_hand.BRANCH_FORMAT}",
                    "refs/heads",
                    timeout=FACT_TIMEOUT,
                )
            except Unread as exc:
                unread.append(f"  {_tilde(git_repo)}: could not be read ({exc})")
                continue
            linked = by_hand.linked_worktrees(trees)
            folders += linked
            # git writes a worktree's `.git` file when it adds the worktree
            worktrees += [(by_hand.modified(t / ".git"), _tilde(t)) for t in linked]
            branches += [
                (committed, f"{name} in {_tilde(git_repo)}")
                for committed, name in by_hand.branches(heads)
            ]
        now = time.time()
        targets = by_hand.rust_targets(folders)
        return [
            by_hand.count_and_oldest("Git worktrees", worktrees, now),
            by_hand.count_and_oldest("Local branches", branches, now),
            *unread,
            *([f"Rust target folders: {len(targets)}"] if targets else []),
            *(f"  {_tilde(target)}" for target in targets),
        ]

    def _scratch_facts(self) -> list[str]:
        scratch = core.scratch_setting(repo.ROOT)
        return by_hand.scratch_folders(scratch, time.time()) if scratch else []

    def _docker_facts(self) -> list[str]:
        if self._absent("docker"):
            return []
        if not self._docker_runs(timeout=FACT_TIMEOUT):
            return ["Docker: not running"]
        listing = self._listing(
            *("docker", "system", "df", "--format", "{{json .}}"),
            timeout=FACT_TIMEOUT,
        )
        return by_hand.unused_in_docker(listing)

    def _docker_runs(self, timeout: int = READ_TIMEOUT) -> bool:
        return self._read(["docker", "info"], timeout=timeout).returncode == 0

    def _cargo_registry_facts(self) -> list[str]:
        registry = Path.home() / ".cargo" / "registry"
        return [f"Cargo registry: {_tilde(registry)}"] if registry.is_dir() else []

    def _remove(self, stray: Stray) -> bool:
        """Runs the commands in order and stops at the first that fails."""
        try:
            return all(
                self.ctx.run(list(cmd), check=False).returncode == 0
                for cmd in stray.remove
            )
        except OSError:
            return False

    def _read(
        self,
        cmd: Sequence[str],
        *,
        env: Mapping[str, str | None] | None = None,
        timeout: int = READ_TIMEOUT,
    ) -> subprocess.CompletedProcess[str]:
        """Runs a command that only reads, in a dry run too."""
        try:
            return self.ctx.run(
                list(cmd),
                env=env,
                timeout=timeout,
                capture_output=True,
                stream=False,
                echo=False,
                check=False,
                dry_run=False,
            )
        except OSError as exc:
            raise Unread(f"`{shlex.join(cmd)}` could not start: {exc}") from exc
        except subprocess.TimeoutExpired as exc:
            raise Unread(
                f"`{shlex.join(cmd)}` gave no answer in {timeout} seconds"
            ) from exc

    def _listing(
        self, *cmd: str, ok: tuple[int, ...] = (0,), timeout: int = READ_TIMEOUT
    ) -> str:
        result = self._read(cmd, timeout=timeout)
        if result.returncode not in ok:
            raise Unread(f"`{shlex.join(cmd)}` exited {result.returncode}")
        return result.stdout

    def _app_strays(self, _: Search) -> list[Stray]:
        info = ""
        if not self._absent("brew"):
            info = self._listing("brew", "info", "--cask", "--installed", "--json=v2")
        owned = core.apps_owned_by_casks(info)
        # a pkg cask names its receipts, not the apps they install
        for pattern in core.cask_receipt_patterns(info):
            # pkgutil exits 1 when no receipt matches
            ids = self._listing("pkgutil", f"--pkgs={pattern}", ok=(0, 1))
            for pkg in ids.split():
                owned |= core.receipt_apps(self._listing("pkgutil", "--files", pkg))
        return core.app_strays(APPLICATIONS, owned)

    def _signing_key_strays(self, search: Search) -> list[Stray]:
        key = signing.SigningKey.for_this_machine(self.ctx, may_ask=search.may_ask)
        found = key.github_keys()
        if found is None:
            raise Unread("gh could not list them")
        return core.signing_key_strays(found, key.local_key_id(), key.now())

    def _ssh_key_strays(self, _: Search) -> list[Stray]:
        cmd = ("gh", "api", "--paginate", "--slurp", "user/keys")
        result = self._read(
            cmd,
            # the stored gh login, and no colour in the JSON (bake runs it in a pty)
            env={**dict.fromkeys(signing.GH_TOKEN_VARS), "NO_COLOR": "1"},
        )
        if result.returncode:
            if signing.lacks_scope(result.stderr):
                # reading takes less, but the delete command Tidy names needs this one
                raise Unread(
                    "gh needs the admin:public_key scope:"
                    " run `gh auth refresh -h github.com -s admin:public_key`"
                )
            reason = signing.gh_error(result.stderr)
            raise Unread(f"`{shlex.join(cmd)}` exited {result.returncode}: {reason}")
        return core.ssh_key_strays(result.stdout)

    def _rust_toolchain_strays(self, _: Search) -> list[Stray]:
        listing = self._listing("rustup", "toolchain", "list")
        pins = core.rust_pins(core.repos_roots(repo.ROOT))
        return core.rust_toolchain_strays(listing, pins)

    def _duplicate_strays(self, search: Search) -> list[Stray]:
        return core.duplicate_strays(self._copies(search.path), Path.home())

    def _copies(self, path: list[Path]) -> list[core.Copy]:
        tool_bins = {
            key: [Path(p) for p in self._listing("mise", "bin-paths", key).split()]
            for key in sorted(core.declared_mise_tools(repo.ROOT))
        }
        ignore = [
            *map(Path, SYSTEM_BIN_DIRS),
            # mise shims and virtualenvs are not installs
            *(
                p
                for p in path
                if p.parts[-2:] == ("mise", "shims") or core.is_virtualenv_bin(p)
            ),
        ]
        listing = self._listing("mise", "ls", "--installed", "--json")
        return core.other_copies(tool_bins, path, ignore, core.mise_installs(listing))

    def _brew_strays(self, search: Search) -> list[Stray]:
        found = brewfiles.paths(repo.ROOT, search.roles)
        if not found:
            return []
        # each listing counts the other Brewfile's apps as undeclared, so a Stray is in every listing
        listings = [core.cleanup_listing(self._undeclared_in(f)) for f in found]

        def in_all(kind: str) -> list[str]:
            return [n for n in listings[0][kind] if all(n in l[kind] for l in listings)]

        # a formula something depends on goes with brew autoremove instead
        leaves = set(self._listing("brew", "leaves").split())
        return [
            *(
                Stray("brew", name, remove=(("brew", "uninstall", name),))
                for name in in_all("formulae")
                if name in leaves
            ),
            *(
                Stray("cask", name, remove=(("brew", "uninstall", "--cask", name),))
                for name in in_all("casks")
            ),
        ]

    def _undeclared_in(self, brewfile: Path) -> str:
        cmd = ("brew", "bundle", "cleanup", "--file", str(brewfile))
        result = self._read(cmd)
        # it exits 1 both when it would remove something and when it fails
        if result.returncode and "Would " not in result.stdout:
            raise Unread(f"`{shlex.join(cmd)}` exited {result.returncode}")
        return result.stdout

    def _manager_strays(
        self,
        tool: str,
        listing: tuple[str, ...],
        parse: Callable[[str], list[str]],
        uninstall: tuple[str, ...],
        _: Search,
    ) -> list[Stray]:
        command = self._command(tool)
        if isinstance(command, Absent):
            raise Unread(_skip([command]).reason)
        return [
            Stray(tool, name, remove=((*command, *uninstall, name),))
            for name in parse(self._listing(*command, *listing))
        ]
