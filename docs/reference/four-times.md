# Four times

Every new thing is assigned to one of these when it is added, and captured in that step.

- **Apply**: `bake apply`, links dotfiles. It only links (and removes the links of undeclared skills, as Tidy would), never overwriting a regular file unless run with `--force`. It never asks for confirmation, on a terminal or not, so a human, an agent and CI get the same behaviour. What it does with a file or symlink already at a target is in [Conflicts](../../README.md#conflicts). On macOS it then runs every macOS settings script, so a setting the system or the owner reverted is repaired on every Apply. Then it runs the assert (age key present, Bitwarden token stored, each declared secret resolves; no values printed, nothing written; resolving a secret may contact the secret store). On failure it exits nonzero and reports what is missing, without saying how to fix it; the one exception is an Own skill whose `~/.agents/skills` entry is not the checkout link, which names its escape (Apply never removes it itself).
- **Setup**: `bake setup-dev`, installs tools from mise (`mise.toml`) and, on macOS, the casks in `src/lib/Brewfile`, private's `src/lib/Brewfile` and each of this machine's role Brewfiles; mise tools are not upgraded. Creates the age key and reports whether the Bitwarden token is stored (`bake setup-fnox` stores it), then `bake apply`, then a second `mise install` for the global tools Apply's links declare (the first install cannot see them), then the Signing key (create, renew, publish to GitHub).
- **Update**: `bake update`, on demand. Upgrades tools and, on macOS, Brewfile apps, then prunes what it replaced (`mise prune`, `uv cache prune`, on macOS `brew cleanup`), moves the Global skills to their newest allowed versions and shows the diff, then renews and publishes the Signing key.
- **Use**: not a bake command. Whenever something that invokes our dotfiles runs (a linked script, a shell start).

Why Apply reruns what it enforces: Apply is a convergence command, and its promise is that the machine ends up in the state the repo describes, every run. Drift comes from outside the repo (a macOS update, the owner's own hand), so an unchanged source file says nothing about the machine; nothing Apply enforces is gated on a stamp of whether it ran. Work that is cheap enough runs every Apply; work that is not belongs in Setup or Update by what it is, never behind a ran-once stamp.

Fresh machine: install mise, log in to GitHub and clone (the private submodule needs it; move the `~/.config/gh/config.yml` the login writes aside, since Apply links that file), then `mise install`, `bake setup-fnox`, `bake setup-dev`. Everyday: `bake apply`.

What each of them removes is in [tidy.md](./tidy.md).
