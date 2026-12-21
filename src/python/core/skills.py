"""Skill declarations, shared by Global skills and Repo skills; names no bakelib and no installer CLI."""

import difflib
import hashlib
import os
import re
import shutil
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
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


@dataclass(frozen=True)
class GitSkill:
    """A skill on a non-GitHub host: the shorthand would send it to github.com."""

    git: str
    path: str
    ref: str


type Source = str | GitSkill


@dataclass(frozen=True)
class Skill:
    """One declared skill or package: a source with its pin (`owner/repo[/path]#<pin>` or `GitSkill.ref`)."""

    source: Source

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
    def is_package(self) -> bool:
        """A whole repo (`owner/repo#<pin>`): it deploys each skill its package lists, named only in the lock."""
        return (
            isinstance(self.source, str)
            and len(PurePosixPath(self.source.partition("#")[0]).parts) == 2
        )

    @property
    def name(self) -> str:
        if isinstance(self.source, GitSkill):
            return PurePosixPath(self.source.path).name
        return PurePosixPath(self.source.partition("#")[0]).name

    def manifest_entry(self) -> str | dict[str, str]:
        return self.source if isinstance(self.source, str) else asdict(self.source)


@dataclass(frozen=True)
class ToolSkill:
    """A skill another tool installs and updates (Orca's): declared by name and owner so Setup and Tidy leave it to the tool."""

    name: str
    owner: str

    def __post_init__(self) -> None:
        if not self.name or not self.owner:
            raise ValueError(f"tool skill {self.name!r} needs a name and an owner")


@dataclass(frozen=True)
class OwnSkill:
    """An Own skill used as a Global skill: Apply links it from the private checkout's `src/skills/<name>`, never installed."""

    name: str

    def __post_init__(self) -> None:
        if not self.name or "/" in self.name:
            raise ValueError(f"own skill {self.name!r} needs a folder name")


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
    # parsed compare: oxfmt formats the committed files, so text equality would always drift
    manifest_path = apm_home / MANIFEST_FILE
    lock = apm_home / LOCK_FILE
    generated = manifest(declared)
    if (
        not manifest_path.is_file()
        or (yaml.safe_load(manifest_path.read_text()) or {}) != generated
    ):
        return f"{manifest_path} differs from the declared Global skills"
    if not lock.is_file() or not lock_matches(
        generated, yaml.safe_load(lock.read_text()) or {}
    ):
        return f"{lock} does not match {manifest_path.name}"
    return None


def deployed_skills(lock: Path) -> set[str]:
    """Names of the skill folders the lock deploys to the skill library; none without a lock."""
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


def library_home() -> Path:
    """The HOME apm installs under, so its `.agents/skills` is the skill library, a folder no agent host scans."""
    data = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share")
    return Path(data) / "dotfiles" / "skill-library"


def apm_command(lib_home: Path, *args: str) -> list[str]:
    """Runs apm with HOME at the library home: apm deploys only to `$HOME/<target>`."""
    config = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    # naming apm on exec resolves it under the real HOME: the switched HOME leaves the child only a shim pointing at nothing
    return [
        "mise",
        "exec",
        "apm",
        "--",
        "env",
        f"HOME={lib_home}",
        f"XDG_CONFIG_HOME={config}",
        "apm",
        *args,
    ]


def disposable_apm_home() -> Path:
    return _state_dir() / "apm"


def deployed_record() -> Path:
    """Where Setup records the skill folders its last install deployed, private companion or not."""
    return _state_dir() / "skills" / "deployed.txt"


def read_deployed(record: Path) -> set[str]:
    return set(record.read_text().split()) if record.is_file() else set()


def write_deployed(record: Path, names: set[str]) -> None:
    record.parent.mkdir(parents=True, exist_ok=True)
    record.write_text("".join(f"{name}\n" for name in sorted(names)))


def _remove(entry: Path) -> None:
    if entry.is_symlink() or entry.is_file():
        entry.unlink()
    elif entry.is_dir():
        shutil.rmtree(entry)


def _links_to(link: Path, target: Path) -> bool:
    return link.is_symlink() and link.readlink() == Path(
        os.path.relpath(target, link.parent)
    )


def remove_dropped(
    home: Path,
    lib_home: Path,
    previous: set[str],
    current: set[str],
    own: Iterable[str] = (),
) -> list[str]:
    """Deletes each skill the current install dropped: its library folder and the links to it."""
    dropped = sorted(previous - current)
    keep_real = set(own)
    for name in dropped:
        _remove(lib_home / AGENT_SKILLS / name)
        agent = home / AGENT_SKILLS / name
        # a real folder there is an install's copy from before the library, but under an Own name maybe the only copy
        if _links_to(agent, lib_home / AGENT_SKILLS / name) or (
            name not in keep_real and agent.is_dir() and not agent.is_symlink()
        ):
            _remove(agent)
        # only the link Apply made; anything else there is not ours
        if _links_to(home / CLAUDE_SKILLS / name, agent):
            (home / CLAUDE_SKILLS / name).unlink()
    return dropped


def move_into_library(home: Path, lib_home: Path, names: Iterable[str]) -> list[str]:
    """Deletes the copy an install made straight into ~/.agents/skills once the library holds the skill, so Apply can link it."""
    moved = []
    for name in sorted(names):
        old = home / AGENT_SKILLS / name
        if (
            old.is_dir()
            and not old.is_symlink()
            and (lib_home / AGENT_SKILLS / name).is_dir()
        ):
            shutil.rmtree(old)
            moved.append(name)
    return moved


def user_group(manifest: Path) -> set[str] | None:
    """The skills agent-home's placement manifest puts in the `user` group; None when the file is missing, unreadable or has no `[skills]` section."""
    try:
        text = manifest.read_text()
    except OSError, UnicodeDecodeError:
        return None
    section, names, has_skills = None, set(), False
    for line in text.splitlines():
        words = line.partition("#")[0].split()
        if len(words) == 1 and words[0].startswith("["):
            section = words[0]
            has_skills = has_skills or section == "[skills]"
        elif section == "[skills]" and "user" in words[1:]:
            names.add(words[0])
    return names if has_skills else None


def unplaced_links(
    home: Path, lib_home: Path, names: Iterable[str], own: Mapping[str, Path]
) -> list[Path]:
    """The user-level links Apply made for these library skills (or, for an Own skill, the link to its checkout from before the library), in ~/.agents/skills and ~/.claude/skills."""
    found = []
    for name in sorted(names):
        agent = home / AGENT_SKILLS / name
        if _links_to(agent, lib_home / AGENT_SKILLS / name) or (
            name in own and agent.is_symlink() and agent.readlink() == own[name]
        ):
            found.append(agent)
        if _links_to(home / CLAUDE_SKILLS / name, agent):
            found.append(home / CLAUDE_SKILLS / name)
    return found


def link_from_library(home: Path, lib_home: Path, name: str) -> bool:
    """Links ~/.agents/skills/<name> into the library; False when something else is there."""
    link = home / AGENT_SKILLS / name
    entry = lib_home / AGENT_SKILLS / name
    target = Path(os.path.relpath(entry, link.parent))
    if link.is_symlink() and link.readlink() == target:
        return True
    # an Own skill's link straight to its checkout, from before the library
    if link.is_symlink() and link.exists() and link.resolve() == entry.resolve():
        link.unlink()
    if link.is_symlink() or link.exists():
        return False
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target, target_is_directory=True)
    return True


def link_tool_into_library(home: Path, lib_home: Path, name: str) -> None:
    """Links the library's <name> to its tool's folder in ~/.agents/skills while that folder exists."""
    folder = home / AGENT_SKILLS / name
    link = lib_home / AGENT_SKILLS / name
    target = Path(os.path.relpath(folder, link.parent))
    if not folder.is_dir() or folder.is_symlink():
        if link.is_symlink() and link.readlink() == target:
            link.unlink()
        return
    if link.is_symlink() or link.exists():
        return
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target, target_is_directory=True)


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


def own_link_failure(home: Path, lib_home: Path, name: str, folder: Path) -> str | None:
    """Why the library's <name> is not a link to the Own skill's checkout folder, if it is not."""
    link = lib_home / AGENT_SKILLS / name
    if link.is_symlink() and link.resolve() == folder.resolve():
        return None
    # the assert's is_dir guard reaches here only for a real folder or a symlink elsewhere
    what = f"a link to {link.resolve()}" if link.is_symlink() else "a real folder"
    return (
        f"{shown(link, home)} is {what}, not a link to the Own skill's checkout "
        f"folder {folder}; move or delete it, then rerun `bake apply`"
    )


def agent_link_failure(home: Path, lib_home: Path, name: str) -> str | None:
    """Why ~/.agents/skills/<name> is not a link into the skill library, if it is not."""
    link = home / AGENT_SKILLS / name
    entry = lib_home / AGENT_SKILLS / name
    # a real folder there is a second copy agents read instead of the library's
    if not link.is_symlink() or link.resolve() != entry.resolve():
        return f"~/{AGENT_SKILLS / name} is not a link to {shown(entry, home)}"
    return None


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


def outside_user_group_failure(home: Path, name: str) -> str | None:
    """Why the skill, placed outside the user group, still shows at user level, if it does."""
    for folder in (AGENT_SKILLS, CLAUDE_SKILLS):
        if (home / folder / name).is_symlink() or (home / folder / name).exists():
            return f"~/{folder / name} is at user level, outside the user group"
    return None


def orphan_links(
    home: Path, lib_home: Path, known: set[str], tool_owned: Iterable[str] = ()
) -> list[Path]:
    """Skill links that are broken in any skills folder, or in ~/.claude/skills or the library name an undeclared skill; never a tool's."""
    owned = set(tool_owned)
    return [
        entry
        for folder, strict in (
            (home / AGENT_SKILLS, False),
            (home / CLAUDE_SKILLS, True),
            (lib_home / AGENT_SKILLS, True),
        )
        if folder.is_dir()
        for entry in sorted(folder.iterdir())
        if entry.name not in owned
        and entry.is_symlink()
        and (not entry.exists() or (strict and entry.name not in known))
    ]


def link_own(lib_home: Path, name: str, folder: Path) -> bool:
    """Links the library's <name> to the Own skill's folder in the checkout; False when something else is there."""
    link = lib_home / AGENT_SKILLS / name
    if link.is_symlink() and link.readlink() == folder:
        return True
    if link.is_symlink() or link.exists():
        return False
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(folder, target_is_directory=True)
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


def snapshot(
    home: Path, lib_home: Path, apm_home: Path, names: Iterable[str]
) -> dict[str, str]:
    """The lock and every file of these skills in the library, by displayed path, to diff across an update."""
    files = [apm_home / LOCK_FILE] + [
        f
        for name in names
        if (folder := lib_home / AGENT_SKILLS / name).is_dir()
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
