##### Global: same in every shell #####

# starship: prompt
eval "$(starship init zsh)"

# gcloud: add the SDK to PATH and enable tab completion
if [ -f /opt/homebrew/share/google-cloud-sdk/path.zsh.inc ]; then
    . /opt/homebrew/share/google-cloud-sdk/path.zsh.inc
    . /opt/homebrew/share/google-cloud-sdk/completion.zsh.inc
fi

# kiro: shell integration, only inside Kiro's terminal
[[ "$TERM_PROGRAM" == "kiro" ]] && . "$(kiro --locate-shell-integration-path zsh)"

# zsh completion: load ~/.zfunc completions and use a selectable menu
fpath+=~/.zfunc
autoload -Uz compinit
compinit
zstyle ':completion:*' menu select

# launchctl: GUI apps inherit this PATH; built from a clean login shell, not this one, so an inherited entry cannot cycle back.
[[ $OSTYPE == darwin* ]] && (( $+commands[launchctl] )) && {
    () {
        local -aU dirs=(${^${(s.:.)"$(env -i HOME=$HOME USER=$USER LOGNAME=$LOGNAME SHELL=/bin/zsh PATH=/usr/bin:/bin:/usr/sbin:/sbin /bin/zsh -lc 'print -r -- $PATH')"}}(N-/))
        (( $#dirs )) && launchctl setenv PATH "${(j.:.)dirs}"
    } &>/dev/null &!
}

# mise: activate managed tool versions
eval "$(mise activate zsh)"

# git-credential-manager: no default store on Linux (macOS uses the Keychain)
[[ $OSTYPE == linux* ]] && export GCM_CREDENTIAL_STORE=secretservice

# gh: GITHUB_TOKEN is not exported at shell start; a rotated token used to leave every shell a stale value (401) that hid the working gh login
# Only mise reads it from the environment without falling back to `gh auth token` (jactionlint and actions-up fall back on their own), so it is handed out per call: to mise, and to bake, whose Update runs `mise upgrade` as a subprocess
_gh_token_run() {
    local token
    # gh auth token echoes an ambient GITHUB_TOKEN, which is how a stale one hid the working login: strip both first
    if token=$(env -u GITHUB_TOKEN -u GH_TOKEN gh auth token 2>/dev/null) && [[ -n $token ]]; then
        GITHUB_TOKEN=$token "$@"
    else
        "$@"
    fi
}

mise() {
    case ${1:-} in
        # shell-state subcommands rewrite the shell, so they keep the eval mise's own function gives them
        deactivate|shell|sh)
            # help text is not zsh code: with a help flag, fall through to the binary, as mise's own function does
            if [[ ! " $* " =~ " -h " ]] && [[ ! " $* " =~ " --help " ]]; then
                eval "$(command mise "$@")"
            else
                command mise "$@"
            fi
            ;;
        *) _gh_token_run command mise "$@" ;;
    esac
}

bake() { _gh_token_run command bake "$@" }

# gpg: warn before the commit signing key expires, since git then refuses to commit; Update renews it
() {
    local key expires days
    key=$(git config --get user.signingkey 2>/dev/null) || return 0
    expires=$(gpg --list-keys --with-colons "$key" 2>/dev/null | awk -F: '$1 == "pub" { print $7; exit }')
    [[ -n $expires ]] || return 0
    zmodload -F zsh/datetime p:EPOCHSECONDS
    days=$(( (expires - EPOCHSECONDS) / 86400 ))
    if (( expires <= EPOCHSECONDS )); then
        print -u2 "GPG signing key expired; commits fail until you run: bake update"
    elif (( days < 7 )); then
        print -u2 "GPG signing key expires in $days days; run: bake update"
    fi
}

##### Per-project: depends on the directory the shell starts in #####

# rust: run freshly built binaries by name
[ -d target/debug ] && export PATH="./target/debug:$PATH"
[ -d target/release ] && export PATH="./target/release:$PATH"

##### Per-directory: follows cd #####

# python: before each prompt, activate the nearest .venv up from the current directory, so it follows cd and a recreated venv
_venv_follow() {
    local dir=$PWD venv=
    while [[ $dir != / ]]; do
        [[ -f $dir/.venv/bin/activate ]] && { venv=$dir/.venv; break }
        dir=${dir:h}
    done
    [[ $VIRTUAL_ENV == "$venv" ]] && return
    if [[ -n $VIRTUAL_ENV ]]; then
        # a venv activated by hand, or inherited from a parent process, is left alone
        [[ $VIRTUAL_ENV == "$_VENV_FOLLOWED" ]] && (( $+functions[deactivate] )) || return
        deactivate
    fi
    unset _VENV_FOLLOWED
    [[ -n $venv ]] || return
    source $venv/bin/activate
    _VENV_FOLLOWED=$VIRTUAL_ENV
}
autoload -Uz add-zsh-hook
add-zsh-hook precmd _venv_follow
_venv_follow
