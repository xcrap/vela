#!/bin/sh
# Build the same opt-in stage as the Darwin launcher on native GNU/Linux.
set -eu
root=$1
seed=$root/.build/vela-linux
compiler=$root/packages/vela
stage=$(mktemp -d "$root/.build/bootstrap.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
# Changes made during compilation must invalidate the next invocation.
touch "$stage/started"
python3 -B "$compiler/bootstrap/rebuild.py" "$seed" "$stage"
build=$root/.build
. "$compiler/bootstrap/install.sh"
install_stages "$stage"
