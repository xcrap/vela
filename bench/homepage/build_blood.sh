#!/bin/sh
# Build unmodified CLI sources from a local, pinned Blood archive.
set -eu
if [ "$#" != 2 ]; then
    echo "usage: sh bench/homepage/build_blood.sh ARCHIVE NEW_DIRECTORY" >&2
    exit 2
fi
export PATH="$PATH:$HOME/Library/Developer/Blood/bin:/opt/homebrew/opt/lld@22/bin"
pin=41b020de0f8213cccfbd1d538d937ca0eb4b9c1a
digest=8e19020cbab9370e42d8beb592cdd8453f30293e68ab4d5a31d6443ec38274bd
actual=$(shasum -a 256 < "$1" | cut -d ' ' -f 1)
if [ "$actual" != "$digest" ]; then
    echo "Expected the Blood $pin codeload archive, SHA-256 $digest" >&2
    exit 1
fi
compiler=$(blood --version)
case "$compiler" in
    "blood 0.0.24 "*) ;;
    *) echo "Expected Blood 0.0.24, found $compiler" >&2; exit 1 ;;
esac
mkdir "$2"
work=$(cd "$2" && pwd)
mkdir "$work/bin" "$work/src" "$work/home"
tar -xzf "$1" --strip-components=2 -C "$work/src" \
    "blood-$pin/apps/bjq/" "blood-$pin/apps/bawk2/" "blood-$pin/apps/bgrep/" \
    "blood-$pin/pkg/regex/" "blood-$pin/pkg/walk/"
tar -xzf "$1" --strip-components=1 -C "$work" "blood-$pin/compiler/"
# Blood requires its store to be outside the source checkout.
git -C "$work/src" init --quiet
cd "$work/src"
echo 'Workspace { members: ["regex","walk","bgrep","bawk2","bjq"] }' > workspace.blood
export HOME="$work/home" BLOOD_DB="$work/home/store" XDG_CACHE_HOME="$work/home/cache" BLOOD_CPU=native
for tool in bjq bawk2 bgrep; do
    blood build "$tool.main" --release --opt 3 -o "$work/bin/$tool"
done
printf '%s\n' "$compiler" "$pin" "BLOOD_CPU=native blood build --release --opt 3" > "$work/bin/build.txt"
