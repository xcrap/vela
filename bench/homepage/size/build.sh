#!/bin/sh
# Usage from the Vela checkout: sh bench/homepage/size/build.sh ARCHIVE NEW_DIRECTORY
set -eu
test "$#" = 2 || { echo "expected Blood archive and new directory" >&2; exit 2; }
pin=41b020de0f8213cccfbd1d538d937ca0eb4b9c1a
digest=8e19020cbab9370e42d8beb592cdd8453f30293e68ab4d5a31d6443ec38274bd
test "$(shasum -a 256 < "$1" | cut -d ' ' -f 1)" = "$digest" || {
    echo "Expected the Blood $pin codeload archive" >&2; exit 1;
}
blood --version | grep '^blood 0\.0\.24 '
: "${BINARYEN_BIN:?Set BINARYEN_BIN to the Binaryen 132 bin directory}"
export BINARYEN_BIN
"$BINARYEN_BIN/wasm-opt" --version | grep -w 132
mkdir "$2"
root=$(cd "$2" && pwd)
base=$PWD/bench/homepage/size
mkdir -p "$root/src" "$root/out" "$root/host/src" "$root/home"
tar -xzf "$1" --strip-components=1 -C "$root/src" \
    "blood-$pin/pkg/csv/" "blood-$pin/pkg/regex/" "blood-$pin/bench/wasm/"
git -C "$root/src" init --quiet
echo 'Workspace { members: ["pkg/regex","pkg/csv","bench/wasm/blood"] }' > "$root/src/workspace.blood"
target=wasm32-unknown-unknown
./vela build "$base/kernels.vel" --target "$target" -o "$root/scalar.wasm"
(
    cd "$root/src"
    export HOME="$root/home" BLOOD_DB="$root/home/store" XDG_CACHE_HOME="$root/home/cache"
    blood build bench.wasm.root --release --opt 3 --cdylib --target "$target" -o "$root/out/blood-speed.wasm"
    blood build bench.wasm.root --release --opt z --cdylib --target "$target" -o "$root/out/blood-size.wasm"
)
dir="$root/src/bench/wasm"
cp "$dir/rust/Cargo.toml" "$dir/rust/Cargo.lock" "$root/host/"
cp "$base/adapter.rs" "$root/host/src/lib.rs"
sed -n '/^const NEEDLES:/,/^];/p' "$dir/rust/src/lib.rs" >> "$root/host/src/lib.rs"
RUSTFLAGS="-C target-feature=+simd128 -C link-arg=--stack-first -C link-arg=-zstack-size=1048576"
if test -n "${WASM_SYSROOT:-}"; then RUSTFLAGS="--sysroot=$WASM_SYSROOT $RUSTFLAGS"; fi
export RUSTFLAGS
build_cargo() (
    cd "$1"
    for pair in 3:speed z:size; do
        CARGO_PROFILE_RELEASE_OPT_LEVEL=${pair%:*} cargo build --locked --release --target "$target"
        cp "target/$target/release/bench_wasm_rust.wasm" "$root/out/$2-${pair#*:}.wasm"
    done
)
build_cargo "$dir/rust" rust
build_cargo "$root/host" host
python3 -B "$base/link.py" "$root"
sed '/^function main() {/,$d' "$dir/run.mjs" > "$dir/check.mjs"
cat "$base/verify.mjs" >> "$dir/check.mjs"
node "$dir/check.mjs" "$root/out"
