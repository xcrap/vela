#!/bin/sh
# Exercise the launcher before any of the Python test harnesses have built tools.
set -eu
cd "$(dirname "$0")/../.."
work=$(mktemp -d "${TMPDIR:-/tmp}/vela.XXXXXXXX")
trap 'rm -rf "$work"' EXIT
unset VELA_DRIVER VELA_STAGE VELA_LINKER VELA_INCREMENTAL
mkdir "$work/bin"
for name in python python3; do
    cat > "$work/bin/$name" <<'BLOCK'
#!/bin/sh
echo "Unexpected invocation of $0 $*" | tee -a "$VELA_INVOCATIONS" >&2
exit 127
BLOCK
    chmod +x "$work/bin/$name"
done
export VELA_INVOCATIONS="$work/invocations"
export PATH="$work/bin:/usr/bin:/bin:/usr/sbin:/sbin"

expect() {
    expected=$1
    shift
    actual=$("$@")
    if [ "$actual" != "$expected" ]; then
        printf 'Unexpected output of %s\n%s\n' "$*" "$actual" >&2
        exit 1
    fi
}

# The documented first use must work from a clean checkout. On the next
# invocation the installed compiler should be reused, even for a new input.
expect 'Hello, Vela!' ./vela run examples/hello.vel
if [ "$(uname -s)" = Darwin ]; then
    compiler=.build/darwin-arm64/vela-core
    inode=$(stat -f %i "$compiler")
fi
exe="$work/my program"
./vela build examples/bytes.vel -o "$exe"
expect 2 "$exe" "Vela 64"
expect 3 ./vela run examples/bytes.vel -- "Vela 123"
if [ "$(uname -s)" = Darwin ]; then
    test "$inode" = "$(stat -f %i "$compiler")"
    sql="$work/quoted value.vel"
    printf '%s\n' 'import sqlite' 'fn main() { print(sqlite.query(":memory:", "select ? as v", arg(1))?) }' > "$sql"
    expect '[{"v":"Pico"}]' ./vela run "$sql" -- Pico
fi

entry=examples/islands/main.vel
islands='Pico rises to 2351 m
Distinct bytes: 14'
expect "$islands" ./vela run "$entry"
./vela check "$entry" --json > "$work/check"
grep -q '"ok":true' "$work/check"
./vela asm "$entry" -o "$work/islands.s"
grep -q '^vc_main:' "$work/islands.s"
./vela explain "$entry" --json > "$work/explain"
grep -q '"static":true' "$work/explain"
./vela build examples/wasm/math.vel --target wasm32-unknown-unknown -o "$work/math.wasm"
printf '\000asm' > "$work/header"
head -c 4 "$work/math.wasm" | cmp - "$work/header"

# Exercise forced reproduction and the on-demand reference recovery tool.
VELA_DRIVER=reference ./vela bootstrap
VELA_STAGE=2 expect "$islands" ./vela run "$entry"
printf 'fn main() { print(missing) }\n' > "$work/bad.vel"
if VELA_DRIVER=reference ./vela check "$work/bad.vel" --json > "$work/error"; then
    echo "Expected the invalid program to fail" >&2
    exit 1
fi
grep -q '"diagnostics":' "$work/error"
grep -q '"code":"unknown_name"' "$work/error"
# Check even invocations whose failure a caller might have ignored.
# An edit to one function must not invalidate an unchanged caller.
sample="$work/one edit.vel"
printf 'fn n() -> u64 { return 1 }\nfn main() { print(n()) }\n' >"$sample"
./vela check "$sample" --json >"$work/first"
printf 'fn n() -> u64 { return 12000 }\nfn main() { print(n()) }\n' >"$sample"
VELA_INCREMENTAL=trace ./vela check "$sample" --json >"$work/next" 2>"$work/trace"
grep -Eq '^bodies checked 1 reused [1-9][0-9]*$' "$work/trace"
cmp "$work/first" "$work/next"
test ! -e "$VELA_INVOCATIONS"
echo "Compiler bootstrap, cached builds, diagnostics and WebAssembly passed without Python"
