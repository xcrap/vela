#!/bin/sh
# Update a clean working tree to the exact package revisions published on main.
set -eu
cd "$(dirname "$0")/.."
stop() { echo "$*" >&2; exit 1; }
test "$(git symbolic-ref --quiet --short HEAD)" = main ||
    stop 'Switch to main first. See docs/workspace.md.'
changes=$(git status --porcelain --ignore-submodules=none --untracked-files=normal)
test -z "$changes" || stop 'Local changes or package pins differ. Save your work before updating.'
git fetch --no-recurse-submodules origin refs/heads/main
git merge-base --is-ancestor HEAD FETCH_HEAD ||
    stop 'Local commits need review before updating. See git log HEAD...FETCH_HEAD.'
git -c submodule.recurse=false merge --ff-only FETCH_HEAD
git submodule update --init --recursive --checkout
git submodule status --recursive
git log -1 --oneline
