#!/bin/sh
# Build the standalone parser with a prepared Linux compiler and Vela linker.
# Stage siblings privately: the legacy bootstrap treats every bootstrap/*.vel
# as a translation unit for its host and must not pick up a second main.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../../../.." && pwd)
driver=${1:-"$root/.build/vela-linux"}
out=${2:-"$root/.build/vela-front"}
case "$driver" in
    /*) ;;
    *) driver="$PWD/$driver" ;;
esac
: "${VELA_LINKER:?set VELA_LINKER to the absolute path of a verified Vela linker}"
stage=$(mktemp -d "$root/.build/front.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
for module in scanner declarations types syntax literals tree names position; do
    cp "$here/../$module.vel" "$stage/"
done
cp "$here/main.vel" "$here/check.vel" "$here/flat.vel" "$stage/"
(
    cd "$stage"
    "$driver" build main.vel --no-foreign -o vela-front
)
mv "$stage/vela-front" "$out"
