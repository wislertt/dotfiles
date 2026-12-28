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


def merge_source(key: str, source: Path, live: Path, *, force: bool) -> str | None:
    """The text of the merge source for `key`, or None when there is no source; writes nothing."""
    if not source.is_file():
        return None
    try:
        current = json.loads(live.read_text()) if live.is_file() else {}
    except json.JSONDecodeError as e:
        raise ValueError(f"{live} is not valid JSON: {e}") from e
    ours = json.loads(source.read_text()).get(key, {})
    combined = combine(ours, current.get(key) or {}, force=force)
    return json.dumps({key: combined}, indent=4) + "\n"


def render(key: str, source: Path, live: Path, out: Path, *, force: bool) -> None:
    """Writes the merge source for `key`, or removes it when there is no source."""
    text = merge_source(key, source, live, force=force)
    if text is None:
        out.unlink(missing_ok=True)
        return
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)


def preview(key: str, source: Path, live: Path, out: Path, *, force: bool) -> str:
    """What `render` would do, without doing it."""
    text = merge_source(key, source, live, force=force)
    if text == (out.read_text() if out.is_file() else None):
        return f"Claude Code {key}: rendered file is up to date; mise may still change settings.json"
    if text is None:
        return f"Would remove the rendered Claude Code {key}"
    return f"Would render Claude Code {key}, which mise merges into the settings"
