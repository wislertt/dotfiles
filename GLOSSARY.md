# dotfiles

A machine's shared shell, tool and script configuration, kept as a public repo with a private companion. This context names the four times work happens and the places things live.

## Language

### Times

**Apply**:
Run with `bake apply`. The ritual that links the repo's files into place, enforces the macOS settings scripts, and then Asserts that Use will succeed. Cheap and safe to repeat.
_Avoid_: Install, deploy

**Setup**:
Run with `bake setup-dev`. The ritual that prepares a machine: installs what is missing (tools, macOS apps), sets up secrets access, and ends with an Apply. Never upgrades anything already installed. Needed once per machine, which on a fresh machine includes getting the tool manager in place, and again when a new tool needs to take effect.
_Avoid_: Install, provision, init, bootstrap

**Update**:
Run with `bake update`, on demand. The ritual that upgrades what is already installed (tools, macOS apps). Setup installs, Update upgrades, and Apply does neither. Apply removes only skill links (ADR 0003). Setup removes those, plus a Global skill its previous install deployed and the lock no longer does (with its links), and an earlier install's copy in `~/.agents/skills` once the skill library holds it. Update removes such a skill and copy too, plus old versions and caches it replaced. Setup and Update also delete GitHub GPG keys: this machine's stale ones without asking, other machines' expired ones after asking.
_Avoid_: Upgrade, refresh (Refresh is for secrets)

**Tidy**:
Run with `bake tidy`, on demand and not one of the four times. Removes every Stray it can with the manager that owns it, without asking, and lists the rest with the command to run: anything needing an administrator, apps, unknown files in the local bin folder, copies of a mise tool, GitHub signing keys that never expire and GitHub SSH keys. `bake tidy --check` lists them all and fails if there are any, removing nothing. It also prints what only the owner can judge (git worktrees and branches, scratch folders, Docker images and volumes no container uses) and never removes it. Its slower tiers clear Disposable caches: `caches` (`bake tidy -s`) with each tool's own command, and `heavy` (`bake tidy -a`) with Mole on macOS as well, which also empties the Trash unless Mole's whitelist names it.
_Avoid_: Clean (`bake clean` is for files in the repo), prune, dedupe

**Stray**:
Something installed on the machine that no declaration accounts for: not in a mise config, not in a Brewfile, and not on a keep list. A copy of a declared mise tool elsewhere on `PATH` (a Homebrew `jq` after `jq` moved to `mise.toml`) is one kind of Stray; system directories, mise shims, virtualenvs and mise's other installed versions of the same tool are not. So is a GitHub signing key that has expired or never expires, other than this machine's own, any SSH key on the GitHub account (git uses HTTPS), and a numbered or dated Rust toolchain that no repo under the repos roots in `src/lib/tidy.toml` pins (the `stable`, `beta` and `nightly` channels never are, nor one rustup marks active or default). In the skills folders (the Skill library, `~/.agents/skills` and `~/.claude/skills`), a broken link, a library or `~/.claude/skills` link that names an undeclared skill, or a user-level link Apply made for a skill off the User-level list (`skill-link`), an undeclared folder (`skill`) and a leftover `~/.apm` are Strays.
_Avoid_: Orphan, leftover, junk

**Keep list**:
The record of things deliberately left installed without a declaration, each with a one-line reason, so Tidy passes over them (`src/lib/keep.toml`, keyed `kind:name` as Tidy prints it). A private keep list in the private companion repo holds those that reveal an account, employer or work setup.
_Avoid_: Allowlist, ignore list, exceptions

**Use**:
Whenever something that invokes our dotfiles runs, such as a linked script or a shell start. Not a command: it happens on its own, and a failure here is a surprise.
_Avoid_: Run time, launch

### Places

**Dotfile group**:
A named set of files that Apply links to one target. A new file in an existing group needs nothing more; a new target needs a new group.
_Avoid_: Module, bundle

**Partly owned file**:
A file an app also rewrites (Claude Code's settings, Zed's settings), where Apply owns only the listed keys and leaves the app's other keys alone. An enforced key is set back on every Apply; a default key is set only while the file lacks it, so the app may change it after that.
_Avoid_: Managed file (a whole-file link), template

**Private group**:
A dotfile group that lives in the private companion repo because it reveals an account, employer or work setup, or is personal.
_Avoid_: Secret group, hidden config

**Assert**:
A check that reports what is missing and changes nothing, the read-only counterpart of Setup's steps. An Apply ends with an Assert that Use will succeed: the age key is present, the secret store token is stored, and each declared secret resolves. Prints no values.
_Avoid_: Preflight, doctor, health check

**Brewfile**:
The macOS-only list of GUI apps that Setup installs and Update upgrades. Casks only, plus mise itself (the bootstrap, so Update upgrades it): anything else the tool manager installs. A private Brewfile in the private companion repo holds apps that reveal an account or employer, and a Role Brewfile holds apps only some machines get.
_Avoid_: Package list, app manifest

**Role**:
A label a machine has in the private machine list (`machines.toml`, keyed by serial number on macOS and the systemd machine ID on Linux, each entry giving the machine's Machine name and roles), such as `work`. A role adds its own Brewfile and Keep list on the machines that have it; a machine not in the list has no roles.
_Avoid_: profile, host

**Machine name**:
A short name the owner gives a machine (lowercase letters, digits and `-`, such as `work-mac`), kept in the private machine list. Setup asks for it on a machine the list does not have and adds it there; anything else that needs it fails and says to run Setup. It is public as part of the Signing key's title on GitHub. CI, which has no private list, sets it with `DOTFILES_MACHINE_NAME`.
_Avoid_: hostname

**Machine tag**:
The first six hex characters of a SHA-256 hash of the machine's hardware UUID (Linux: `/etc/machine-id`), so the ID itself never leaves the machine. It names the machine in public: the Signing key's title and the Working branch. Unlike the Machine name, nobody chooses it and it needs no machine list.
_Avoid_: machine ID (the unhashed ID it comes from), machine name

**Working branch**:
`working-<machine tag>`, the one long-lived branch a machine commits dotfiles work to with `bake -g commit`, named the same in the public repo and its private companion. One per machine, so two machines never push to the same branch.
_Avoid_: feature branch, `working` (the single branch every machine shared before)

**Sync**:
Run with `/sync-dotfiles`. Landing this machine's Working branch on main in both repos, private first and then public repointed at the new private main, then bringing main back to this machine. It lands locally by default, through a PR it merges once CI passes when CI must check the change.
_Avoid_: deploy, release, pull (bringing main back is only its last part)

**Disposable**:
State a machine regenerates and nothing versions, so it is never backed up or edited by hand.
_Avoid_: Temp, cache (a cache is one kind of disposable)

**Signing key**:
The machine's own GPG key for signing commits, created by Setup and never copied off the machine. It expires 60 days out; Setup and Update renew the same key when under half that remains and keep GitHub holding exactly one copy per machine, titled `dotfiles: <machine name> (<machine tag>)`. It carries a UID for each email git may commit as (the signing email and the `user.email` of each conditional include), because GitHub verifies a commit only when its committer email is on the key; a UID added later means a new upload. A machine no longer in use stops renewing, so its key expires and Update offers to delete it from GitHub.
_Avoid_: GPG key (ambiguous with keys added by hand), rotation (renewal keeps the same key)

### Skills

**Own skill**:
A skill the owner of these dotfiles wrote, or started from someone else's and now edits by hand; nothing tracks the original. Every Own skill is private: it lives in the private companion repo's `src/skills/<name>`. As a Global skill it is declared by name, never installed: Apply links it into the Skill library from the private checkout, so an edit takes effect at once and the submodule commit pins it. Another repo that declares it as a Repo skill installs it from the companion like an Upstream skill.
_Avoid_: Custom skill, local skill

**Upstream skill**:
A skill written by someone else, installed from its source repo at a pinned version and never edited in place. A declaration names one skill's folder (`owner/repo/path#<pin>`) or a whole Skill package (`owner/repo#<pin>`).
_Avoid_: Third-party skill, vendored skill

**Skill package**:
A source repo declared whole, so it installs every skill its package lists (a Claude Code `plugin.json`, read by apm). Its skills are named only in the lock, and Apply, the Assert and Tidy go by those names.
_Avoid_: Plugin (a Claude Code plugin is installed by Claude Code, not by apm), skill set

**Global skill**:
A skill useful in any repo, so it is installed in the Skill library once per machine and linked where the User-level list and the Repo link lists say. Only these dotfiles (the public repo and its private companion) declare Global skills; any other repo declares Repo skills.
_Avoid_: User skill, personal skill

**User-level list**:
The Global skills that every session on the machine sees. Apply links only these at user level and removes the user-level links it made for the rest; the private companion declares the list (`USER_SKILLS`). With no private companion there is no list and Apply links every library skill. An empty list links none.
_Avoid_: User group, Placement manifest

**Repo link list**:
The library skills that the private companion lists for one repo (`REPO_LINKS`, keyed `owner/name`). Apply links them into that repo's main checkout, outside its git, and removes them when their line goes (ADR 0007). The repo declares and commits nothing, unlike with a Repo skill. With no private companion there is none.
_Avoid_: Repo skills, project skills

**Skill library**:
The folder that holds every Global skill and that no agent host scans: `$XDG_DATA_HOME/dotfiles/skill-library/.agents/skills` (default under `~/.local/share`). Setup installs Upstream skills into it, and Apply links Own skills into it from the private checkout and Tool skills from where their tool installs them. Agents see a library skill only through a link: Apply links each skill on the User-level list into `~/.agents/skills` and on to `~/.claude/skills`, and each skill on a Repo link list into that repo (ADR 0007).
_Avoid_: Skill store, skill cache

**Repo skill**:
A skill tied to a stack, tool or domain that only some repos have, so each repo that needs it declares it and installs it.
_Avoid_: Project skill, local skill

**Tool skill**:
A Global skill that a tool installs and updates itself (Orca's skills), declared by name and owner but no source. The installer never touches it, it is never a Stray, and nothing fails when it is missing.
_Avoid_: Bundled skill, built-in skill

**Skill manifest**:
The declared list of skills installed from a source, with their pins. The public one is in this repo; a private one in the private companion repo holds any Upstream skill that reveals an account or employer. Global Own skills are not in it, since Apply links them from the checkout. A skill on disk that no manifest declares is a Stray.
_Avoid_: Lock (the installer's own record), skill list

**Skill visibility**:
How much of a skill an agent offers: Shown (the model sees its name and description and may use it on its own) or User-only (hidden from the model, but the user can still invoke it by name). It comes from the skill's own `SKILL.md` header (`disable-model-invocation: true` is User-only); dotfiles declare none. A skill no one wants is not declared.
_Avoid_: Enabled, active, name-only, level

### Verification

**Fresh-machine job** (workflow `test-e2e-fresh-machine`):
The CI run that follows the fresh-machine path (install the tool manager, Setup, Apply) on a clean runner, with the same commands as a real machine and throwaway secret values. It proves the public repo works without the private companion.
_Avoid_: Bootstrap job, install test

### Secrets

**Secret reference**:
The name of a secret, tracked in the repo, that says what is needed and where to fetch it. Never carries the value.
_Avoid_: Secret, key, token

**Secret value**:
The actual confidential string. It lives only in the secret store and is handed to a program at start; it is never written into a file we manage.
_Avoid_: Secret, key, token, credential

**Refresh**:
Re-fetching secret values into the local cache so the next start sees the current ones. It changes the cache and nothing else.
_Avoid_: rotate (rotating changes the value itself)
