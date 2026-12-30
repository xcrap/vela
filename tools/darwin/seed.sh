#!/bin/sh
# Reproduce the two frozen listings with a native Vela compiler on Linux.
set -eu
[ "$#" = 1 ] || { [ "$#" = 2 ] && [ "$2" = --write ]; } ||
    { echo "usage: sh tools/darwin/seed.sh PATH_TO_VELA_CORE [--write]" >&2; exit 1; }
case "$1" in /*) compiler=$1 ;; *) compiler=$PWD/$1 ;; esac
root=$(CDPATH= cd -P -- "$(dirname -- "$0")/../.." && pwd -P)
boot=$root/packages/vela/bootstrap
seed=$boot/seed/darwin-arm64
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$root"
./vela build tools/darwin/main.vel -o "$work/driver"
"$work/driver" render "$root" linker scalar > "$work/runtime.s"
"$work/driver" sources core > "$work/sources"
(
    cd "$boot"
    set --
    while IFS= read -r source; do set -- "$@" "$source"; done < "$work/sources"
    "$compiler" --darwin "$@" > "$work/vela-core.s"
)
if [ "${2-}" = --write ]; then
    for name in vela-core runtime; do
        gzip -n -9 -c "$work/$name.s" > "$work/$name.s.gz"
    done
    (cd "$work" && sha256sum vela-core.s.gz runtime.s.gz > SHA256SUMS)
    cp "$work/vela-core.s.gz" "$work/runtime.s.gz" "$work/SHA256SUMS" "$seed/"
fi
cd "$seed"
sha256sum vela-core.s.gz runtime.s.gz > "$work/check"
cmp "$work/check" SHA256SUMS
for name in vela-core runtime; do
    gzip -dc "$name.s.gz" > "$work/pinned.s"
    cmp "$work/pinned.s" "$work/$name.s"
done
echo "Darwin compiler and runtime assembly reproduced"
