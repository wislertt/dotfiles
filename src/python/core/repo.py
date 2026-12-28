import re
from pathlib import Path

# The one place that counts folders up to the repo root
ROOT = Path(__file__).parents[3]


def private_checkout() -> Path | None:
    """The private companion's checkout, when the submodule is checked out."""
    path = ROOT / "private"
    return path if (path / ".git").exists() else None


def private_is_missing() -> bool:
    """Whether this repo declares the private submodule and it is not checked out."""
    modules = ROOT / ".gitmodules"
    if not modules.is_file() or private_checkout():
        return False
    return bool(
        re.search(r"^\s*path\s*=\s*private\s*$", modules.read_text(), re.MULTILINE)
    )
