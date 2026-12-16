import json
import os
import subprocess
from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True)
class SecretName:
    name: str
    project: str
    changed: str  # YYYY-MM-DD


class BwsError(Exception):
    """A bws failure, described without anything bws printed."""


def list_names(token: str) -> list[SecretName]:
    projects = _bws("project", token)
    secrets = _bws("secret", token)
    found = _names(projects, secrets)
    if found is None:
        raise BwsError("bws answered in a format this command does not know")
    return found


def table(rows: list[SecretName]) -> str:
    cells = [("name", "project", "changed")]
    cells += [(row.name, row.project, row.changed) for row in rows]
    name_width = max(len(name) for name, _, _ in cells) + 2
    project_width = max(len(project) for _, project, _ in cells) + 2
    return "\n".join(
        f"{name:{name_width}}{project:{project_width}}{changed}"
        for name, project, changed in cells
    )


def _bws(kind: str, token: str) -> object:
    # bws prints values and notes too, so no error may carry or chain its output
    cmd = ["bws", "--color", "no", kind, "list", "-o", "json"]
    failure = None
    try:
        done = subprocess.run(
            cmd,
            env={**os.environ, "BWS_ACCESS_TOKEN": token},
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
            timeout=60,
        )
        if done.returncode:
            failure = f"bws {kind} list failed with exit code {done.returncode}"
        else:
            return json.loads(done.stdout)
    except FileNotFoundError:
        failure = "bws not found: run `bake setup-dev`"
    except subprocess.TimeoutExpired:
        failure = f"bws {kind} list did not answer in 60 seconds"
    except ValueError:
        failure = f"bws {kind} list did not print JSON"
    raise BwsError(failure)


def _names(projects: object, secrets: object) -> list[SecretName] | None:
    if not isinstance(projects, list) or not isinstance(secrets, list):
        return None
    try:
        names = {project["id"]: str(project["name"]) for project in projects}
        rows = [
            SecretName(
                name=str(secret["key"]),
                project=names.get(secret["projectId"], "-"),
                changed=f"{datetime.fromisoformat(secret['revisionDate']):%Y-%m-%d}",
            )
            for secret in secrets
        ]
    except KeyError, TypeError, ValueError:
        return None
    return sorted(rows, key=lambda row: row.name)
