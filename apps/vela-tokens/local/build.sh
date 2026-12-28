#!/bin/sh
# Build the Vela entry point and its POSIX terminal and file adapters.
set -eu
app=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
root=$(CDPATH= cd -- "$app/../.." && pwd)
driver=${1:-"$root/vela"}
output=${2:-"$root/.build/vela-tokens"}
mkdir -p "$(dirname "$output")"
stage=$(mktemp -d "$(dirname "$output")/token-build.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
case "$driver" in /*) ;; *) driver=$(pwd)/$driver ;; esac
(cd "$app" && "$driver" asm interactive.vel) > "$stage/report.s"
/usr/bin/clang -O3 -arch arm64 -I "$root/packages/vela/src" "$stage/report.s" \
    "$app/local/tty.c" "$app/local/reader.c" "$app/local/cache.c" -lsqlite3 -o "$stage/vela-tokens"
mv -f "$stage/vela-tokens" "$output"
