"""What the Tidy step `by-hand` counts: things only the owner can judge, so bake removes none of them."""

import json
from collections.abc import Iterable, Sequence
from pathlib import Path

BRANCH_FORMAT = "%(committerdate:unix)%09%(refname:short)"

DAY = 24 * 60 * 60


def git_repos(roots: Iterable[Path]) -> list[Path]:
    """Repos one or two folders below each root, each with the submodules at its top level. A linked worktree has a `.git` file, so it is not a repo of its own."""
    repos = sorted(
        git.parent
        for root in roots
        for pattern in ("*/.git", "*/*/.git")
        for git in root.glob(pattern)
        if git.is_dir()
    )
    return [folder for repo in repos for folder in (repo, *_submodules(repo))]


def _submodules(repo: Path) -> list[Path]:
    if not (repo / ".gitmodules").is_file():
        return []
    return sorted(git.parent for git in repo.glob("*/.git") if git.is_file())


def linked_worktrees(listing: str) -> list[Path]:
    """Folders from `git worktree list --porcelain`, without the main worktree, which git lists first."""
    return [
        Path(line.removeprefix("worktree "))
        for line in listing.splitlines()
        if line.startswith("worktree ")
    ][1:]


def branches(listing: str) -> list[tuple[float, str]]:
    """Last commit time and name of each branch in a `BRANCH_FORMAT` listing."""
    rows = [line.split("\t") for line in listing.splitlines()]
    return [(float(time), name) for time, name in rows]


def modified(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def age(then: float, now: float) -> str:
    days = max(0, int((now - then) // DAY))
    return "1 day" if days == 1 else f"{days} days"


def count_and_oldest(
    label: str, found: Sequence[tuple[float | None, str]], now: float
) -> str:
    line = f"{label}: {len(found)}"
    dated = [(time, name) for time, name in found if time is not None]
    if not dated:
        return line
    time, name = min(dated)
    return f"{line}, oldest {name} ({age(time, now)})"


def scratch_folders(scratch: str, now: float) -> list[str]:
    """How many folders the scratch folder holds, then each with the days since it last changed."""
    folders = sorted(f for f in Path(scratch).expanduser().iterdir() if f.is_dir())
    return [
        f"Folders in {scratch}: {len(folders)}",
        *(f"  {f.name} ({age(f.stat().st_mtime, now)})" for f in folders),
    ]


def unused_in_docker(listing: str) -> list[str]:
    """How many images and volumes no container uses, from `docker system df` as one JSON object a line."""
    rows = {row["Type"]: row for row in map(json.loads, listing.splitlines())}
    return [
        f"Docker {label} no container uses: {int(row['TotalCount']) - int(row['Active'])}"
        f" ({row['Reclaimable']} reclaimable)"
        for label, kind in (("images", "Images"), ("volumes", "Local Volumes"))
        if (row := rows.get(kind))
    ]


def rust_targets(folders: Iterable[Path]) -> list[Path]:
    return [
        folder / "target"
        for folder in folders
        if (folder / "Cargo.toml").is_file() and (folder / "target").is_dir()
    ]
