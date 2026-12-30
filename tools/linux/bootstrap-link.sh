#!/bin/sh
# First use the self-hosted linker, then use the generated linker twice.
# Only an explicitly selected legacy build supplies a detached driver.
set -eu
root=$1
build=$root/.build
mkdir -p "$build"
source=$root/packages/vela/native/main.vel
stage=$(mktemp -d "$build/link.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
compiler=$root/vela
if [ "$#" = 2 ]; then
    ln "$2" "$stage/compiler"
    compiler=$stage/compiler
fi
"$compiler" build "$source" --no-foreign -o "$stage/seed"
VELA_LINKER="$stage/seed" "$compiler" build "$source" --no-foreign -o "$stage/one"
VELA_LINKER="$stage/one" "$compiler" build "$source" --no-foreign -o "$stage/two"
cmp "$stage/one" "$stage/two"
mv "$stage/two" "$build/vela-link"
echo "Verified two identical Vela linker rebuilds at $build/vela-link"
