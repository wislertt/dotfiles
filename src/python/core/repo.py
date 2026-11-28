import re
from pathlib import Path

# The one place that counts folders up to the repo root
ROOT = Path(__file__).parents[3]

_PRIVATE_URL = re.compile(
    r'\[submodule "private"\][^\[]*?\burl\s*=\s*\S*github\.com[/:]([^/\s]+/[^/\s]+?)(?:\.git)?\s',
)


def private_companion() -> str | None:
    """The private companion's `owner/repo` on GitHub, from `.gitmodules`; None when it has no such entry."""
    gitmodules = ROOT / ".gitmodules"
    if not gitmodules.is_file():
        return None
    found = _PRIVATE_URL.search(gitmodules.read_text() + "\n")
    return found.group(1) if found else None
