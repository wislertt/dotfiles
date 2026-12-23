"""Library skills linked into listed repos' main checkouts, kept out of each repo's git."""

import json
import os
import re
import subprocess
from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from src.python.core import skills

type RepoLinks = Mapping[str, Collection[str]]  # `owner/name` to skill names
type Record = dict[
    str, dict[str, str]
]  # `owner/name` to each link's path in the repo and its target
type Say = Callable[[str], object]

# `.` and `..` are no owner or name
KEY = re.compile(r"(?!\.\.?/)[\w.-]+/(?!\.\.?$)[\w.-]+")
_BEGIN = "# dotfiles repo links: begin"
_END = "# dotfiles repo links: end"
# only path lines between the markers, so a lost end marker never swallows the owner's lines
_BLOCK = re.compile(rf"^{_BEGIN}\n(?:/[^\n]*\n)*{_END}(?:\n|\Z)", re.MULTILINE)


def checkout(home: Path, key: str) -> Path:
    """Where a listed repo's main checkout lives."""
    return home / "vault" / "repos" / key


def record_file() -> Path:
    return skills.deployed_record().with_name("repo-links.json")


class _UnusableRepo(Exception):
    """A listed repo Apply must not write to, with the reason."""


@dataclass(frozen=True)
class _Repo:
    root: Path
    tracked: frozenset[str]
    exclude: Path

    @classmethod
    def read(cls, path: Path) -> _Repo:
        root = path.resolve()
        try:
            top = Path(_git(root, "rev-parse", "--show-toplevel").rstrip("\n"))
            # git walks up from an empty `.git` folder to the repo around it
            if not top.samefile(root):
                raise _UnusableRepo(f"git reads it as part of {top}")
            common = root / _git(root, "rev-parse", "--git-common-dir").rstrip("\n")
            tracked = frozenset(filter(None, _git(root, "ls-files", "-z").split("\0")))
        except subprocess.CalledProcessError as error:
            raise _UnusableRepo(" ".join(error.stderr.split())) from error
        return cls(root, tracked, common / "info" / "exclude")

    def inside(self, path: Path) -> str | None:
        """Where a link at this path really lands, relative to the repo; None when its folder leads outside."""
        real = path.parent.resolve() / path.name
        if not real.is_relative_to(self.root):
            return None
        return real.relative_to(self.root).as_posix()

    def committed(self, rel: str) -> bool:
        return any(t == rel or t.startswith(f"{rel}/") for t in self.tracked)


@dataclass(frozen=True)
class _Place:
    """One link a listed skill wants, and why it cannot be made."""

    path: str
    link: Path
    target: str
    blocker: str | None

    @property
    def made(self) -> bool:
        return self.link.is_symlink() and str(self.link.readlink()) == self.target


def _git(root: Path, *args: str) -> str:
    # a caller's git hook would otherwise point git at its own repo
    ours = ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE")
    env = {k: v for k, v in os.environ.items() if k not in ours}
    return subprocess.run(
        ["git", "-C", str(root), *args],
        check=True,
        capture_output=True,
        text=True,
        errors="surrogateescape",
        env=env,
    ).stdout


def _cloned(home: Path, key: str) -> bool:
    return (checkout(home, key) / ".git").exists()


def _places(repo: _Repo, lib_home: Path, name: str) -> Iterator[_Place]:
    """The `.agents/skills` link into the library, then Claude's link to it unless both folders are one."""
    agent = repo.root / skills.AGENT_SKILLS / name
    claude = repo.root / skills.CLAUDE_SKILLS / name
    yield _place(repo, agent, str(lib_home / skills.AGENT_SKILLS / name))
    if claude.parent.resolve() != agent.parent.resolve():
        target = os.path.relpath(agent, claude.parent.resolve())
        yield _place(repo, claude, target)


def _place(repo: _Repo, wanted: Path, target: str) -> _Place:
    link = wanted.parent.resolve() / wanted.name
    rel = repo.inside(link)
    shown = rel or wanted.relative_to(repo.root).as_posix()
    return _Place(shown, link, target, _blocker(repo, link, rel, shown, target))


def _blocker(
    repo: _Repo, link: Path, rel: str | None, shown: str, target: str
) -> str | None:
    if rel is None:
        return f"{shown} leads outside the repo"
    if repo.committed(rel):
        return f"{rel} is committed"
    for folder in link.parents:
        if folder == repo.root:
            break
        # a link left after resolve() is a loop
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            return f"{folder.relative_to(repo.root)} is not a folder"
    if link.is_symlink():
        return None if str(link.readlink()) == target else f"{rel} links elsewhere"
    if link.exists():
        return f"{rel} is a real file or folder"
    return None


def apply(
    home: Path, lib_home: Path, wanted: RepoLinks, *, info: Say, warn: Say
) -> None:
    """Links each listed skill into its repo, removes the recorded links no list wants, and rewrites the exclude block."""
    record = _read_record()
    new: Record = {}
    for key in sorted({*wanted, *record}):
        names = sorted(wanted.get(key, ()))
        old = record.get(key, {})
        if not _cloned(home, key):
            if names:
                info(
                    f"Linking no skill into {key}: not cloned at {skills.shown(checkout(home, key), home)}"
                )
            if old:
                new[key] = old
            continue
        try:
            repo = _Repo.read(checkout(home, key))
        except _UnusableRepo as error:
            warn(f"Linking no skill into {key}: {error}")
            if old:
                new[key] = old
            continue
        library = lib_home / skills.AGENT_SKILLS
        excluded = _read_excluded(repo.exclude)
        kept = {}
        for name in names:
            kept |= _link(repo, lib_home, key, name, info=info, warn=warn)
        kept |= _remove(repo, library, key, old, kept, names, info=info, warn=warn)
        # a line stays while its link reaches the library, so a lost record exposes no path
        still = {rel for rel in excluded if _reaches_library(repo, rel, library)}
        _write_exclude(repo.exclude, sorted(still | kept.keys()))
        if kept:
            new[key] = kept
    if new != record:
        _write_record(new)


def _link(
    repo: _Repo,
    lib_home: Path,
    key: str,
    name: str,
    *,
    info: Say,
    warn: Say,
) -> dict[str, str]:
    """Makes or adopts one skill's links; returns them, none for a blocked name."""
    places = list(_places(repo, lib_home, name))
    blockers = [p.blocker for p in places if p.blocker]
    present = (lib_home / skills.AGENT_SKILLS / name).is_dir()
    if blockers:
        warn(f"Not linking skill {name} into {key}: {'; '.join(blockers)}")
    elif not present:
        warn(
            f"Not linking skill {name} into {key}: it is missing from the skill library"
        )
    # the repo's own skill wins: nothing under a blocked name is made or adopted
    if blockers:
        return {}
    ours = {}
    for place in places:
        if not place.made:
            if not present:
                continue
            place.link.parent.mkdir(parents=True, exist_ok=True)
            place.link.symlink_to(place.target, target_is_directory=True)
            info(f"Linked skill {name} into {key} at {place.path}")
        ours[place.path] = place.target
    return ours


def _reaches_library(repo: _Repo, rel: str, library: Path) -> bool:
    """Whether the repo's own link at `rel` points into the library, itself or through one more link."""
    link = repo.root / rel
    if repo.inside(link) != rel or repo.committed(rel):
        return False
    for _ in range(2):
        if not link.is_symlink():
            return False
        # one hop by its text, so a link to a missing library entry still counts
        link = Path(os.path.normpath(link.parent.resolve() / link.readlink()))
        if link.is_relative_to(os.path.normpath(library)):
            return True
    return False


def _remove(
    repo: _Repo,
    library: Path,
    key: str,
    old: Mapping[str, str],
    kept: Mapping[str, str],
    names: Collection[str],
    *,
    info: Say,
    warn: Say,
) -> dict[str, str]:
    """Removes the recorded links no list wants; returns the listed ones that still are Apply's."""
    still = {}
    # all judged before any goes: Claude's link reaches the library through the `.agents` one
    ours = {
        rel
        for rel, target in old.items()
        if _reaches_library(repo, rel, library)
        and str((repo.root / rel).readlink()) == target
    }
    for rel, target in old.items():
        if rel in kept:
            continue
        link = repo.root / rel
        name = link.name
        if name in names:
            if rel in ours:
                still[rel] = target
        elif rel in ours:
            link.unlink()
            info(f"Removed skill link {rel} from {key}: not listed for it")
        elif link.is_symlink() or link.exists():
            warn(f"Kept {rel} in {key}: skill {name}'s link there is no longer Apply's")
    return still


def failures(home: Path, lib_home: Path, wanted: RepoLinks) -> list[str]:
    """Each wanted link that is absent or blocked in a cloned repo; reads, never writes."""
    found = []
    for key in sorted(k for k in wanted if _cloned(home, k)):
        try:
            repo = _Repo.read(checkout(home, key))
        except _UnusableRepo as error:
            found.append(f"no skill is linked into {key}: {error}")
            continue
        for name in sorted(wanted[key]):
            places = list(_places(repo, lib_home, name))
            if blockers := [p.blocker for p in places if p.blocker]:
                found.append(
                    f"skill {name} is not linked into {key}: {'; '.join(blockers)}"
                )
            # a skill the library lacks is the Global skills Assert's to report
            elif (lib_home / skills.AGENT_SKILLS / name).is_dir() and (
                absent := [p.path for p in places if not p.made]
            ):
                found.append(
                    f"skill {name} is not linked into {key}: no link at {', '.join(absent)}"
                )
    return found


def _read_record() -> Record:
    # a lost or garbled record only means no link is removed: wanted links are adopted again
    try:
        record = json.loads(record_file().read_text())
    except OSError, ValueError:
        return {}
    return record if _is_record(record) else {}


def _is_record(value: object) -> bool:
    return isinstance(value, dict) and all(
        KEY.fullmatch(key)
        and isinstance(links, dict)
        and all(isinstance(target, str) for target in links.values())
        for key, links in value.items()
    )


def _write_record(record: Record) -> None:
    path = record_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(record, indent=2, sort_keys=True) + "\n")


def _read_text(path: Path) -> str:
    return path.read_bytes().decode(errors="surrogateescape") if path.is_file() else ""


def _read_excluded(path: Path) -> list[str]:
    """The links Apply's block lists now."""
    block = _BLOCK.search(_read_text(path))
    return (
        [line[1:] for line in block[0].splitlines() if line[:1] == "/"] if block else []
    )


def _write_exclude(path: Path, rels: list[str]) -> None:
    """Rewrites Apply's block, one line per link; every other byte stays."""
    text = _read_text(path)
    block = "".join(f"{line}\n" for line in (_BEGIN, *(f"/{r}" for r in rels), _END))
    block = block if rels else ""
    if _BLOCK.search(text):
        new = _BLOCK.sub(lambda _: block, text, count=1)
    else:
        gap = "\n" if block and text and not text.endswith("\n") else ""
        new = text + gap + block
    if new != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(new.encode(errors="surrogateescape"))
