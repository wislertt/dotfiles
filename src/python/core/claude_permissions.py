"""Claude Code's permissions: ours combined with the rules Claude Code added, for the settings merge."""

import json
import os
from pathlib import Path
from typing import Any


def rendered() -> Path:
    """The combined permissions; src/merge/.claude/settings.permissions.json.tera reads them from here."""
    state = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local/state")
    return Path(state) / "dotfiles" / "claude" / "permissions.json"


def combine(
    ours: dict[str, Any], live: dict[str, Any], *, force: bool
) -> dict[str, Any]:
    """Each list we own keeps live's extra rules after ours, unless forced; anything else is ours."""
    combined: dict[str, Any] = {}
    for key, value in ours.items():
        theirs = live.get(key)
        if force or not isinstance(value, list) or not isinstance(theirs, list):
            combined[key] = value
        else:
            combined[key] = [*value, *(rule for rule in theirs if rule not in value)]
    return combined


def render(source: Path, live: Path, out: Path, *, force: bool) -> None:
    """Writes the merge source for `permissions`, or removes it when there is no source."""
    if not source.is_file():
        out.unlink(missing_ok=True)
        return
    try:
        current = json.loads(live.read_text()) if live.is_file() else {}
    except json.JSONDecodeError as e:
        raise ValueError(f"{live} is not valid JSON: {e}") from e
    ours = json.loads(source.read_text()).get("permissions", {})
    permissions = combine(ours, current.get("permissions") or {}, force=force)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"permissions": permissions}, indent=4) + "\n")
