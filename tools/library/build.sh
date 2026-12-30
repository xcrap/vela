#!/bin/sh
# Build the host archive, its checked C declarations and any link script in
# a private directory on the destination filesystem. Never replace an input.
set -eu
set -f
export LC_ALL=C VELA_DRIVER=self-hosted
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
core=$root/packages/vela/bootstrap/core

fail() { printf 'vela library: %s\n' "$*" >&2; exit 1; }
usage() { fail "usage: ./vela library FILE --export NAME [--export NAME ...] -o LIB.a"; }
[ "$#" -ge 5 ] || usage
case "$1" in */*) dir=${1%/*}/ ;; *) dir=. ;; esac
directory=$(CDPATH= cd -P -- "$dir" && printf '%s/' "${PWD%/}")
input=$directory${1##*/}
shift
output=
names=
while [ "$#" -ge 2 ]; do
    case "$1" in
        --export)
            case "$2" in
                ''|[0-9]*|*[!A-Za-z0-9_]*) fail "expected an export identifier" ;;
            esac
            names="$names $2" ;;
        -o)
            [ -z "$output" ] && [ -n "$2" ] || usage
            case "$2" in /*) output=$2 ;; *) output=$PWD/$2 ;; esac ;;
        *) usage ;;
    esac
    shift 2
done
[ "$#" = 0 ] && [ -n "$names" ] || usage
case "${output##*/}" in ?*.a) base=${output%.a} ;; *) usage ;; esac
platform=$(uname -sm)
case "$platform" in
    "Linux x86_64") files='a h ld' ;;
    "Darwin arm64") files='a h' ;;
    *) fail "supported hosts are Linux x86-64 and Apple Silicon macOS" ;;
esac
for ext in $files; do
    if [ -e "$base.$ext" ] || [ -L "$base.$ext" ]; then
        fail "output already exists: $base.$ext"
    fi
done
work=$(mktemp -d "${output%/*}/.vela-lib.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
trap 'exit 1' HUP INT TERM

# Only identifier words are split. Never evaluate text from the source,
# the generated header or the map as a shell expression.
set -- $names
if ! sh "$core/hosted.sh" map "$input" --json > "$work/map.json"; then
    cat "$work/map.json" >&2
    fail "cannot inspect library source"
fi
sh "$core/hosted.sh" run "$root/tools/library/exports.vel" -- "$work/map.json" "$work/entries.s" "$@" > "$work/library.h"
sed -n 's|^// export \([A-Za-z_][A-Za-z0-9_]*:[c]\{0,1\}u*\)$|\1|p' "$work/library.h" > "$work/exports"
[ "$(wc -l < "$work/exports")" -eq "$#" ] || fail "header does not match the requested exports"
if [ "$platform" = "Linux x86_64" ]; then
    set -- $(cat "$work/exports")
    sh "$core/hosted.sh" native-object "$input" "$work/native.o" --library "$work/entries.s" "$@"
    sed 's/^\([^:]*\):.*/vx_user.\1 vela_\1/' "$work/exports" > "$work/names"
    objcopy --redefine-syms="$work/names" "$work/native.o" "$work/library.o"
    ar rcs "$work/library.a" "$work/library.o"
    mv "$work/native.o.ld" "$work/library.ld"
else
    sh "$root/tools/library/darwin.sh" "$root" "$input" "$work"
fi

for ext in $files; do
    ln "$work/library.$ext" "$base.$ext"
    printf '%s\n' "$base.$ext"
done
