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
python3 -B "$compiler/bootstrap/modules.py" "$seed" "$stage/front"
set --
for object in "$stage/front/"*.o; do
    set -- -C "link-arg=$object" "$@"
done
rustc --edition 2021 -O --cfg vela_bootstrap "$@" -C link-arg=-Wl,-z,noexecstack \
    "$compiler/src/main.rs" -o "$stage/driver"
python3 -B "$compiler/bootstrap/check.py" "$seed" "$stage/driver" "$stage/front"
touch -r "$stage/started" "$stage/driver"
mv -f "$stage/driver" "$root/.build/vela-bootstrap"
echo "Built .build/vela-bootstrap with Vela compiler modules"
