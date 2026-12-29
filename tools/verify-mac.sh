#!/bin/sh
# Run from a native Apple Silicon checkout. Keep all raw reports in .build.
set -eu
cd "$(dirname "$0")/.."
if [ "$(uname -sm)" != 'Darwin arm64' ]; then
    echo 'This verification requires native Apple Silicon macOS.' >&2
    exit 1
fi
export PATH="$PATH:$HOME/.cargo/bin:$HOME/Library/Developer/Blood/bin:/opt/homebrew/opt/lld@22/bin"
exec python3 -B bench/verify_mac.py "$@"
