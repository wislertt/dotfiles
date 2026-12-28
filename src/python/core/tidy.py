import json
import os
import re
import shlex
import tomllib
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from src.python.core import machines, signing, skills


@dataclass(frozen=True)
class Stray:
    kind: str
    name: str
    remove: tuple[tuple[str, ...], ...] = ()
    manual: str | None = None

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.name}"


class Unread(RuntimeError):
    """A listing that could not be read, which must never pass for an empty one."""


def poetry_caches(listing: str) -> list[str]:
    """Cache names from `poetry cache list`; its virtualenvs are not among them."""
    return [
        line.strip()
        for line in listing.splitlines()
        if line.strip() and not line.startswith("No caches")
    ]


# what to do about a Stray bake leaves to the owner, by kind
NEEDS_YOU = {
    "dead-link": "in a folder that needs sudo",
    "leftover": "outside home, so it needs sudo",
    "local-bin": "not from this repo and may hold credentials, so bake leaves it",
    "app": "not installed by a cask: put it in a Brewfile or keep it",
    "duplicate": "uninstall it with the manager that owns the folder",
    "signing-key": "never expires, so it may have been added by hand",
    "skill": "declared nowhere: declare it, keep it or remove it",
    "apm": "a manual apm -g without APM_HOME installed here",
    "ssh-key": "git uses HTTPS, so a GitHub SSH key is unused unless you keep it",
}


def check_report(strays: Sequence[Stray]) -> list[str]:
    """`bake tidy --check` output: what plain `bake tidy` removes, then the rest grouped by kind with the command to run."""
    removable = [s for s in strays if s.remove]
    needs_you = [s for s in strays if not s.remove]
    lines: list[str] = []
    if removable:
        lines += [f"Removed by `bake tidy` ({len(removable)})"]
        lines += [f"  {s.key}" for s in removable]
    if needs_you:
        if lines:
            lines.append("")
        lines.append(
            f"Needs you ({len(needs_you)}): run the command, or keep it with"
            ' "kind:name" = "reason" in src/lib/keep.toml'
        )
        for kind in dict.fromkeys(s.kind for s in needs_you):
            group = [s for s in needs_you if s.kind == kind]
            width = max(len(s.key) for s in group)
            hint = NEEDS_YOU.get(kind)
            lines += ["", f"{kind} ({len(group)})" + (f": {hint}" if hint else "")]
            lines += [
                f"  {s.key:{width}}  {s.manual}".rstrip() if s.manual else f"  {s.key}"
                for s in group
            ]
    return lines


def keep_list(root: Path, roles: Sequence[str] = ()) -> dict[str, str]:
    """The `kind:name = "reason"` entries of the public and private Keep lists and each role's `keep.<role>.toml`."""
    keep: dict[str, str] = {}
    for path in (
        root / "src/lib/keep.toml",
        root / "private/src/lib/keep.toml",
        *machines.role_files(root, "keep.{}.toml", roles),
    ):
        if not path.is_file():
            continue
        for key, reason in tomllib.loads(path.read_text()).items():
            kind, _, name = key.partition(":")
            if not (kind and name and isinstance(reason, str) and reason.strip()):
                raise SystemExit(
                    f'{path}: {key!r} needs a "kind:name" key and a one-line reason'
                )
            keep[key] = reason
    return keep


def cleanup_listing(listing: str) -> dict[str, list[str]]:
    """Names under each `Would uninstall casks:` / `formulae:` heading of `brew bundle cleanup` without `--force`."""
    found: dict[str, list[str]] = {"casks": [], "formulae": []}
    section: list[str] | None = None
    for line in listing.splitlines():
        if line.endswith(":") or line.startswith(("Would ", "Run ")):
            section = found.get(line.removeprefix("Would uninstall ").rstrip(":"))
        elif section is not None and line.strip():
            section.append(line.strip())
    return found


# npm ships these with node itself
NODE_BUNDLED = frozenset({"npm", "corepack"})


ANSI_CODE = re.compile(r"\x1b\[[0-9;]*m")


def uv_tools(listing: str) -> list[str]:
    """Tool names from `uv tool list`; its `- binary` lines are skipped."""
    return [
        line.split()[0]
        for line in ANSI_CODE.sub("", listing).splitlines()
        if line.strip() and not line.startswith(("-", " ", "No tools"))
    ]


def cargo_crates(listing: str) -> list[str]:
    """Crate names from `cargo install --list`; indented lines are binaries."""
    return [
        line.split()[0]
        for line in listing.splitlines()
        if line.strip() and not line[0].isspace()
    ]


def npm_globals(listing: str) -> list[str]:
    """Package names from `npm ls -g --depth=0 --json`, minus what node ships."""
    deps = json.loads(listing or "{}").get("dependencies", {})
    return [name for name in deps if name not in NODE_BUNDLED]


def pnpm_globals(listing: str) -> list[str]:
    """Package names from `pnpm ls -g --json`, a list of global projects."""
    return [
        name
        for project in json.loads(listing or "[]")
        for name in project.get("dependencies", {})
    ]


# Old tool managers mise replaced; a hand-installed Go lives outside home
HOME_LEFTOVERS = (
    ".asdf",
    ".pyenv",
    ".nvm",
    ".bun",
    ".volta",
    ".fnm",
    ".conda",
    "miniconda3",
    "anaconda3",
    "miniforge3",
)
SYSTEM_LEFTOVERS = (Path("/usr/local/go"),)


def _by_hand(*cmd: str | Path) -> str:
    return shlex.join(map(str, cmd))


# a volume that is not mounted now looks the same as a missing target
MOUNT_ROOTS = (Path("/Volumes"), Path("/mnt"), Path("/media"), Path("/run/media"))


def _is_dead(link: Path) -> bool:
    try:
        link.stat()
    except FileNotFoundError:
        target = link.resolve()
        return not any(target.is_relative_to(root) for root in MOUNT_ROOTS)
    except OSError:
        # a target that cannot be reached may still be there
        return False
    return False


def is_virtualenv_bin(folder: Path) -> bool:
    return (folder.resolve().parent / "pyvenv.cfg").exists()


def _in_project(folder: Path) -> bool:
    """Whether a folder is part of a repo or a virtualenv. Homebrew's prefix is a git checkout too, but a tool, not work."""
    folder = folder.resolve()
    return is_virtualenv_bin(folder) or any(
        (parent / ".git").exists() and not (parent / "bin/brew").exists()
        for parent in (folder, *folder.parents)
    )


def dead_links(
    path_dirs: Iterable[Path], home: Path, system: Iterable[Path]
) -> list[Stray]:
    """Links on PATH whose target is gone."""
    skip = set(system)
    strays: list[Stray] = []
    for d in dict.fromkeys(path_dirs):
        if d in skip or not d.is_dir() or _in_project(d):
            continue
        writable = os.access(d, os.W_OK)
        strays += [
            Stray(
                "dead-link",
                skills.shown(link, home),
                remove=(("rm", str(link)),) if writable else (),
                manual=None if writable else _by_hand("sudo", "rm", link),
            )
            for link in sorted(p for p in d.iterdir() if p.is_symlink() and _is_dead(p))
        ]
    return strays


def leftover_folders(home: Path) -> list[Stray]:
    return [
        *(
            Stray(
                "leftover",
                skills.shown(folder, home),
                # read-only caches (conda, module caches) otherwise stop the removal halfway
                remove=(
                    ("chmod", "-R", "u+w", str(folder)),
                    ("rm", "-rf", str(folder)),
                ),
            )
            for folder in (home / name for name in HOME_LEFTOVERS)
            if folder.exists()
        ),
        *(
            Stray("leftover", str(folder), manual=_by_hand("sudo", "rm", "-rf", folder))
            for folder in SYSTEM_LEFTOVERS
            if folder.exists()
        ),
    ]


def local_bin_files(home: Path) -> list[Stray]:
    """Regular files in `~/.local/bin`; one may hold credentials, so bake never reads or deletes it."""
    local_bin = home / ".local" / "bin"
    if not local_bin.is_dir():
        return []
    return [
        Stray("local-bin", p.name, manual=_by_hand("rm", p))
        for p in sorted(local_bin.iterdir())
        if p.is_file() and not p.is_symlink()
    ]


@dataclass(frozen=True)
class Copy:
    tool: str
    binary: str
    path: Path


def declared_mise_tools(root: Path) -> set[str]:
    """The `[tools]` keys of the repo and global mise files, in the form `mise bin-paths` takes (for example `npm:oxfmt`)."""
    keys: set[str] = set()
    for filename in (
        "mise.toml",
        "mise.private.toml",
        "src/config/mise/config.toml",
        "private/src/config/mise/config.toml",
    ):
        path = root / filename
        if path.is_file():
            keys |= set(tomllib.loads(path.read_text()).get("tools", {}))
    return keys


def _is_executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def mise_installs(listing: str) -> dict[str, list[Path]]:
    """Each tool's version folders, old versions included, from `mise ls --installed --json`."""
    try:
        return {
            tool: [Path(version["install_path"]) for version in versions]
            for tool, versions in dict(json.loads(listing)).items()
        }
    except (ValueError, TypeError, KeyError) as exc:
        raise Unread(
            f"`mise ls --installed --json` gave no usable list: {exc!r}"
        ) from exc


def _is_inside(folder: Path, versions: Iterable[Path]) -> bool:
    # PATH can name a version by a link such as `latest`
    spellings = (folder, folder.resolve())
    # a version can itself be a link `mise link` made to another manager's folder, so it stays unresolved
    installs = [
        install
        for version in versions
        for install in (version, version.parent.resolve() / version.name)
    ]
    return any(f.is_relative_to(install) for install in installs for f in spellings)


def other_copies(
    tool_bins: Mapping[str, Sequence[Path]],
    path: Iterable[Path],
    ignore: Iterable[Path],
    installs: Mapping[str, Sequence[Path]],
) -> list[Copy]:
    """Executables on PATH that share a name with one a declared tool ships, outside every version of it mise installed."""
    skip = set(ignore)
    dirs = list(dict.fromkeys(path))
    found: list[Copy] = []
    for tool, own in tool_bins.items():
        versions = installs.get(tool, ())
        elsewhere = [
            d
            for d in dirs
            if d not in own and d not in skip and not _is_inside(d, versions)
        ]
        names = sorted(
            {
                p.name
                for d in own
                if d.is_dir()
                for p in d.iterdir()
                if _is_executable(p)
            }
        )
        for name in names:
            found += [
                Copy(tool, name, d / name)
                for d in elsewhere
                if _is_executable(d / name)
            ]
    return found


def duplicate_strays(copies: Iterable[Copy], home: Path) -> list[Stray]:
    # the path names the manager that owns it; removing the copy is the owner's call
    return [Stray("duplicate", skills.shown(c.path, home)) for c in copies]


def _strings(value: object) -> list[str]:
    if isinstance(value, str):
        return [value]
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _uninstall_steps(cask: Mapping[str, object]) -> list[Mapping[str, object]]:
    artifacts = cask.get("artifacts")
    return [
        step
        for artifact in (artifacts if isinstance(artifacts, list) else [])
        if isinstance(artifact, dict)
        for step in artifact.get("uninstall", [])
        if isinstance(step, dict)
    ]


def _casks(info: str) -> list[dict[str, Any]]:
    return json.loads(info or "{}").get("casks", [])


def apps_owned_by_casks(info: str) -> set[str]:
    """App bundle names from `brew info --cask --installed --json=v2`: each `app` artifact and each app an uninstall deletes."""
    names: set[str] = set()
    for cask in _casks(info):
        for artifact in cask.get("artifacts", []):
            if not isinstance(artifact, dict) or "app" not in artifact:
                continue
            if target := artifact.get("target"):
                names.add(Path(target).name)
            names |= {Path(a).name for a in artifact["app"] if isinstance(a, str)}
        for step in _uninstall_steps(cask):
            names |= {
                Path(p).name for p in _strings(step.get("delete")) if p.endswith(".app")
            }
    return names


def cask_receipt_patterns(info: str) -> list[str]:
    """The `pkgutil` receipt patterns (regexes) the uninstall of each installed cask removes."""
    return list(
        dict.fromkeys(
            pattern
            for cask in _casks(info)
            for step in _uninstall_steps(cask)
            for pattern in _strings(step.get("pkgutil"))
        )
    )


def receipt_apps(files: str) -> set[str]:
    """Top-level app bundles in `pkgutil --files`, wherever the receipt says they went."""
    return {
        line.removeprefix("Applications/")
        for line in files.splitlines()
        if line.endswith(".app") and "/" not in line.removeprefix("Applications/")
    }


def app_strays(applications: Path, owned: set[str]) -> list[Stray]:
    # an app may be MDM-managed or hold data, so bake never deletes one
    return [
        Stray("app", app.stem, manual=_by_hand("rm", "-rf", app))
        for app in sorted(applications.glob("*.app"))
        if app.name not in owned
    ]


def signing_key_strays(
    keys: Iterable[signing.GithubKey], this_machine: str | None, now: datetime
) -> list[Stray]:
    """Expired GitHub GPG keys are deleted; one that never expires may have been added by hand, so it is only named."""
    strays: list[Stray] = []
    for key in keys:
        state = signing.status(key, this_machine, now)
        delete = ("gh", "api", "-X", "DELETE", f"user/gpg_keys/{key.id}")
        name = key.name or key.key_id
        if state == "expired":
            # the stored gh login has the admin:gpg_key scope; a token in the shell may not
            unset = [arg for var in signing.GH_TOKEN_VARS for arg in ("-u", var)]
            strays.append(
                Stray("signing-key", name, remove=(("env", *unset, *delete),))
            )
        elif state == "no expiry":
            strays.append(Stray("signing-key", name, manual=_by_hand(*delete)))
    return strays


_TOOLCHAIN = re.compile(
    r"(?P<channel>stable|beta|nightly|\d+\.\d+(?:\.\d+)?)"
    r"(?:-(?P<date>\d{4}-\d{2}-\d{2}))?(?:-(?P<host>.+))?"
)
CHANNELS = frozenset({"stable", "beta", "nightly"})


PIN_FILES = ("rust-toolchain.toml", "rust-toolchain")


def repos_roots(root: Path) -> list[Path]:
    """The folders `src/lib/tidy.toml` names under `repos`, where Tidy looks for Rust pins and `by-hand` for git repos."""
    path = root / "src/lib/tidy.toml"
    if not path.is_file():
        return []
    repos = tomllib.loads(path.read_text()).get("repos", [])
    if not (isinstance(repos, list) and all(isinstance(r, str) for r in repos)):
        raise SystemExit(f"{path}: repos needs to be a list of folders")
    roots = [Path(r).expanduser() for r in repos]
    for folder in roots:
        if not folder.is_dir():
            raise Unread(f"{path} names {folder}, which is not a folder")
    return roots


def scratch_setting(root: Path) -> str | None:
    """The folder private's `src/lib/tidy.toml` names under `scratch`: where it is says whose machine this is."""
    path = root / "private/src/lib/tidy.toml"
    if not path.is_file():
        return None
    scratch = tomllib.loads(path.read_text()).get("scratch")
    if not isinstance(scratch, str | None):
        raise SystemExit(f"{path}: scratch needs to be a folder")
    return scratch


def _pinned_channel(path: Path) -> str | None:
    """The channel a pin file names, if any. One that cannot be read may pin a toolchain, so it is never skipped."""
    try:
        text = path.read_text()
    except (OSError, UnicodeDecodeError) as exc:
        raise Unread(f"{path}: {exc}") from exc
    try:
        table = tomllib.loads(text).get("toolchain", {})
    except tomllib.TOMLDecodeError as exc:
        lines = text.split()
        # the legacy file may hold just the channel
        if path.suffix or len(lines) != 1:
            raise Unread(f"{path}: {exc}") from exc
        return lines[0]
    if isinstance(table, dict):
        channel = table.get("channel")
        if isinstance(channel, str | None):
            return channel
    raise Unread(f"{path}: its toolchain needs to be a table with a channel name")


def rust_pins(roots: Iterable[Path]) -> set[str]:
    """Channels pinned at repo roots one or two folders below each repos root; deeper pins are not read, to keep the scan cheap."""
    return {
        channel
        for root in roots
        for pattern in ("*", "*/*")
        for name in PIN_FILES
        for path in root.glob(f"{pattern}/{name}")
        if path.is_file() and (channel := _pinned_channel(path))
    }


def _channel(name: str) -> str | None:
    """The channel and any date of a toolchain or pin, without the host."""
    match = _TOOLCHAIN.fullmatch(name)
    if not match:
        return None
    return match["channel"] + (f"-{match['date']}" if match["date"] else "")


def _is_pinned(channel: str, pins: Iterable[str]) -> bool:
    for pin in filter(None, map(_channel, pins)):
        # rustup resolves a pin like 1.100 to some 1.100.x
        if channel == pin or (pin.count(".") == 1 and channel.startswith(f"{pin}.")):
            return True
    return False


def rust_toolchain_strays(listing: str, pins: Iterable[str]) -> list[Stray]:
    """Numbered and dated toolchains from `rustup toolchain list` that no repo pins; channels, custom toolchains and any marked active or default are left alone."""
    pins = list(pins)
    rows = [line.partition(" ") for line in listing.splitlines() if line.strip()]
    return [
        Stray(
            "rust-toolchain", name, remove=(("rustup", "toolchain", "uninstall", name),)
        )
        for name, _, marks in rows
        if not re.search("active|default", marks)
        and (channel := _channel(name))
        and channel not in CHANNELS
        and not _is_pinned(channel, pins)
    ]


# the stored gh login has the key scopes; a token in the shell may not
_WITH_STORED_GH_LOGIN = ("env", *(a for v in signing.GH_TOKEN_VARS for a in ("-u", v)))


def ssh_key_strays(listing: str) -> list[Stray]:
    """Every SSH login key from `gh api --paginate --slurp user/keys`; a key was added by hand, so it is only named."""
    return [
        Stray(
            "ssh-key",
            key.get("title") or str(key["id"]),
            manual=_by_hand(
                *_WITH_STORED_GH_LOGIN, "gh", "ssh-key", "delete", key["id"], "--yes"
            ),
        )
        for page in json.loads(listing or "[]")
        for key in page
    ]


def skill_strays(
    home: Path,
    lib_home: Path,
    declared: set[str],
    kept: set[str],
    apm_home: Path,
    tool_owned: Collection[str] = (),
    unplaced: Collection[Path] = (),
) -> list[Stray]:
    """Skill links that are broken, Claude or library ones naming an undeclared skill, or unplaced (user-level links of skills not on the user-level list), which Tidy removes; undeclared skill folders and apm's default folder, which it only names. A tool's skills are its own, never Strays."""
    known = declared | kept
    orphans = skills.orphan_links(home, lib_home, known, tool_owned)
    links = [
        Stray("skill-link", p.name, remove=(("rm", str(p)),))
        for p in dict.fromkeys((*orphans, *unplaced))
    ]
    folders: dict[str, list[Path]] = {}
    for where in (
        home / skills.AGENT_SKILLS,
        home / skills.CLAUDE_SKILLS,
        lib_home / skills.AGENT_SKILLS,
    ):
        if not where.is_dir():
            continue
        for entry in sorted(where.iterdir()):
            if (
                entry.name not in tool_owned
                and entry not in orphans
                and entry.is_dir()
                and entry.name not in known
            ):
                folders.setdefault(entry.name, []).append(entry)
    # a draft or a synced skill may be the only copy, so bake never deletes one
    return [
        *links,
        *(
            Stray("skill", name, manual=_by_hand("rm", "-rf", *paths))
            for name, paths in sorted(folders.items())
        ),
        *(
            [
                Stray(
                    "apm",
                    skills.shown(default, home),
                    manual=_by_hand("rm", "-rf", default),
                )
            ]
            if (default := home / ".apm").exists() and default != apm_home
            else []
        ),
    ]
