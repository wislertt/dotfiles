"""Repo skills: a repo's own manifest, its committed skill folders and settings; names no bakelib."""

import hashlib
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import yaml

from src.python.core import skills


def repo_manifest(
    existing: dict[str, Any], declared: Iterable[skills.Skill], name: str
) -> dict[str, Any]:
    """The repo's manifest for these skills, keeping its own name, version and other fields."""
    generated = skills.manifest(set(declared))
    return {
        "name": name,
        "version": generated["version"],
        **existing,
        "targets": generated["targets"],
        "dependencies": {
            **(existing.get("dependencies") or {}),
            "apm": generated["dependencies"]["apm"],
        },
    }


def refusals(
    declared: Iterable[skills.Skill],
    *,
    private_repo: bool,
    private_sources: set[str],
) -> list[str]:
    """Why these declarations can't be Repo skills; empty when they can."""
    declared = list(declared)
    found: list[str] = []
    # committing a copy into a public repo would publish it
    if not private_repo and (
        private := sorted(
            s.name for s in declared if skills.source_repo(s) in private_sources
        )
    ):
        found.append(
            f"a skill from a private source is a Repo skill only in a private repo: {', '.join(private)}"
        )
    # a trial skill is a Global skill used from a checkout; a repo commits its copy
    if trial := sorted(s.name for s in declared if s.trial):
        found.append(f"trial is only for Global skills: {', '.join(trial)}")
    return found


def global_copies(home: Path, names: Iterable[str]) -> list[str]:
    """Each user-level skill entry, as `~/...`, that agents would read beside the repo's copy."""
    return [
        f"~/{where / name}"
        for name in sorted(names)
        for where in (skills.AGENT_SKILLS, skills.CLAUDE_SKILLS)
        if (home / where / name).exists() or (home / where / name).is_symlink()
    ]


POLICY_FILE = "apm-policy.yml"
# Strays: any folder in .agents/skills the lock does not list fails the audit
POLICY: dict[str, Any] = {
    "name": "repo-skills",
    "enforcement": "block",
    "unmanaged_files": {"action": "deny", "directories": [str(skills.AGENT_SKILLS)]},
}
CLAUDE_LINK = Path("..") / skills.AGENT_SKILLS


def link_claude_skills(root: Path) -> bool:
    """Links the repo's .claude/skills to its .agents/skills; False when something else is there."""
    link = root / skills.CLAUDE_SKILLS
    if link.is_symlink() and link.readlink() == CLAUDE_LINK:
        return True
    if link.is_symlink() or link.exists():
        return False
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(CLAUDE_LINK, target_is_directory=True)
    return True


CLAUDE_SETTINGS = Path(".claude/settings.json")


def claude_settings(
    existing: dict[str, Any], declared: Iterable[skills.Skill]
) -> tuple[dict[str, Any], list[str]]:
    """The repo's Claude Code settings with `skillOverrides` set from the levels, and the downgraded skills."""
    rendering = skills.render_levels(skills.CLAUDE, declared)
    settings = {k: v for k, v in existing.items() if k != "skillOverrides"}
    if rendering.values:
        settings["skillOverrides"] = rendering.values
    return settings, rendering.downgraded


def _sha256(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()


def drifted_skill_dirs(root: Path) -> set[Path]:
    """The lock's skill folders whose files differ from it (edited or extra), relative to the repo root."""
    lock = root / skills.LOCK_FILE
    if not lock.is_file():
        return set()
    depth = len(skills.AGENT_SKILLS.parts) + 1
    locked: dict[Path, dict[Path, str]] = {}
    for dep in (yaml.safe_load(lock.read_text()) or {}).get("dependencies") or []:
        for name, digest in (dep.get("deployed_file_hashes") or {}).items():
            path = Path(name)
            if path.parts[: depth - 1] == skills.AGENT_SKILLS.parts:
                locked.setdefault(Path(*path.parts[:depth]), {})[path] = digest
    drifted: set[Path] = set()
    for skill_dir, hashes in locked.items():
        on_disk = {
            p.relative_to(root) for p in (root / skill_dir).rglob("*") if p.is_file()
        }
        edited = any(_sha256(root / f) != hashes[f] for f in on_disk & hashes.keys())
        if edited or on_disk - hashes.keys():
            drifted.add(skill_dir)
    return drifted
