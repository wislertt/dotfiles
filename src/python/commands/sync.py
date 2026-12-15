import json
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from bake import command, console

from src.python.commands.git import GitMixin
from src.python.core import repo, signing
from src.python.core import sync_commit as plan
from src.python.core import sync_status as status_core
from src.python.core.signing import GH_TOKEN_VARS
from src.python.core.sync import Repo, RepoSnapshot, read_snapshot, working_branch


class SyncMixin(GitMixin):
    @command(
        help="Commit both repos to this machine's working branch, private first, then public with the new pointer"
    )
    def commit(
        self,
        message: Annotated[
            str | None,
            typer.Option(
                "-m",
                "--message",
                help="Commit message (default: chore(wip): <n> files on <tag>)",
            ),
        ] = None,
        push: Annotated[
            bool, typer.Option(help="Also push the working branch in both repos")
        ] = False,
    ) -> None:
        tag = signing.read_machine_tag(self.ctx)
        if tag is None:
            raise SystemExit("No machine tag to name the working branch by")
        target = working_branch(tag)
        for which, path in self._repos():
            self._commit_repo(which, path, tag, target, message)
        if push:
            for which, path in self._repos():
                self._push_repo(which, path, target)

    @command(help="Show where both repos stand against origin/main and the next step")
    def sync_status(
        self,
        json_output: Annotated[
            bool, typer.Option("--json", help="Print the same fields as JSON")
        ] = False,
        fetch: Annotated[
            bool, typer.Option(help="Fetch origin first, so behind is current")
        ] = True,
    ) -> None:
        tag = signing.read_machine_tag(self.ctx)
        branch = working_branch(tag) if tag else None
        snapshots: dict[Repo, RepoSnapshot] = {}
        github: dict[Repo, status_core.GitHubFacts] = {}
        for which, path in self._repos():
            if fetch:
                self._git(path, "fetch", "--quiet", "origin")
            github[which] = self._github(path, branch)
            merged = self._fetch_merged_head(path, github[which].pr, fetch=fetch)
            snapshots[which] = self._snapshot(path, branch, merged)
        status = status_core.Status.from_snapshots(snapshots, github)
        now = datetime.now(UTC)
        if json_output:
            typer.echo(json.dumps(status_core.to_json(status, now, branch), indent=2))
        else:
            typer.echo(status_core.table(status, now))

    def _github(self, path: Path, branch: str | None) -> status_core.GitHubFacts:
        """The PR from the working branch and the latest CD run on main, from gh."""
        if shutil.which("gh") is None:
            return status_core.GitHubFacts(known=False)
        runs = self._gh(
            path,
            "run",
            "list",
            "--workflow",
            "cd.yml",
            "--branch",
            "main",
            "--limit",
            "1",
            "--json",
            "status,conclusion,createdAt,url",
        )
        prs = (
            self._gh(
                path,
                "pr",
                "list",
                "--head",
                branch,
                "--state",
                "all",
                "--limit",
                "1",
                "--json",
                "number,state,url,headRefOid",
            )
            if branch
            else "[]"
        )
        if runs is None or prs is None:
            return status_core.GitHubFacts(known=False)
        return status_core.GitHubFacts(
            pr=status_core.parse_pull_request(prs), cd=status_core.parse_cd_run(runs)
        )

    def _gh(self, path: Path, *args: str) -> str | None:
        # the stored gh login, like the Signing key's upload; bake's pty would colour the JSON
        done = self.ctx.run(
            ["gh", *args],
            cwd=path,
            env={**dict.fromkeys(GH_TOKEN_VARS), "NO_COLOR": "1"},
            capture_output=True,
            stream=False,
            echo=False,
            check=False,
        )
        return None if done.returncode else done.stdout

    def _repos(self) -> list[tuple[Repo, Path]]:
        """The checked-out repos in Repo order."""
        private = repo.private_checkout()
        checked_out = [(Repo.PRIVATE, private)] if private else []
        return [*checked_out, (Repo.PUBLIC, repo.ROOT)]

    def _snapshot(
        self, path: Path, working: str | None = None, merged_head: str | None = None
    ) -> RepoSnapshot:
        return read_snapshot(lambda *args: self._git(path, *args), working, merged_head)

    def _fetch_merged_head(
        self, path: Path, pr: status_core.PullRequest | None, *, fetch: bool
    ) -> str | None:
        """A merged PR's head SHA, fetched from its PR ref when missing here."""
        if not pr or pr.state != status_core.PrState.MERGED or not pr.head_sha:
            return None
        missing = self._git(path, "cat-file", "-t", pr.head_sha).strip() != "commit"
        if missing and fetch:
            self._git(path, "fetch", "--quiet", "origin", f"refs/pull/{pr.number}/head")
        return pr.head_sha

    def _commit_repo(
        self, which: Repo, path: Path, tag: str, target: str, message: str | None
    ) -> None:
        snap = self._snapshot(path)
        if not snap.uncommitted:
            console.info(f"{which.value}: nothing to commit")
            return
        self._onto_working_branch(which, path, snap, target)
        self._git(path, "add", "-A", check=True)
        staged = self._git(path, "diff", "--cached", "--name-only").splitlines()
        text = plan.commit_message(staged, tag, message, repo=which)
        self._git(path, "commit", "--quiet", "-m", text, check=True)
        console.success(f"{which.value}: {text} ({target})")
        for file in staged:
            console.echo(f"  {file}")

    def _onto_working_branch(
        self, which: Repo, path: Path, snap: RepoSnapshot, target: str
    ) -> None:
        try:
            step = plan.branch_step(snap, target)
        except plan.StrandedCommitsError as error:
            raise SystemExit(f"{which.value}: {error}") from error
        if step in (plan.BranchStep.RENAME, plan.BranchStep.RENAME_AND_SWITCH):
            self._git(path, "branch", "-m", plan.OLD_BRANCH, target, check=True)
            console.info(f"{which.value}: renamed {plan.OLD_BRANCH} to {target}")
        if step in (plan.BranchStep.SWITCH, plan.BranchStep.RENAME_AND_SWITCH):
            self._git(path, "switch", "--quiet", target, check=True)
        elif step is plan.BranchStep.CREATE:
            self._git(path, "switch", "--quiet", "-c", target, check=True)
            console.info(f"{which.value}: created {target}")

    def _push_repo(self, which: Repo, path: Path, target: str) -> None:
        if target not in self._snapshot(path).branches:
            console.info(f"{which.value}: no {target} to push")
            return
        self._git(path, "push", "--quiet", "-u", "origin", target, check=True)
        console.success(f"{which.value}: pushed {target}")
