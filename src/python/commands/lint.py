import shutil
from functools import partial
from pathlib import Path

from bake import console
from bakelib import CiStep, LintStep, LintSteps, PythonSpace

from src.python.core import brewfiles, dotfile_entries, machines, repo, shell_files

INSTALL_ZSH = CiStep(
    "after_install",
    """\
- name: install-zsh
  # `bake lint` runs `zsh -n`, and the Ubuntu runner ships without zsh
  run: sudo apt-get install -y zsh
""",
    frozenset({"lint"}),
)


class LintMixin(PythonSpace):
    def _get_ci_steps(self) -> dict[str, CiStep]:
        return {**super()._get_ci_steps(), "install-zsh": INSTALL_ZSH}

    def _get_lint_steps(self, **options: object) -> LintSteps:
        check = partial(LintStep, tier="fast", at="check", parallel=True)
        return (
            super()
            ._get_lint_steps(**options)
            .add(
                {
                    "shell": check(self._lint_shell),
                    "global-fnox-empty": check(self._assert_global_fnox_empty),
                    "brewfiles": check(self._lint_brewfiles),
                    "secret-writers": check(self._lint_secret_writers),
                }
            )
        )

    def _lint_shell(self) -> None:
        # Same file types as the pre-commit shellcheck hook; ShellCheck cannot parse zsh, so `zsh -n`
        out = self.ctx.run(
            ["git", "ls-files", "-z"],
            capture_output=True,
            stream=False,
            echo=False,
            dry_run=False,
        ).stdout
        sh, zsh = shell_files.classify(filter(None, out.split("\0")))
        if sh:
            self.ctx.run(["shellcheck", "--", *sh])
        for name in zsh:
            self.ctx.run(["zsh", "-n", name])

    def _lint_brewfiles(self) -> None:
        if unknown := machines.unknown_roles(repo.ROOT):
            console.error(
                f"machines.toml: no Brewfile.<role> or keep.<role>.toml for {', '.join(unknown)}",
                markup=False,
                highlight=False,
            )
            raise SystemExit(1)
        for brewfile in brewfiles.every_path(repo.ROOT):
            for number, line in enumerate(brewfile.read_text().splitlines(), 1):
                if not brewfiles.line_allowed(line):
                    console.error(
                        f'{brewfile.name}:{number}: only `cask "name"` lines (and `brew "mise"`) allowed',
                        markup=False,
                        highlight=False,
                    )
                    raise SystemExit(1)
            if shutil.which("brew"):
                self.ctx.run(
                    ["brew", "bundle", "list", "--file", str(brewfile), "--cask"],
                    env={"HOMEBREW_NO_AUTO_UPDATE": "1"},
                )

    def _lint_secret_writers(self) -> None:
        # A secret reaches a program at start, never through a file Apply writes
        if found := dotfile_entries.secret_writers(repo.ROOT):
            console.error(
                f"[dotfiles] entries that write a secret: {', '.join(found)}",
                markup=False,
                highlight=False,
            )
            raise SystemExit(1)

    def _assert_global_fnox_empty(self) -> None:
        # Secrets come only from `bake secret get`; the global fnox config must stay unused
        path = Path.home() / ".config" / "fnox" / "config.toml"
        if not path.exists():
            return
        # fnox exits 0 either way, so judge by output
        secrets = self._fnox_out("list", "-c", str(path))
        providers = self._fnox_out("provider", "list", "-c", str(path))
        if providers or not secrets.startswith("No secrets defined"):
            console.error(
                f"Global fnox config is not empty: {path}. Clear it.",
                markup=False,
                highlight=False,
            )
            raise SystemExit(1)

    def _fnox_out(self, *args: str) -> str:
        cmd = ["fnox", "--no-color", "--no-daemon", *args]
        return self.ctx.run(
            cmd, capture_output=True, stream=False, echo=False, dry_run=False
        ).stdout.strip()
