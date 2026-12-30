#!/bin/sh
# Pair a Mac checkout with a Codex Cloud computer using its public host key.
set -eu
archive=
if [ "${1-}" = --send-zip ]; then
    test "$#" = 2 && test -f "$2" || { echo 'Usage: ./tools/mac-cloud.sh --send-zip FILE.zip' >&2; exit 1; }
    case "$2" in /*) archive=$2 ;; *) archive=$PWD/$2 ;; esac
    set -- --send-zip
fi
cd "$(dirname "$0")/.."
stop() { echo "$*" >&2; exit 1; }
test "$(uname -sm)" = 'Darwin arm64' || stop 'Use a native Apple Silicon terminal.'
export PATH="$PATH:/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:/Applications/Codex.app/Contents/Resources"
umask 077
pair=.build/mac-cloud.target
usage='First run: ./tools/mac-cloud.sh ENVIRONMENT_ID ED25519_PUBLIC_KEY_BASE64'
case $# in
    2) target=$1; key=$2 ;;
    0|1)
        case "${1-}" in ''|--resend|--watch|--send-zip) ;; *) stop "$usage" ;; esac
        if [ "${1-}" = --send-zip ] && [ -z "$archive" ]; then stop 'Provide a ZIP to send.'; fi
        test -f "$pair" || stop "$usage"
        read -r target key < "$pair" || stop "$usage" ;;
    *) stop "$usage" ;;
esac
case "$target" in
    *[!A-Za-z0-9_-]*) stop "$usage" ;;
    ccarenv_b64_?*) ;;
    *) stop "$usage" ;;
esac
case "$key" in ''|*[!A-Za-z0-9+/=]*) stop "$usage" ;; esac
# Older clients have tcp-tunnel but accept only an app-issued target.
# Check the actual option before choosing a CLI, including the app bundle.
choose_codex() {
    first=$(command -v codex || true)
    for cli in "$first" "$HOME/Applications/Codex.app/Contents/Resources/codex" \
        /Applications/Codex.app/Contents/Resources/codex \
        /opt/homebrew/bin/codex /usr/local/bin/codex "$HOME/.local/bin/codex"; do
        if [ -x "$cli" ] && "$cli" tcp-tunnel --help 2>/dev/null | grep -q -e '--environment-id'; then
            export VELA_CODEX_CLI="$cli"
            return 0
        fi
    done
    return 1
}
mkdir -p .build
tmp=$(mktemp -d .build/mac-ssh.XXXXXXXX)
trap 'rm -f "$tmp/known_hosts" "$tmp/config" "$tmp/target"; rmdir "$tmp"' EXIT
printf 'vela-cloud ssh-ed25519 %s\n' "$key" > "$tmp/known_hosts"
ssh-keygen -lf "$tmp/known_hosts" -E sha256 || stop 'Invalid Ed25519 public host key.'
# %n preserves the case of the original Codex environment ID.
cat > "$tmp/config" <<CONF
Host *
    User agent
    HostKeyAlias vela-cloud
    UserKnownHostsFile "$PWD/$tmp/known_hosts"
    GlobalKnownHostsFile /dev/null
    StrictHostKeyChecking yes
CONF
if [ "$#" = 2 ]; then
    printf '%s %s\n' "$target" "$key" > "$tmp/target"
    mv "$tmp/target" "$pair"
    set --
elif [ "$#" = 0 ]; then
    echo "Updating main and its pinned packages…"
    ./tools/update-main.sh
fi
if choose_codex; then
    echo '    ProxyCommand "$VELA_CODEX_CLI" tcp-tunnel --environment-id %n' >> "$tmp/config"
else
    # Keep the pinned host key, but let the desktop SSH profile provide the
    # transport. Do not construct a legacy target or handle its credentials.
    target=vela-cloud
    printf '    Include "%s/.ssh/config"\n' "$HOME" >> "$tmp/config"
    if ! ssh -G -F "$tmp/config" "$target" 2>/dev/null | grep -q '^proxycommand '; then
        stop 'No installed Codex CLI supports --environment-id. In the Codex app, open this Cloud environment, choose Set up SSH and create the profile vela-cloud. Then retry the same command.'
    fi
    echo 'Using the Codex desktop SSH profile vela-cloud.'
fi
if [ -n "$archive" ]; then
    python3 -B bench/mac_queue.py --send-zip "$archive" "$target" "$tmp/config"
elif [ "${1-}" = --watch ]; then
    ./tools/verify-mac.sh --cloud "$target" --ssh-config "$tmp/config" --watch
else
    caffeinate -i ./tools/verify-mac.sh --cloud "$target" --ssh-config "$tmp/config" "$@"
fi
