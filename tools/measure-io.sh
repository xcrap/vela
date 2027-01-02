#!/bin/bash
# Prepare the same full comparison for a Mac and for the hosted answer check.
set -euo pipefail
cd "$(dirname "$0")/.."
fail() { echo "$*" >&2; exit 1; }
case "${1:-}" in
    --check) check=1 ;;
    "") check=0 ;;
    *) fail "usage: ./tools/measure-io.sh [--check]" ;;
esac
[[ $# -le 1 ]] || fail "usage: ./tools/measure-io.sh [--check]"
[[ $(uname -sm) == 'Darwin arm64' ]] || fail "This comparison requires Apple Silicon. The Standalone Vela workflow checks answers on macos-26."
if [[ $check == 0 ]]; then
    [[ -z ${CI:-} && -z ${GITHUB_ACTIONS:-} ]] || fail "CI can only run the answer check."
    [[ -z $(git status --porcelain) ]] || fail "The comparison requires a clean checkout."
    # Keep the entire run awake, including dependency setup. Do not take the harness lock here.
    if [[ -z ${IO_AWAKE:-} ]]; then
        export IO_AWAKE=1
        exec caffeinate -i ./tools/measure-io.sh
    fi
fi
export HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_CLEANUP=1
export PATH="$PATH:$HOME/.cargo/bin:/opt/homebrew/bin:/opt/homebrew/opt/lld/bin:/opt/homebrew/opt/lld@22/bin"
command -v brew >/dev/null || fail "I/O rivals require Homebrew on Apple Silicon."
[[ $(brew --prefix) == /opt/homebrew ]] || fail "The benchmark uses Apple Silicon Homebrew in /opt/homebrew."
command -v python3.12 >/dev/null || brew install python@3.12
command -v ld64.lld >/dev/null || brew install lld
command -v rg >/dev/null || brew install ripgrep
command -v cargo >/dev/null && command -v rustc >/dev/null || brew install rust
deflate=/opt/homebrew/opt/libdeflate
[[ -f $deflate/lib/libdeflate.a && -x $deflate/bin/libdeflate-gzip ]] || brew install libdeflate
if [[ $(git submodule status packages/vela-http) == -* ]]; then
    git submodule update --init -- packages/vela-http
fi
[[ $(git submodule status packages/vela-http) == " "* ]] || fail "The HTTP package differs from the pinned revision."

# Use the release and checksum from apple-comparisons.yml. Keep the compiler
# together with its own standard library, outside the user's Blood installation.
tools=$PWD/.build/io-tools
mkdir -p "$tools"
scratch=$(mktemp -d "$tools/tmp.XXXXXXXX")
trap 'rm -rf "$scratch"' EXIT
compiler=$tools/blood-0.0.24
if [[ ! -d $compiler ]]; then
    curl -fsSL --retry 3 https://github.com/anomalyco/blood/releases/download/v0.0.24/blood-0.0.24-macos-arm64.tar.gz -o "$scratch/compiler.tar.gz"
    (cd "$scratch" && echo '092cfc0b1a1b47b59e237d0ccf419a0c39ccc57e2f88b348fea947490574fac7  compiler.tar.gz' | shasum -a 256 --check)
    mkdir "$scratch/release"
    tar -xzf "$scratch/compiler.tar.gz" -C "$scratch/release"
    mv "$scratch/release" "$compiler"
fi
blood=$(find "$compiler" -type f -name blood -print | head -n 1)
[[ -x $blood ]] || fail "Blood is missing from $compiler."
export PATH="$(dirname "$blood"):$PATH"
pin=41b020de0f8213cccfbd1d538d937ca0eb4b9c1a
home=$PWD/.build/homepage-blood
if [[ ! -d $home ]]; then
    curl -fsSL --retry 3 "https://codeload.github.com/anomalyco/blood/tar.gz/$pin" -o "$scratch/source.tar.gz"
    # This script verifies the source archive before extracting or compiling it.
    sh bench/homepage/build_blood.sh "$scratch/source.tar.gz" "$scratch/homepage"
    mv "$scratch/homepage" "$home"
fi
export BLOOD_HOMEPAGE_BIN="$home/bin" VELA_SOURCE_TREE="$home/compiler"
grep -Fxq "$pin" "$home/bin/build.txt" || fail "Unrecognised Blood fixture revision in $home."
for tool in bgrep bawk2 bjq; do
    [[ -x $home/bin/$tool ]] || fail "Missing $home/bin/$tool"
done
[[ -n $(find "$home/compiler" -name '*.blood' -type f -print -quit) ]] || fail "Missing Blood compiler sources."
for project in bench/io/rivals bench/io/programs/*/Cargo.toml; do
    manifest=${project%/Cargo.toml}/Cargo.toml
    cargo fetch --locked --offline --manifest-path "$manifest" 2>/dev/null || cargo fetch --locked --manifest-path "$manifest"
done

export IO_CHECK_SIZES=1
compare=(python3.12 -B bench/io/compare.py)
if [[ $check == 1 ]]; then
    "${compare[@]}" check --scale full --answers-only
else
    python3.12 -B bench/io/test_harness.py Sampling.test_reports_status_memory_and_counters
    out=".build/io-reports/$(git rev-parse HEAD)"
    "${compare[@]}" run --out "$out"
    "${compare[@]}" audit --out "$out"
    echo "Audited report in $out/README.md"
fi
