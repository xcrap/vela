#!/bin/sh
# Run the parser independently of the compiler used to bootstrap it.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../../../.." && pwd)
front=${1:-"$root/.build/vela-front"}
test -x "$front"
tmp=$(mktemp -d "$root/.build/front-test.XXXXXXXX")
trap 'rm -rf "$tmp"' EXIT
run() {
    case $(uname -m) in
        aarch64|arm64) "$front" "$@" ;;
        *) qemu-aarch64 "$front" "$@" ;;
    esac
}
reject() {
    expected=$1
    shift
    if run "$@" >"$tmp/stdout" 2>"$tmp/stderr"; then
        echo "accepted invalid source, expected $expected" >&2
        exit 1
    else
        test "$?" -eq 1
    fi
    if ! grep -Fq "$expected" "$tmp/stderr"; then
        cat "$tmp/stderr" >&2
        exit 1
    fi
}
run --project "$here"/../*.vel "$here"/*.vel
run --project "$root"/packages/vela/native/*.vel
run --project "$root"/examples/islands/*.vel
run --project "$root"/packages/vela-http/pure/*.vel

cat >"$tmp/lib.vel" <<'VEL'
enum Season { Summer, Winter }
struct Entry { name: string, count: u64 }
const defaultCount = 0xff
fn apply(action: fn(u64) -> u64, x: u64) -> u64 { return action(x) }
fn count(x: u64) -> u64 { return x }
VEL
cat >"$tmp/main.vel" <<'VEL'
import lib
fn main() {
    print(lib. // qualifier interrupted by a comment
          apply(lib.count, 1))
}
VEL
run --project "$tmp/main.vel" "$tmp/lib.vel"
run --tree "$tmp/lib.vel" -o "$tmp/first.tree"
run --tree "$tmp/lib.vel" -o "$tmp/second.tree"
cmp "$tmp/first.tree" "$tmp/second.tree"
test "$(dd if="$tmp/first.tree" bs=8 count=1 2>/dev/null)" = "VELATREE"
reject "missing module 'lib'" --project "$tmp/main.vel"
printf 'import lib\nfn main() { lib.count() }\n' >"$tmp/main.vel"
reject "wrong argument count for 'lib.count'" --project "$tmp/main.vel" "$tmp/lib.vel"
printf 'import lib\nfn main() { lib.missing() }\n' >"$tmp/main.vel"
reject "unknown function or constructor 'lib.missing'" --project "$tmp/main.vel" "$tmp/lib.vel"
printf 'import main\n' >"$tmp/lib.vel"
reject 'cyclic import' --project "$tmp/main.vel" "$tmp/lib.vel"
printf 'fn main() { lib.missing() }\n' >"$tmp/main.vel"
reject 'module not imported' "$tmp/main.vel"
printf 'fn main() { print("é") @ }\n' >"$tmp/main.vel"
reject 'main.vel:1:24 invalid token' "$tmp/main.vel"
printf 'fn main() { print(1 }\n' >"$tmp/main.vel"
reject "main.vel:1:21 expected ')'" "$tmp/main.vel"
printf 'const bad = 1 2\n' >"$tmp/main.vel"
reject 'unexpected text after constant' "$tmp/main.vel"
printf 'fn main() { x = 0xff_ }\n' >"$tmp/main.vel"
reject 'malformed literal' --tree "$tmp/main.vel" -o "$tmp/invalid.tree"
test ! -e "$tmp/invalid.tree"
printf 'fn main() {}\nimport lib\n' >"$tmp/main.vel"
reject 'put imports before declarations' "$tmp/main.vel"
printf 'fn a(x: u64, x: u64) {}\n' >"$tmp/main.vel"
reject 'duplicate member or parameter' "$tmp/main.vel"
printf 'fn a(cb: fn(u64) -> u64) { print(cb()) }\n' >"$tmp/main.vel"
reject 'incorrect callback arity' --project "$tmp/main.vel"
echo "Standalone Vela parser checks passed"
