#!/bin/sh
# Build a static C library from a checked list of exports. Pin the
# compiler and the Apple assembly driver from a single bootstrap generation.
set -eu
export LC_ALL=C
export MACOSX_DEPLOYMENT_TARGET=${MACOSX_DEPLOYMENT_TARGET:-11.0}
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
(
    set --
    for file in "$darwin"/native/*.s "$root"/packages/vela-json/src/arm64/*.s; do
        if [ -f "$file" ]; then set -- "$@" "$file"; fi
    done
    "$stage/vela-darwin" program "$stage/program.s" "$mode" "$@"
) >> "$stage/library.s"
cat "$work/entries.s" "$darwin/bench_entry.s" >> "$stage/library.s"
cat >> "$stage/library.s" <<'ASM'
// os_unfair_lock is a zero-initialized, nonrecursive 32-bit Darwin lock.
// Acquire it before vela_enter changes .Kargs. The C caller's argument
// registers remain intact across the call to libSystem.
.zerofill __DATA,__bss,LlibraryLock,4,2
.text
.p2align 2
LlibraryEnter:
    stp x29, x30, [sp, #-80]!
    mov x29, sp
    stp x0, x1, [sp, #16]
    stp x2, x3, [sp, #32]
    stp x4, x5, [sp, #48]
    str x9, [sp, #64]
    adrp x0, LlibraryLock@PAGE
    add x0, x0, LlibraryLock@PAGEOFF
    bl _os_unfair_lock_lock
    ldp x0, x1, [sp, #16]
    ldp x2, x3, [sp, #32]
    ldp x4, x5, [sp, #48]
    ldr x16, [sp, #64]
    ldp x29, x30, [sp], #80
    vela_enter
    blr x16
    mov x19, x0
    adrp x0, LlibraryLock@PAGE
    add x0, x0, LlibraryLock@PAGEOFF
    bl _os_unfair_lock_unlock
    mov x0, x19
    vela_leave
ASM

: > "$stage/public"
while IFS=: read -r name args; do
    case "$name" in
        ''|[0-9]*|*[!A-Za-z_0-9]*) echo "vela: invalid Darwin export" >&2; exit 1 ;;
    esac
    printf '_vela_%s\n' "$name" >> "$stage/public"
    case "$args" in
        c*) target=vx_export_$name ;;
        *) target=user_9600_$name ;;
    esac
    cat >> "$stage/library.s" <<EOF
.text
.p2align 2
.globl _vela_$name
_vela_$name:
    adrp x9, ${target}@PAGE
    add x9, x9, ${target}@PAGEOFF
    b LlibraryEnter
EOF
done < "$work/exports"
test -s "$stage/public"

printf '.set VELA_HOSTED, 1\n' > "$stage/abi.s"
cat "$darwin/abi.s" >> "$stage/abi.s"
/usr/bin/clang -c -arch arm64 -o "$stage/library.o" "$stage/library.s"
/usr/bin/clang -c -arch arm64 -o "$stage/abi.o" "$stage/abi.s"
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
