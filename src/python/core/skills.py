"""Skill declarations, shared by Global skills and Repo skills; names no bakelib and no installer CLI."""

import os
from collections import Counter
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlsplit

import yaml

MANIFEST_FILE = "apm.yml"
LOCK_FILE = "apm.lock.yaml"
GITHUB = "github.com"
TARGET = "agent-skills"
AGENT_SKILLS = Path(".agents/skills")
CLAUDE_SKILLS = Path(".claude/skills")


class Level(StrEnum):
    SHOWN = "shown"
    USER_ONLY = "user-only"
    OFF = "off"


@dataclass(frozen=True)
class GitSkill:
    """A skill on a non-GitHub host: the shorthand would send it to github.com."""

    git: str
    path: str
    ref: str


type Source = str | GitSkill


@dataclass(frozen=True)
class Skill:
    """One declared skill: a source with its pin (`owner/repo/path#<pin>` or `GitSkill.ref`) and a level."""

    source: Source
    level: Level

    def __post_init__(self) -> None:
        if isinstance(self.source, str):
            path, _, pin = self.source.partition("#")
            if not pin or len(PurePosixPath(path).parts) < 2:
                raise ValueError(
                    f"skill source {self.source!r} needs owner/repo[/path]#<pin>"
                )
        elif not self.source.ref:
            raise ValueError(f"skill source {self.source.git!r} needs a ref")

    @property
    def name(self) -> str:
        if isinstance(self.source, GitSkill):
            return PurePosixPath(self.source.path).name
        return PurePosixPath(self.source.partition("#")[0]).name

    def manifest_entry(self) -> str | dict[str, str]:
        return self.source if isinstance(self.source, str) else asdict(self.source)


def _sort_key(entry: str | dict[str, str]) -> str:
    return entry if isinstance(entry, str) else f"{entry['git']}/{entry['path']}"


def manifest(skills: set[Skill]) -> dict[str, Any]:
    """The installer's user manifest for these skills, deployed to the agent-skills target only."""
    return {
        "name": "global-skills",
        "version": "0.0.0",
        "targets": [TARGET],
        "dependencies": {
            "apm": sorted((s.manifest_entry() for s in skills), key=_sort_key)
        },
    }


def manifest_text(skills: set[Skill]) -> str:
    return yaml.safe_dump(manifest(skills), sort_keys=False)


def write_manifest(apm_home: Path, skills: set[Skill]) -> Path:
    apm_home.mkdir(parents=True, exist_ok=True)
    path = apm_home / MANIFEST_FILE
    path.write_text(manifest_text(skills))
    return path


type _Locked = tuple[str, str, str]


def _declared(entry: str | dict[str, str]) -> _Locked:
    if isinstance(entry, str):
        path, _, pin = entry.partition("#")
        return GITHUB, path, pin
    url = urlsplit(entry["git"])
    repo = url.path.strip("/").removesuffix(".git")
    return url.hostname or "", f"{repo}/{entry['path']}", entry["ref"]


def _locked(dep: dict[str, Any]) -> _Locked:
    path = "/".join(filter(None, (dep.get("repo_url"), dep.get("virtual_path"))))
    pin = dep.get("constraint") or dep.get("resolved_ref") or ""
    return dep.get("host") or GITHUB, path, pin


def lock_matches(manifest: dict[str, Any], lock: dict[str, Any]) -> bool:
    """True when the lock holds exactly the manifest's entries, each at its declared pin (offline)."""
    entries = (manifest.get("dependencies") or {}).get("apm") or []
    deps = lock.get("dependencies") or []
    return Counter(map(_declared, entries)) == Counter(map(_locked, deps))


def disposable_apm_home() -> Path:
    state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(state) / "dotfiles" / "apm"


def link_for_claude(home: Path, name: str) -> bool:
    """Links ~/.claude/skills/<name> into ~/.agents/skills/<name>; False when something else is there."""
    link = home / CLAUDE_SKILLS / name
    target = Path(os.path.relpath(home / AGENT_SKILLS / name, link.parent))
    if link.is_symlink() and link.readlink() == target:
        return True
    if link.is_symlink() or link.exists():
        return False
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target, target_is_directory=True)
    return True
