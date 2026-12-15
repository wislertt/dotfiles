from pathlib import Path

# The one place that counts folders up to the repo root
ROOT = Path(__file__).parents[3]


def private_checkout() -> Path | None:
    """The private companion's checkout, when the submodule is checked out."""
    path = ROOT / "private"
    return path if (path / ".git").exists() else None
