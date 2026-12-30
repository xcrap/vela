#!/bin/sh
# The release builder pins the exact standalone archive served with this file.
set -eu

fail() {
    printf 'Vela install failed. %s\n' "$*" >&2
    exit 1
}

valid_hash() {
    case $1 in *[!0-9a-f]*) return 1 ;; esac
    [ "${#1}" = 64 ]
}

# A symlink to the standalone command would hide its package directory.
# Keep HOME and the caller's arguments quoted in the installed launcher.
launcher() {
    printf '#!/bin/sh\n# Vela installer %s\n' "$1"
    printf 'exec "$HOME/.local/share/vela/%s/vela" "$@"\n' "$1"
}

managed_launcher() {
    [ -f "$command_path" ] && [ ! -L "$command_path" ] || return 1
    {
        IFS= read -r first && IFS= read -r second
    } < "$command_path" || return 1
    [ "$first" = '#!/bin/sh' ] || return 1
    previous=${second#'# Vela installer '}
    valid_hash "$previous" && launcher "$previous" | cmp -s - "$command_path"
}

check_destination() {
    if [ -e "$command_path" ] || [ -L "$command_path" ]; then
        managed_launcher || fail "Refusing to overwrite $command_path. Move it aside and try again."
    fi
}

fetch() {
    archive=$work/vela.tar.gz
    printf 'Downloading Vela…\n'
    curl -q -fsSL --proto '=https' --proto-redir '=https' -o "$archive" \
        https://xcrap.github.io/vela/download/vela.tar.gz || fail 'Could not download the archive.'
    if command -v sha256sum >/dev/null 2>&1; then
        digest=$(sha256sum < "$archive")
    else
        digest=$(shasum -a 256 < "$archive")
    fi
    [ "${digest%% *}" = "$expected" ] || fail 'SHA-256 mismatch. No archive was extracted. Retry the install.'
    tar -xzf "$archive" -C "$work" || fail 'Could not unpack the verified archive.'
    [ -d "$work/vela" ] && [ ! -L "$work/vela" ] &&
        [ -f "$work/vela/vela" ] && [ -x "$work/vela/vela" ] && [ ! -L "$work/vela/vela" ] ||
        fail 'The archive does not contain the Vela launcher.'
    printf '%s\n' "$expected" > "$work/vela/.installed"
    mv "$work/vela" "$version"
}

cleanup() {
    if [ -n "$temporary" ]; then rm -f "$temporary"; fi
    if [ -n "$work" ]; then rm -rf "$work"; fi
    rmdir "$lock"
}

main() {
    umask 077
    expected=__VELA_SHA256__
    valid_hash "$expected" || fail 'Use the published installer with its archive checksum.'
    case ${HOME-} in /*) ;; *) fail 'Set HOME to your absolute home directory.' ;; esac
    platform=$(uname -sm)
    case "$platform" in
        'Darwin arm64')
            xcode-select -p >/dev/null 2>&1 || fail 'Install the Command Line Tools with xcode-select --install.'
            ;;
        'Linux x86_64'|'Linux aarch64'|'Linux arm64')
            command -v flock >/dev/null 2>&1 || fail 'Install flock from util-linux.'
            ;;
        *) fail 'Use a native Apple Silicon terminal or Linux on x86-64 or ARM64.' ;;
    esac
    bin=$HOME/.local/bin
    command_path=$bin/vela
    root=$HOME/.local/share/vela
    version=$root/$expected
    [ ! -L "$root" ] && [ ! -L "$bin" ] || fail 'Refusing to install into a symlinked directory.'
    check_destination
    mkdir -p "$bin" "$root"

    # Serialize installers and stage each rename on its own filesystem.
    work=
    temporary=
    lock=$root/.install-lock
    mkdir "$lock" || fail "Could not lock $root. Check for another installer."
    trap cleanup 0
    trap 'exit 1' 1 2 15
    if [ -e "$version" ] || [ -L "$version" ]; then
        [ -d "$version" ] && [ ! -L "$version" ] &&
            [ -f "$version/.installed" ] && [ ! -L "$version/.installed" ] &&
            [ -f "$version/vela" ] && [ -x "$version/vela" ] && [ ! -L "$version/vela" ] &&
            printf '%s\n' "$expected" | cmp -s - "$version/.installed" ||
            fail "Unrecognized or incomplete installation at $version. Move it aside and try again."
    else
        work=$(mktemp -d "$root/.install.XXXXXXXX")
        fetch
    fi

    temporary=$(mktemp "$bin/.vela.XXXXXXXX")
    launcher "$expected" > "$temporary"
    chmod 700 "$temporary"
    if [ -e "$command_path" ] || [ -L "$command_path" ]; then
        check_destination
        mv -f "$temporary" "$command_path"
        temporary=
    else
        # A concurrent creation at this name must never be overwritten.
        ln "$temporary" "$command_path"
    fi
    printf 'Installed Vela at %s\n' "$command_path"
    if [ "$(command -v vela || :)" != "$command_path" ]; then
        export_path='export PATH="$HOME/.local/bin:$PATH"'
        case "$platform:${SHELL-}" in
            *:*/zsh) profile='~/.zshrc' ;;
            Darwin*:*/bash) profile='~/.bash_profile' ;;
            *:*/bash) profile='~/.bashrc' ;;
            *:*/fish) profile='~/.config/fish/config.fish'; export_path='fish_add_path "$HOME/.local/bin"' ;;
            *) profile='~/.profile' ;;
        esac
        printf 'Run this now and add it to %s for new terminals.\n%s\n' "$profile" "$export_path"
    fi
    printf 'Try vela --version\n'
}

# A truncated download must never run a partial installation.
main
