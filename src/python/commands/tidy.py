import json
import os
import shlex
import shutil
import sys
import time
from collections.abc import Callable
from functools import partial
from pathlib import Path
from typing import Annotated, Unpack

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
from src.python.core import brewfiles, by_hand, repo, signing, skills
from src.python.core import tidy as core
from src.python.core.tidy import Stray

APPLICATIONS = Path("/Applications")
IS_MACOS = sys.platform == "darwin"
# System directories are read-only even to sudo, so nothing in them is reported
SYSTEM_BIN_DIRS = ("/usr/bin", "/bin", "/usr/sbin", "/sbin")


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
        def strays(name: str, help: str) -> Step:
            run = partial(self._tidy_strays, name, check)
            return Step(run, tier="strays", fold=False, help=help)

        def cache(
            run: Callable[[bool], StepOutcome | None], help: str, tier: str = "caches"
        ) -> Step:
            return Step(partial(run, check), tier=tier, fold=not check, help=help)

        def tool_cache(
            *clean: str, help: str, preview: tuple[str, ...] | None = None
        ) -> Step:
            return cache(
                lambda check: self._clear_tool_cache(check, clean, preview), help
            )

        return Steps(
            {
                "packages": strays(
                    "packages",
                    "Uninstall Homebrew, uv, cargo, npm, pnpm and Rust Strays",
                ),
                "leftovers": strays(
                    "leftovers", "Remove dead links and old tool-manager folders"
                ),
                "apps": strays("apps", "List the apps no cask installed"),
                "github-keys": strays(
                    "github-keys", "Delete expired signing keys and list SSH keys"
                ),
                "skills": strays("skills", "Remove links to undeclared skills"),
                "by-hand": Step(
                    self._print_by_hand,
                    tier="strays",
                    fold=False,
                    help="Count the worktrees, branches and folders only you can judge",
                ),
                "uv": tool_cache(
                    "uv", "cache", "prune", help="Prune the uv cache entries not in use"
                ),
                "docker-build": cache(
                    self._clear_docker_build, "Clear the Docker build cache"
                ),
                "homebrew": tool_cache(
                    "brew",
                    "cleanup",
                    "--prune=all",
                    preview=("brew", "cleanup", "--prune=all", "--dry-run"),
                    help="Remove Homebrew downloads and old versions",
                ),
                "npm": tool_cache(
                    "npm", "cache", "clean", "--force", help="Clear the npm cache"
                ),
                "mise": tool_cache(
                    "mise", "cache", "clear", help="Clear the mise cache"
                ),
                "trivy": cache(self._clear_trivy, "Clear the Trivy caches"),
                "pre-commit": tool_cache(
                    "pre-commit", "clean", help="Clear the pre-commit cache"
                ),
                "languages": cache(
                    self._clear_languages, "Clear the Poetry, pip and Go caches"
                ),
                "mole": cache(
                    self._clear_mole, "Clear user caches with Mole", tier="heavy"
                ),
            },
            tiers=("strays", "caches", "heavy"),
            default_tier="strays",
        )

    def _tidy_strays(self, step: str, check: bool) -> StepOutcome | None:
        if step == "apps" and not IS_MACOS:
            return Skip("macOS only")
        sources = core.SOURCES[step]
        missing = [tool for _, _, tool in sources if tool and not shutil.which(tool)]
        if len(missing) == len(sources):
            tools = list(dict.fromkeys(missing))
            verb = "is" if len(tools) == 1 else "are"
            return Skip(f"{', '.join(tools)} {verb} not installed")
        try:
            strays = self._find_strays(step)
        except SystemExit as exc:
            # bake's runner keeps only the exit code
            if isinstance(exc.code, str):
                console.error(exc.code)
            raise
        if check:
            for line in core.check_report(strays):
                console.echo(line)
            if strays:
                raise typer.Exit(1)
            return None
        return self._remove_strays(step, strays)

    def _remove_strays(self, step: str, strays: list[Stray]) -> StepOutcome | None:
        failed = left = 0
        brew_uninstalled = False
        for label, kinds, tool in core.SOURCES[step]:
            if tool and not shutil.which(tool):
                if tool not in core.QUIET_WHEN_MISSING:
                    console.info(f"{label}: skipped, {tool} is not installed")
                continue
            here = [s for s in strays if s.kind in kinds]
            need_you = sum(1 for s in here if not s.remove)
            removable = [s for s in here if s.remove]
            for stray in removable:
                if not self._remove(stray):
                    console.warning(f"Could not remove {stray.key}")
                    failed += 1
                    need_you += 1
                    continue
                brew_uninstalled |= stray.kind in ("brew", "cask")
                if not self.ctx.dry_run:
                    console.success(f"Removed {stray.key}")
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
                f"{left} need you", hint=f"run `bake tidy --check -n --include {step}`"
            )
        return None

    def _clear(
        self,
        check: bool,
        clean: tuple[str, ...],
        preview: tuple[str, ...] | None = None,
    ) -> None:
        if not check:
            self.ctx.run(list(clean))
        elif preview:
            self.ctx.run(list(preview))
        else:
            console.echo(f"Would run `{shlex.join(clean)}`")

    def _clear_tool_cache(
        self, check: bool, clean: tuple[str, ...], preview: tuple[str, ...] | None
    ) -> StepOutcome | None:
        if not shutil.which(clean[0]):
            return Skip(f"{clean[0]} is not installed")
        self._clear(check, clean, preview)
        return None

    def _clear_docker_build(self, check: bool) -> StepOutcome | None:
        if not shutil.which("docker"):
            return Skip("docker is not installed")
        if self._manager_output("docker", "info") is None:
            return Skip("Docker is not running")
        self._clear(check, ("docker", "builder", "prune", "--all", "--force"))
        return None

    def _clear_trivy(self, check: bool) -> StepOutcome | None:
        trivy = self._mise_tool("trivy")
        if trivy is None:
            return Skip("trivy is not installed")
        self._clear(check, (*trivy, "clean", "--all"))
        return None

    def _clear_languages(self, check: bool) -> StepOutcome | None:
        cleaners: list[tuple[tuple[str, ...], tuple[str, ...] | None]] = []
        missing: list[str] = []
        if shutil.which("poetry"):
            listing = self._manager_output("poetry", "cache", "list") or ""
            cleaners += [
                (
                    ("poetry", "cache", "clear", name, "--all", "--no-interaction"),
                    None,
                )
                for name in core.poetry_caches(listing)
            ]
        else:
            missing.append("Poetry: skipped, poetry is not installed")
        if shutil.which("pip"):
            cleaners.append((("pip", "cache", "purge"), None))
        else:
            missing.append("pip: skipped, pip is not installed")
        if go := self._mise_tool("go"):
            caches = ("-cache", "-modcache")
            cleaners.append(((*go, "clean", *caches), (*go, "clean", "-n", *caches)))
        else:
            missing.append("Go: skipped, go is not installed")
        if len(missing) == 3:
            return Skip("poetry, pip, go are not installed")
        for line in missing:
            console.info(line)
        failed = False
        for clean, preview in cleaners:
            try:
                self._clear(check, clean, preview)
            except typer.Exit:
                failed = True
        if failed:
            raise typer.Exit(1)
        return None

    def _clear_mole(self, check: bool) -> StepOutcome | None:
        if not IS_MACOS:
            return Skip("macOS only")
        # without a terminal Mole skips the system caches that need sudo
        return self._clear_tool_cache(
            check, ("mo", "clean"), ("mo", "clean", "--dry-run")
        )

    def _mise_tool(self, tool: str) -> tuple[str, ...] | None:
        """How to run a tool that mise may hold without any config naming it, where its shim fails."""
        listing = self._manager_output("mise", "ls", "--installed", "--json", tool)
        if installed := json.loads(listing or "[]"):
            version = installed[-1]["version"]
            return ("mise", "x", f"{tool}@{version}", "--", tool)
        return (tool,) if shutil.which(tool) else None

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
            except (OSError, ValueError, RuntimeError, SystemExit) as exc:
                lines = [f"{label}: could not be read ({exc})"]
            for line in lines:
                console.echo(line)

    def _repo_facts(self) -> list[str]:
        folders: list[Path] = []
        worktrees: list[tuple[float | None, str]] = []
        branches: list[tuple[float | None, str]] = []
        for git_repo in by_hand.git_repos(core.repos_roots(repo.ROOT)):
            git = ("git", "-C", str(git_repo))
            listing = self._manager_output(*git, "worktree", "list", "--porcelain")
            linked = by_hand.linked_worktrees(listing or "")
            folders += [git_repo, *linked]
            # git writes a worktree's `.git` file when it adds the worktree
            worktrees += [(by_hand.modified(t / ".git"), _tilde(t)) for t in linked]
            listing = self._manager_output(
                *git, "for-each-ref", f"--format={by_hand.BRANCH_FORMAT}", "refs/heads"
            )
            branches += [
                (committed, f"{name} in {_tilde(git_repo)}")
                for committed, name in by_hand.other_branches(listing or "")
            ]
        now = time.time()
        targets = by_hand.rust_targets(folders)
        return [
            by_hand.count_and_oldest("Git worktrees", worktrees, now),
            by_hand.count_and_oldest(
                "Local branches, without each repo's checked-out one", branches, now
            ),
            *([f"Rust target folders: {len(targets)}"] if targets else []),
            *(f"  {_tilde(target)}" for target in targets),
        ]

    def _scratch_facts(self) -> list[str]:
        return by_hand.scratch_folders(Path(by_hand.SCRATCH).expanduser(), time.time())

    def _docker_facts(self) -> list[str]:
        if not shutil.which("docker"):
            return []
        images = self._manager_output("docker", "image", "ls", "--quiet")
        if images is None:
            return ["Docker: not running"]
        containers = self._manager_output("docker", "ps", "--all", "--quiet") or ""
        volumes = self._manager_output(
            "docker", "volume", "ls", "--quiet", "--filter", "dangling=true"
        )
        image_count = len(set(images.split()))
        return [
            f"Docker images: {image_count} (containers: {len(containers.split())})",
            f"Docker volumes no container uses: {len((volumes or '').split())}",
        ]

    def _cargo_registry_facts(self) -> list[str]:
        registry = Path.home() / ".cargo" / "registry"
        return [f"Cargo registry: {_tilde(registry)}"] if registry.is_dir() else []

    def _remove(self, stray: Stray) -> bool:
        """Runs the commands in order and stops at the first that fails."""
        return all(
            self.ctx.run(list(cmd), check=False).returncode == 0 for cmd in stray.remove
        )

    def _manager_output(self, *cmd: str, ok: tuple[int, ...] = (0,)) -> str | None:
        """None when the manager is not installed or fails."""
        if not shutil.which(cmd[0]):
            return None
        result = self.ctx.run(
            list(cmd),
            capture_output=True,
            stream=False,
            echo=False,
            check=False,
            # it only reads, and a dry run needs the listing too
            dry_run=False,
        )
        return result.stdout if result.returncode in ok else None

    def _find_strays(self, step: str) -> list[Stray]:
        """The Strays of one step that no Keep list names."""
        may_ask = not self.ctx.dry_run
        # finding only reads, so a dry run finds them too
        with self.ctx.override_dry_run(False):
            roles = self._roles()
            keep = core.keep_list(repo.ROOT, roles)
            path = [Path(p) for p in os.environ.get("PATH", "").split(os.pathsep) if p]
            match step:
                case "packages":
                    found = [
                        *self._brew_strays(roles),
                        *self._manager_strays(),
                        *self._rust_toolchain_strays(),
                        *core.duplicate_strays(self._copies(path), Path.home()),
                    ]
                case "leftovers":
                    found = core.filesystem_strays(
                        path, Path.home(), map(Path, SYSTEM_BIN_DIRS)
                    )
                case "apps":
                    found = self._app_strays()
                case "github-keys":
                    found = [
                        *self._signing_key_strays(may_ask),
                        *self._ssh_key_strays(),
                    ]
                case "skills":
                    found = self._skill_strays(
                        {k.partition(":")[2] for k in keep if k.startswith("skill:")}
                    )
                case _:
                    raise ValueError(f"No Strays are looked for in {step!r}")
        return [s for s in found if s.key not in keep]

    def _app_strays(self) -> list[Stray]:
        info = (
            self._manager_output("brew", "info", "--cask", "--installed", "--json=v2")
            or ""
        )
        owned = core.apps_owned_by_casks(info)
        # a pkg cask names its receipts, not the apps they install
        for pattern in core.cask_receipt_patterns(info):
            ids = self._manager_output("pkgutil", f"--pkgs={pattern}") or ""
            for pkg in ids.split():
                files = self._manager_output("pkgutil", "--files", pkg) or ""
                owned |= core.receipt_apps(files)
        return core.app_strays(APPLICATIONS, owned)

    def _signing_key_strays(self, may_ask: bool) -> list[Stray]:
        key = signing.SigningKey.for_this_machine(self.ctx)
        # it would open a browser for a missing gh scope
        key.interactive = key.interactive and may_ask
        found = key.github_keys()
        if found is None:
            return []
        return core.signing_key_strays(found, key.local_key_id(), key.now())

    def _ssh_key_strays(self) -> list[Stray]:
        result = self.ctx.run(
            ["gh", "api", "--paginate", "--slurp", "user/keys"],
            # the stored gh login, and no colour in the JSON (bake runs it in a pty)
            env={**dict.fromkeys(signing.GH_TOKEN_VARS), "NO_COLOR": "1"},
            capture_output=True,
            stream=False,
            echo=False,
            check=False,
        )
        if result.returncode:
            console.warning(
                "GitHub SSH keys: not checked, gh needs the read:public_key scope:"
                " run `gh auth refresh -h github.com -s read:public_key`"
            )
            return []
        return core.ssh_key_strays(result.stdout)

    def _rust_toolchain_strays(self) -> list[Stray]:
        listing = self._manager_output("rustup", "toolchain", "list")
        if not listing:
            return []
        pins = core.rust_pins(core.repos_roots(repo.ROOT))
        return core.rust_toolchain_strays(listing, pins)

    def _copies(self, path: list[Path]) -> list[core.Copy]:
        tool_bins: dict[str, list[Path]] = {}
        for key in sorted(core.declared_mise_tools(repo.ROOT)):
            out = self._manager_output("mise", "bin-paths", key)
            # not installed yet: nothing to be a duplicate of
            if out and out.strip():
                tool_bins[key] = [Path(p) for p in out.split()]
        ignore = [
            *map(Path, SYSTEM_BIN_DIRS),
            # mise shims and project virtualenvs are not installs
            *(p for p in path if p.parts[-2:] in (("mise", "shims"), (".venv", "bin"))),
        ]
        return core.other_copies(tool_bins, path, ignore)

    def _brew_strays(self, roles: list[str]) -> list[Stray]:
        found = brewfiles.paths(repo.ROOT, roles)
        if not found:
            return []
        # each listing counts the other Brewfile's apps as undeclared, so a Stray is in every listing
        listings = [
            core.cleanup_listing(
                self._manager_output(
                    "brew", "bundle", "cleanup", "--file", str(f), ok=(0, 1)
                )
                or ""
            )
            for f in found
        ]

        def in_all(kind: str) -> list[str]:
            return [n for n in listings[0][kind] if all(n in l[kind] for l in listings)]

        # a formula something depends on goes with brew autoremove instead
        leaves = set((self._manager_output("brew", "leaves") or "").split())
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

    def _manager_strays(self) -> list[Stray]:
        managers = (
            ("uv", ("uv", "tool", "list"), core.uv_tools, ("uv", "tool", "uninstall")),
            (
                "cargo",
                ("cargo", "install", "--list"),
                core.cargo_crates,
                ("cargo", "uninstall"),
            ),
            (
                "npm",
                ("npm", "ls", "-g", "--depth=0", "--json"),
                core.npm_globals,
                ("npm", "uninstall", "-g"),
            ),
            (
                "pnpm",
                ("pnpm", "ls", "-g", "--json"),
                core.pnpm_globals,
                ("pnpm", "remove", "-g"),
            ),
        )
        return [
            Stray(kind, name, remove=((*uninstall, name),))
            for kind, listing, parse, uninstall in managers
            if (out := self._manager_output(*listing)) is not None
            for name in parse(out)
        ]
