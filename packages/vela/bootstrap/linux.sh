#!/bin/sh
# Build the same opt-in stage as the Darwin launcher on native GNU/Linux.
set -eu
root=$1
seed=$root/.build/vela-linux
compiler=$root/packages/vela
stage=$(mktemp -d "$root/.build/bootstrap.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
"$seed" asm "$compiler/bootstrap/scanner.vel" -o "$stage/scanner.s"
# ELF user functions have the vx_user. namespace. Bridge only the two
# scanner entry points consumed by the Rust lexer.
sed 's/vx_user\.vela_scan_word/vela_scan_word/g; s/vx_user\.vela_scan_trivia/vela_scan_trivia/g' \
    "$stage/scanner.s" > "$stage/scan.s"
cc -c "$stage/scan.s" -o "$stage/scan.o"
rustc --edition 2021 -O -C "link-arg=$stage/scan.o" -C link-arg=-Wl,-z,noexecstack \
    "$compiler/src/main.rs" -o "$stage/driver"
python3 "$compiler/bootstrap/check.py" "$seed" "$stage/driver"
mv -f "$stage/driver" "$root/.build/vela-bootstrap"
echo "Built .build/vela-bootstrap with Vela scanner"
