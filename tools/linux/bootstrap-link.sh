#!/bin/sh
# Bootstrap the assembler once, then use that assembler to produce two
# identical generations. All compiler and linker outputs are private until
# both rebuilds succeed. VELA_LINKER can supply an earlier verified copy.
set -eu
root=$1
driver=$2
build=$root/.build
source=$root/packages/vela/native/main.vel
stage=$(mktemp -d "$build/link.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
ln "$driver" "$stage/compiler"
"$stage/compiler" build "$source" --no-foreign -o "$stage/seed"
VELA_LINKER="$stage/seed" "$stage/compiler" build "$source" --no-foreign -o "$stage/one"
VELA_LINKER="$stage/one" "$stage/compiler" build "$source" --no-foreign -o "$stage/two"
cmp "$stage/one" "$stage/two"
mv "$stage/two" "$build/vela-link"
echo "Verified two identical Vela linker rebuilds at $build/vela-link"
