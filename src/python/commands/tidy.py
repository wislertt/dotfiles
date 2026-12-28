import json
import os
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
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
                    "Clear user caches with Mole, which also empties the Trash",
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
                    Source("GitHub SSH keys", self._ssh_key_strays, "gh"),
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
        missing = [s.tool for s in step.sources if self._is_missing(s)]
        if len(missing) == len(step.sources):
            tools = [tool for tool in dict.fromkeys(missing) if tool]
            verb = "is" if len(tools) == 1 else "are"
            return Skip(f"{', '.join(tools)} {verb} not installed")
        may_ask = not (check or self.ctx.dry_run)
        try:
            # finding only reads, so a dry run finds them too
            with self.ctx.override_dry_run(False):
                found, unread = self._find_strays(step.sources, may_ask)
        except SystemExit as exc:
            # bake's runner keeps only the exit code
            if isinstance(exc.code, str):
                console.error(exc.code, markup=False)
            raise
        strays = [stray for _, here in found for stray in here]
        if check:
            for line in core.check_report(strays):
                console.text(line, stderr=False)
        for line in unread:
            console.error(line, markup=False)
        if unread or (check and strays):
            raise typer.Exit(1)
        return None if check else self._remove_strays(name, found)

    def _is_missing(self, source: Source) -> bool:
        return source.tool is not None and self._command(source.tool) is None

    def _find_strays(
        self, sources: Sequence[Source], may_ask: bool
    ) -> tuple[list[tuple[Source, list[Stray]]], list[str]]:
        """The Strays of each source that no Keep list names, and a line for each source that could not be read."""
        roles = self._declared_roles()
        keep = core.keep_list(repo.ROOT, roles)
        path = [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
        search = Search(roles, path, keep, may_ask)
        found: list[tuple[Source, list[Stray]]] = []
        unread: list[str] = []
        for source in sources:
            strays: list[Stray] = []
            try:
                if not self._is_missing(source):
                    strays = source.find(search)
            except Unread as exc:
                unread.append(f"{source.label}: could not be read ({exc})")
            found.append((source, [s for s in strays if s.key not in keep]))
        return found, unread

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

    def _remove_strays(
        self, name: str, found: list[tuple[Source, list[Stray]]]
    ) -> StepOutcome | None:
        failed = left = 0
        brew_uninstalled = False
        for source, here in found:
            label = source.label
            if self._is_missing(source):
                if not source.quiet_when_missing:
                    console.info(f"{label}: skipped, {source.tool} is not installed")
                continue
            need_you = sum(1 for s in here if not s.remove)
            removable = [s for s in here if s.remove]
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
        if left:
            return Warn(
                f"{left} need you",
                hint=f"run `bake tidy --check --no-tiers --include {name}`",
            )
        return None

    def _clear(self, cleaner: Cleaner, check: bool) -> Skip | None:
        tool, *_ = cleaner.clean
        command = self._command(tool)
        if command is None:
            return Skip(f"{tool} is not installed")
        shown = cleaner.preview if check else cleaner.clean
        if shown:
            self.ctx.run([*command, *shown[1:]], env=cleaner.env, stdin=cleaner.stdin)
        else:
            line = shlex.join((*command, *cleaner.clean[1:]))
            console.text(f"Would run `{line}`", stderr=False)
        return None

    def _clear_docker_build(self, check: bool) -> StepOutcome | None:
        if self._command("docker") and not self._docker_runs():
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
        installed = [tool for _, tool, _ in languages if self._command(tool)]
        if not installed:
            tools = ", ".join(tool for _, tool, _ in languages)
            return Skip(f"{tools} are not installed")
        failed = False
        for label, tool, cleaners in languages:
            if tool not in installed:
                console.info(f"{label}: skipped, {tool} is not installed")
                continue
            try:
                todo = cleaners()
            except Unread as exc:
                console.error(f"{label}: could not be read ({exc})", markup=False)
                failed = True
                continue
            for cleaner in todo:
                try:
                    self._clear(cleaner, check)
                except typer.Exit:
                    failed = True
                except OSError as exc:
                    console.error(f"{label}: could not start ({exc})", markup=False)
                    failed = True
        if failed:
            raise typer.Exit(1)
        return None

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

    def _command(self, tool: str) -> tuple[str, ...] | None:
        """How to run a tool, or None when it is not installed. The mise shim of a tool no config names fails, so that tool is run at its installed version."""
        found = shutil.which(tool)
        if found and not self._is_inactive_shim(tool, Path(found)):
            return (tool,)
        package = MISE_PACKAGES.get(tool)
        if package is None or not shutil.which("mise"):
            return None
        listing = self._listing("mise", "ls", "--installed", "--json", package)
        installed = json.loads(listing or "[]")
        if not installed:
            return None
        return ("mise", "x", f"{package}@{installed[-1]['version']}", "--", tool)

    def _is_inactive_shim(self, tool: str, found: Path) -> bool:
        if found.parts[-3:-1] != ("mise", "shims"):
            return False
        return self._read(["mise", "which", tool]).returncode != 0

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
        if not self._command("docker"):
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
        if self._command("brew"):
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
        result = self._read(
            ["gh", "api", "--paginate", "--slurp", "user/keys"],
            # the stored gh login, and no colour in the JSON (bake runs it in a pty)
            env={**dict.fromkeys(signing.GH_TOKEN_VARS), "NO_COLOR": "1"},
        )
        if result.returncode:
            raise Unread(
                "gh needs the read:public_key scope:"
                " run `gh auth refresh -h github.com -s read:public_key`"
            )
        return core.ssh_key_strays(result.stdout)

    def _rust_toolchain_strays(self, _: Search) -> list[Stray]:
        listing = self._listing("rustup", "toolchain", "list")
        pins = core.rust_pins(core.repos_roots(repo.ROOT))
        return core.rust_toolchain_strays(listing, pins)

    def _duplicate_strays(self, search: Search) -> list[Stray]:
        return core.duplicate_strays(self._copies(search.path), Path.home())

    def _copies(self, path: list[Path]) -> list[core.Copy]:
        tool_bins: dict[str, list[Path]] = {}
        for key in sorted(core.declared_mise_tools(repo.ROOT)):
            result = self._read(["mise", "bin-paths", key])
            # it fails for a tool not installed yet, which has no duplicates
            if result.returncode == 0:
                tool_bins[key] = [Path(p) for p in result.stdout.split()]
        ignore = [
            *map(Path, SYSTEM_BIN_DIRS),
            # mise shims and project virtualenvs are not installs
            *(p for p in path if p.parts[-2:] in (("mise", "shims"), (".venv", "bin"))),
        ]
        return core.other_copies(tool_bins, path, ignore)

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
        command = self._command(tool) or (tool,)
        return [
            Stray(tool, name, remove=((*command, *uninstall, name),))
            for name in parse(self._listing(*command, *listing))
        ]
