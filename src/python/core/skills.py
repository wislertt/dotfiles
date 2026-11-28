"""Skill declarations, shared by Global skills and Repo skills; names no bakelib and no installer CLI."""

import difflib
import hashlib
import json
import os
import re
import shutil
from collections import Counter
from collections.abc import Iterable, Mapping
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
OWN_SKILLS = PurePosixPath("src/skills")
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
    # an Own skill used straight from the private checkout, never installed
    trial: bool = False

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


@dataclass(frozen=True)
class ToolSkill:
    """A skill another tool installs and updates (Orca's): declared by name and owner, only its level is ours."""

    name: str
    owner: str
    level: Level
    off_inside: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if not self.name or not self.owner:
            raise ValueError(f"tool skill {self.name!r} needs a name and an owner")


type Declared = Skill | ToolSkill


def _sort_key(entry: str | dict[str, str]) -> str:
    return entry if isinstance(entry, str) else f"{entry['git']}/{entry['path']}"


def manifest(skills: set[Skill]) -> dict[str, Any]:
    """The installer's user manifest for these skills, deployed to the agent-skills target only."""
    return {
        "name": "global-skills",
        "version": "0.0.0",
        "targets": [TARGET],
        "dependencies": {
            "apm": sorted(
                (s.manifest_entry() for s in skills if not s.trial), key=_sort_key
            )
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


def source_repo(skill: Skill) -> str:
    """The repo a skill comes from: `owner/repo` on GitHub, else `host/path/of/repo`."""
    if isinstance(skill.source, GitSkill):
        url = urlsplit(skill.source.git)
        return f"{url.hostname}/{url.path.strip('/').removesuffix('.git')}"
    return "/".join(PurePosixPath(skill.source.partition("#")[0]).parts[:2])


def lock_matches(manifest: dict[str, Any], lock: dict[str, Any]) -> bool:
    """True when the lock holds exactly the manifest's entries, each at its declared pin (offline)."""
    entries = (manifest.get("dependencies") or {}).get("apm") or []
    deps = lock.get("dependencies") or []
    return Counter(map(_declared, entries)) == Counter(map(_locked, deps))


def drift(apm_home: Path, declared: set[Skill]) -> str | None:
    """Why the committed manifest or lock in apm_home is not what these declarations generate, if it is not."""
    manifest_path = apm_home / MANIFEST_FILE
    lock = apm_home / LOCK_FILE
    generated = manifest_text(declared)
    if not manifest_path.is_file() or manifest_path.read_text() != generated:
        return f"{manifest_path} differs from the declared Global skills"
    if not lock.is_file() or not lock_matches(
        yaml.safe_load(generated), yaml.safe_load(lock.read_text()) or {}
    ):
        return f"{lock} does not match {manifest_path.name}"
    return None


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


def deployed_record() -> Path:
    """Where Setup records the skill folders its last install deployed, private companion or not."""
    return _state_dir() / "skills" / "deployed.txt"


def read_deployed(record: Path) -> set[str]:
    return set(record.read_text().split()) if record.is_file() else set()


def write_deployed(record: Path, names: set[str]) -> None:
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("".join(f"{name}\n" for name in sorted(names)))


def remove_dropped(home: Path, previous: set[str], current: set[str]) -> list[str]:
    """Deletes each skill folder the previous install deployed and the current one doesn't, with its Claude link."""
    dropped = sorted(previous - current)
    for name in dropped:
        folder = home / AGENT_SKILLS / name
        if folder.is_symlink() or folder.is_file():
            folder.unlink()
        elif folder.is_dir():
            shutil.rmtree(folder)
        link = home / CLAUDE_SKILLS / name
        # only the link Apply made; anything else there is not ours
        if link.is_symlink() and link.readlink() == Path(
            os.path.relpath(folder, link.parent)
        ):
            link.unlink()
    return dropped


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


def claude_link_failure(home: Path, name: str) -> str | None:
    """Why ~/.claude/skills/<name> is not a link that resolves to the installed skill, if it is not."""
    link = home / CLAUDE_SKILLS / name
    if not link.exists():
        return f"~/{CLAUDE_SKILLS / name} does not resolve"
    # a real folder there is a second copy agents read instead of the installed one
    if (
        not link.is_symlink()
        or link.resolve() != (home / AGENT_SKILLS / name).resolve()
    ):
        return f"~/{CLAUDE_SKILLS / name} is not a link to ~/{AGENT_SKILLS / name}"
    return None


def own_folder(skill: Skill, companion: str) -> PurePosixPath | None:
    """An Own skill's folder within the private companion (`src/skills/<name>`); None for any other skill."""
    if not isinstance(skill.source, str):
        return None
    parts = PurePosixPath(skill.source.partition("#")[0]).parts
    if "/".join(parts[:2]) != companion or parts[2:-1] != OWN_SKILLS.parts:
        return None
    return PurePosixPath(*parts[2:])


def link_trial(home: Path, name: str, folder: Path) -> bool:
    """Links ~/.agents/skills/<name> to the checkout's folder; False when something else is there."""
    link = home / AGENT_SKILLS / name
    if link.is_symlink() and link.readlink() == folder:
        return True
    if link.is_symlink() or link.exists():
        return False
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(folder, target_is_directory=True)
    return True


def is_trial_link(home: Path, name: str, checkout: Path) -> bool:
    """Whether ~/.agents/skills/<name> is a trial link into the checkout."""
    link = home / AGENT_SKILLS / name
    return link.is_symlink() and link.readlink().parent == checkout / OWN_SKILLS


def unlink_trial(home: Path, name: str, checkout: Path) -> bool:
    """Removes ~/.agents/skills/<name> when it is a trial link into the checkout, so the installer can deploy there."""
    if not is_trial_link(home, name, checkout):
        return False
    (home / AGENT_SKILLS / name).unlink()
    return True


def shown(path: Path, home: Path) -> str:
    """A path as the owner reads it: `~/...` under home."""
    return f"~/{path.relative_to(home)}" if path.is_relative_to(home) else str(path)


def _text(path: Path) -> str:
    data = path.read_bytes()
    try:
        return data.decode()
    except UnicodeDecodeError:
        return f"binary file sha256:{hashlib.sha256(data).hexdigest()}\n"


def snapshot(home: Path, apm_home: Path, names: Iterable[str]) -> dict[str, str]:
    """The lock and every file of these skills in ~/.agents/skills, by displayed path, to diff across an update."""
    files = [apm_home / LOCK_FILE] + [
        f
        for name in names
        if (folder := home / AGENT_SKILLS / name).is_dir()
        for f in folder.rglob("*")
        if f.is_file()
    ]
    return {shown(f, home): _text(f) for f in files if f.is_file()}


def diff(before: Mapping[str, str], after: Mapping[str, str]) -> str:
    """A unified diff per changed file; a file that appears or goes diffs against nothing."""
    return "".join(
        "".join(
            difflib.unified_diff(
                before.get(path, "").splitlines(keepends=True),
                after.get(path, "").splitlines(keepends=True),
                path if path in before else "/dev/null",
                path if path in after else "/dev/null",
            )
        )
        for path in sorted(before.keys() | after.keys())
        if before.get(path) != after.get(path)
    )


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


def render_levels(harness: Harness, skills: Iterable[Declared]) -> Rendering:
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


def downgraded_warning(harness: Harness, name: str) -> str:
    return f"Skill {name} is Shown in {harness.name}: it can't express its level"


def off_on_their_own(skills: Iterable[Skill]) -> list[str]:
    """Skills declared Off outside a package: a skill unwanted everywhere is simply not declared."""
    return sorted(s.name for s in skills if s.level is Level.OFF)


def write_claude_levels(skills: Iterable[Declared]) -> Rendering:
    """Writes the merge source that sets Claude Code's `skillOverrides` from the declared levels."""
    rendering = render_levels(CLAUDE, skills)
    path = claude_levels()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"skillOverrides": rendering.values}, indent=4) + "\n")
    return rendering
