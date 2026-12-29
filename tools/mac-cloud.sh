#!/bin/sh
# Pair a Mac checkout with a Codex Cloud computer using its public host key.
set -eu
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
        if [ "$#" = 1 ] && [ "$1" != --resend ]; then stop "$usage"; fi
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
codex tcp-tunnel --help >/dev/null 2>&1 ||
    stop 'This needs a signed-in Codex CLI with tcp-tunnel support.'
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
    ProxyCommand codex tcp-tunnel --environment-id %n
CONF
if [ "$#" = 2 ]; then
    printf '%s %s\n' "$target" "$key" > "$tmp/target"
    mv "$tmp/target" "$pair"
    set --
elif [ "$#" = 0 ]; then
    echo "Updating main and its pinned packages…"
    ./tools/update-main.sh
fi
caffeinate -i ./tools/verify-mac.sh --cloud "$target" --ssh-config "$tmp/config" "$@"
