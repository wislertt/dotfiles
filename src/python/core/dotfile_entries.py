import tomllib
from pathlib import Path

CONFIGS = ("mise.toml", "mise.private.toml")


def secret_writers(root: Path) -> list[str]:
    """Each `[dotfiles]` entry that would write a secret into a file, as `config: target`."""
    found: list[str] = []
    for name in CONFIGS:
        path = root / name
        if not path.is_file():
            continue
        entries = tomllib.loads(path.read_text()).get("dotfiles", {})
        for target, entry in entries.items():
            if isinstance(entry, dict) and _writes_secret(root, entry):
                found.append(f"{name}: {target}")
    return found


def hand_written_skill_overrides(root: Path) -> list[str]:
    """Each merge source in the repo that sets `skillOverrides`, which only the rendered levels may set."""
    found: list[str] = []
    for name in CONFIGS:
        path = root / name
        if not path.is_file():
            continue
        entries = tomllib.loads(path.read_text()).get("dotfiles", {})
        for entry in entries.values():
            if not isinstance(entry, dict) or not entry.get("merge"):
                continue
            source = root / str(entry.get("source", ""))
            if source.is_file() and "skillOverrides" in source.read_text():
                found.append(str(entry["source"]))
    return found


def _writes_secret(root: Path, entry: dict[str, object]) -> bool:
    if entry.get("mode") == "fnox":
        return True
    source = root / str(entry.get("source", ""))
    templated = entry.get("mode") == "template" or entry.get("template") == "tera"
    return templated and source.is_file() and "secret(" in source.read_text()
