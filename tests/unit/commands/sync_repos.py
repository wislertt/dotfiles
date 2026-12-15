"""Real temporary git repos for the sync commands: two bare origins and a public clone with private as a submodule."""

import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import typer
from bake.utils.settings import PlatformType

TAG = "a1b2c3"
WORKING = f"working-{TAG}"
# Isolates git from the machine's config: no signing, no hooks, local file URLs allowed
GITCONFIG = """\
[user]
\tname = Test
\temail = test@example.com
[init]
\tdefaultBranch = main
[commit]
\tgpgsign = false
[protocol "file"]
\tallow = always
[advice]
\tdetachedHead = false
"""


def isolate(config: Path) -> dict[str, str]:
    """The env that points git at the fixture's own config; tests also set it for the command under test."""
    config.write_text(GITCONFIG)
    return {"GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_NOSYSTEM": "1"}


def git(path: Path, *args: str) -> str:
    return subprocess.run(
        ["git", "-C", str(path), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


class GitCtx:
    """Stands in for the bake context but runs each command for real."""

    def __init__(self) -> None:
        self.dry_run = False
        self.platform: PlatformType = "macos"
        self.obj = SimpleNamespace(is_standalone_bakefile=False)

    def run(
        self, cmd: list[str] | str, **kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        done = subprocess.run(
            cmd.split() if isinstance(cmd, str) else cmd,
            cwd=kwargs.get("cwd"),
            capture_output=True,
            text=True,
            check=False,
        )
        if kwargs.get("check", True) and done.returncode:
            raise typer.Exit(
                done.returncode
            )  # like bake, raising on failure by default
        return done


class Repos:
    """The fixture's repos; each method sets up one state the sync commands must handle."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.private_origin = root / "origin-private.git"
        self.public_origin = root / "origin-public.git"
        self.public = root / "public"
        self.private = self.public / "private"

    @classmethod
    def create(cls, root: Path) -> Repos:
        """Slow (about a second of git), so build once and `copy` per test."""
        new = cls(root)
        seed = root / "seed"
        root.mkdir(parents=True)
        git(root, "init", "-q", "--bare", str(new.private_origin))
        git(root, "init", "-q", "--bare", str(new.public_origin))
        git(root, "clone", "-q", str(new.private_origin), str(seed / "private"))
        cls._commit(seed / "private", "README.md", "private\n")
        git(seed / "private", "push", "-q", "origin", "main")
        git(root, "clone", "-q", str(new.public_origin), str(seed / "public"))
        # relative to public's origin, so a copied tree still finds its own private origin
        git(
            seed / "public",
            "submodule",
            "add",
            "-q",
            "../origin-private.git",
            "private",
        )
        cls._commit(seed / "public", "README.md", "public\n")
        git(seed / "public", "push", "-q", "origin", "main")
        shutil.rmtree(seed)
        git(
            root,
            "clone",
            "-q",
            "--recurse-submodules",
            str(new.public_origin),
            str(new.public),
        )
        return new

    def copy(self, root: Path) -> Repos:
        shutil.copytree(self.root, root, symlinks=True)
        new = Repos(root)
        git(new.public, "remote", "set-url", "origin", str(new.public_origin))
        git(new.public, "config", "submodule.private.url", str(new.private_origin))
        git(new.private, "remote", "set-url", "origin", str(new.private_origin))
        return new

    @staticmethod
    def _commit(path: Path, name: str, text: str) -> None:
        (path / name).write_text(text)
        git(path, "add", "-A")
        git(path, "commit", "-q", "-m", f"add {name}")

    def edit(self, path: Path, name: str, text: str = "changed\n") -> None:
        (path / name).write_text(text)

    def commit(self, path: Path, name: str, text: str = "committed\n") -> None:
        self._commit(path, name, text)

    def land_elsewhere(self, origin: Path, name: str) -> str:
        """Another machine pushes a commit to the origin's main; returns its sha."""
        other = self.root / f"elsewhere-{origin.stem}"
        if not other.exists():
            git(self.root, "clone", "-q", str(origin), str(other))
        git(other, "pull", "-q", "origin", "main")
        self._commit(other, name, "elsewhere\n")
        git(other, "push", "-q", "origin", "main")
        return self.head(other)

    def land_both_elsewhere(self, name: str) -> str:
        """Another machine lands private, then public pinning it; returns private's sha."""
        landed = self.land_elsewhere(self.private_origin, name)
        other = self.root / "elsewhere-public"
        if not other.exists():
            git(self.root, "clone", "-q", str(self.public_origin), str(other))
        git(other, "pull", "-q", "origin", "main")
        git(other, "update-index", "--cacheinfo", f"160000,{landed},private")
        git(other, "commit", "-q", "-m", "chore: bump private")
        git(other, "push", "-q", "origin", "main")
        return landed

    def squash_merge_pr(
        self, path: Path, origin: Path, number: int, review_fix: str | None = None
    ) -> str:
        """The owner squash merges PR `number`; `review_fix` leaves its head only on the PR ref."""
        git(path, "push", "-q", "-u", "origin", WORKING)
        other = self.root / f"merger-{origin.stem}"
        if not other.exists():
            git(self.root, "clone", "-q", str(origin), str(other))
        git(other, "fetch", "-q", "origin")
        if review_fix:
            git(other, "switch", "-q", "-C", WORKING, f"origin/{WORKING}")
            self._commit(other, review_fix, "fix\n")
            git(other, "push", "-q", "origin", WORKING)
        head = git(other, "rev-parse", f"origin/{WORKING}")
        git(origin, "update-ref", f"refs/pull/{number}/head", head)
        git(other, "switch", "-q", "-C", "main", "origin/main")
        git(other, "merge", "-q", "--squash", f"origin/{WORKING}")
        git(other, "commit", "-q", "-m", f"feat: the PR (#{number})")
        git(other, "push", "-q", "origin", "main")
        if review_fix:
            git(other, "push", "-q", "origin", "--delete", WORKING)
        return head

    def finish(self, path: Path) -> None:
        """What Sync does after a merged PR: the working branch reset to the new origin/main."""
        git(path, "fetch", "-q", "origin")
        git(path, "switch", "-q", WORKING)
        git(path, "reset", "-q", "--hard", "origin/main")

    def on_branch(self, path: Path, branch: str) -> None:
        git(path, "switch", "-q", "-C", branch)

    def detach(self, path: Path, ref: str = "HEAD") -> None:
        git(path, "switch", "-q", "--detach", ref)

    def branch(self, path: Path) -> str | None:
        return (
            subprocess.run(
                ["git", "-C", str(path), "symbolic-ref", "--quiet", "--short", "HEAD"],
                capture_output=True,
                text=True,
                check=False,
            ).stdout.strip()
            or None
        )

    def branches(self, path: Path) -> set[str]:
        return set(
            git(path, "for-each-ref", "--format=%(refname:short)", "refs/heads").split()
        )

    def remote_branches(self, origin: Path) -> set[str]:
        return set(
            git(
                origin, "for-each-ref", "--format=%(refname:short)", "refs/heads"
            ).split()
        )

    def subjects(self, path: Path, ref: str = "HEAD") -> list[str]:
        return git(path, "log", "--format=%s", ref).splitlines()

    def files(self, path: Path, ref: str = "HEAD") -> list[str]:
        return git(path, "show", "--name-only", "--format=", ref).splitlines()

    def head(self, path: Path) -> str:
        return git(path, "rev-parse", "HEAD")

    def pointer(self, ref: str = "HEAD") -> str:
        return git(self.public, "rev-parse", f"{ref}:private")

    def uncommitted(self, path: Path) -> str:
        return git(path, "status", "--porcelain")
