from pathlib import Path


def scripts(root: Path) -> list[Path]:
    """The public then private settings scripts, one per area, each in name order."""
    return [
        script
        for folder in (root / "src/lib/macos", root / "private/src/lib/macos")
        if folder.is_dir()
        for script in sorted(folder.glob("*.sh"))
    ]
