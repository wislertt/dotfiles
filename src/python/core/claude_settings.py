"""Claude Code settings we own by key (permissions, hooks): ours combined with what Claude Code or another tool added."""

import json
import os
from pathlib import Path
from typing import Any

# Each key has a source private/src/merge/.claude/settings.<key>.json and a Tera merge source src/merge/.claude/settings.<key>.json.tera
KEYS = ("permissions", "hooks")


def rendered(key: str) -> Path:
    """The combined settings for `key`; its Tera merge source reads them from here."""
    state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(state) / "dotfiles" / "claude" / f"{key}.json"


def combine(
    ours: dict[str, Any], live: dict[str, Any], *, force: bool
) -> dict[str, Any]:
    """Each list we own keeps live's extra entries after ours, unless forced; anything else is ours."""
    combined: dict[str, Any] = {}
    for key, value in ours.items():
        theirs = live.get(key)
        if force or not isinstance(value, list) or not isinstance(theirs, list):
            combined[key] = value
        else:
            combined[key] = [*value, *(entry for entry in theirs if entry not in value)]
    return combined


def render(key: str, source: Path, live: Path, out: Path, *, force: bool) -> None:
    """Writes the merge source for `key`, or removes it when there is no source."""
    if not source.is_file():
        out.unlink(missing_ok=True)
        return
    try:
        current = json.loads(live.read_text()) if live.is_file() else {}
    except json.JSONDecodeError as e:
        raise ValueError(f"{live} is not valid JSON: {e}") from e
    ours = json.loads(source.read_text()).get(key, {})
    combined = combine(ours, current.get(key) or {}, force=force)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({key: combined}, indent=4) + "\n")
