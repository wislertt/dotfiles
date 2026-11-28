"""Skill declarations, shared by Global skills and Repo skills; names no bakelib and no installer CLI."""

import json
import os
import re
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any

import yaml

MANIFEST_FILE = "apm.yml"
LOCK_FILE = "apm.lock.yaml"
TARGET = "agent-skills"
AGENT_SKILLS = Path(".agents/skills")
CLAUDE_SKILLS = Path(".claude/skills")
_AUDITED_SKILL = re.compile(rf"{re.escape(str(AGENT_SKILLS))}/([^/\s]+)")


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
    # skills this package brings that can't be left out of it; the only place Off belongs
    off_inside: tuple[str, ...] = ()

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


def write_manifest(apm_home: Path, skills: set[Skill]) -> Path:
    apm_home.mkdir(parents=True, exist_ok=True)
    path = apm_home / MANIFEST_FILE
    path.write_text(yaml.safe_dump(manifest(skills), sort_keys=False))
    return path


def deployed_skills(lock: Path) -> set[str]:
    """Names of the skill folders the lock deploys to ~/.agents/skills; none without a lock."""
    if not lock.is_file():
        return set()
    deps = (yaml.safe_load(lock.read_text()) or {}).get("dependencies") or []
    return {
        parts[len(AGENT_SKILLS.parts)]
        for dep in deps
        for f in dep.get("deployed_files") or []
        if (parts := PurePosixPath(f).parts)[: len(AGENT_SKILLS.parts)]
        == AGENT_SKILLS.parts
        and len(parts) > len(AGENT_SKILLS.parts)
    }


def _state_dir() -> Path:
    state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(state) / "dotfiles"


def disposable_apm_home() -> Path:
    return _state_dir() / "apm"


def claude_levels() -> Path:
    """The rendered levels; src/merge/.claude/settings.skills.json.tera reads them from here."""
    return _state_dir() / "claude" / "settings.json"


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


def skills_in_audit(output: str) -> list[str]:
    """The skill folders an installer audit report names, sorted, each once."""
    return sorted(set(_AUDITED_SKILL.findall(output)))


@dataclass(frozen=True)
class Harness:
    """An agent harness, with the value of its own setting for each level it can express from outside a skill."""

    name: str
    values: Mapping[Level, str]


CLAUDE = Harness(
    "Claude Code",
    {Level.SHOWN: "on", Level.USER_ONLY: "user-invocable-only", Level.OFF: "off"},
)


@dataclass(frozen=True)
class Rendering:
    values: dict[str, str]
    downgraded: list[str]


def render_levels(harness: Harness, skills: Iterable[Skill]) -> Rendering:
    """Each skill's level as the harness's value; a level it can't express falls back to Shown and is reported."""
    levels = {
        name: level
        for skill in skills
        for name, level in [
            (skill.name, skill.level),
            *((inner, Level.OFF) for inner in skill.off_inside),
        ]
    }
    values: dict[str, str] = {}
    downgraded: list[str] = []
    for name, level in sorted(levels.items()):
        if level not in harness.values:
            downgraded.append(name)
        values[name] = harness.values.get(level, harness.values[Level.SHOWN])
    return Rendering(values, downgraded)


def off_on_their_own(skills: Iterable[Skill]) -> list[str]:
    """Skills declared Off outside a package: a skill unwanted everywhere is simply not declared."""
    return sorted(s.name for s in skills if s.level is Level.OFF)


def write_claude_levels(skills: Iterable[Skill]) -> Rendering:
    """Writes the merge source that sets Claude Code's `skillOverrides` from the declared levels."""
    rendering = render_levels(CLAUDE, skills)
    path = claude_levels()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"skillOverrides": rendering.values}, indent=4) + "\n")
    return rendering
