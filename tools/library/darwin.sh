#!/bin/sh
# Build a static C library from a checked list of integer exports. Pin the
# compiler and the Apple assembly driver from a single bootstrap generation.
set -eu
export LC_ALL=C
root=$1
input=$2
work=$3
darwin=$root/tools/darwin
stage=$(mktemp -d "$root/.build/darwin-library.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
sh "$darwin/bootstrap.sh" pin "$stage" "" no asm
"$stage/vela-bundle" --inspect "$root" "$input" > "$stage/program.vel"
"$stage/vela-core" --darwin --inspect "$stage/program.vel" > "$stage/raw.s"
"$stage/vela-optimize" "$stage/raw.s" > "$stage/program.s"

mode=scalar
if [ -f "$darwin/utf8.s" ]; then mode=vector; fi
"$stage/vela-darwin" render "$root" library "$mode" > "$stage/library.s"
"$stage/vela-darwin" program "$stage/program.s" "$mode" >> "$stage/library.s"
cat "$darwin/bench_entry.s" >> "$stage/library.s"

# Integer arguments already occupy x0..x5. The shared entry macros save
# Darwin's callee-saved registers and delimit the collector's stack roots.
: > "$stage/public"
while IFS=: read -r name args; do
    case "$name" in
        ''|[0-9]*|*[!A-Za-z_0-9]*) echo "vela: invalid Darwin export" >&2; exit 1 ;;
    esac
    printf '_vela_%s\n' "$name" >> "$stage/public"
    cat >> "$stage/library.s" <<EOF
.text
.p2align 2
.globl _vela_$name
_vela_$name:
    vela_enter
    bl user_9600_$name
    vela_leave
EOF
done < "$work/exports"
test -s "$stage/public"

printf '.set VELA_HOSTED, 1\n' > "$stage/abi.s"
cat "$darwin/abi.s" >> "$stage/abi.s"
/usr/bin/as -arch arm64 -o "$stage/library.o" "$stage/library.s"
/usr/bin/as -arch arm64 -o "$stage/abi.o" "$stage/abi.s"
# Use a relative list path, even when the checkout contains a comma.
(
    cd "$stage"
    /usr/bin/clang -arch arm64 -r -nostdlib -Wl,-exported_symbols_list,public \
        library.o abi.o -o combined.o
    /usr/bin/nm -gjU combined.o > visible
    sort public > expected
    sort visible > actual
    cmp expected actual
)
/usr/bin/libtool -static -o "$work/library.a" "$stage/combined.o"
