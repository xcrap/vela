#!/bin/sh
# Build the small bootstrap compiler with the prepared seed, or rebuild
# only with installed Vela executables. The latter never calls ./vela.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../../../.." && pwd)
bin=$root/.build
link=$bin/vela-link
core=$bin/vela-core
test -x "$link" || { echo "Run ./vela bootstrap-link first." >&2; exit 1; }
stage=$(mktemp -d "$bin/core.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
arch=$(uname -m)
run_arm() {
    case "$arch" in
        aarch64|arm64) "$@" ;;
        *) qemu-aarch64 "$@" ;;
    esac
}
compile_source() {
    run_arm "$1" "$2" >"$3.s"
    run_arm "$link" "$3.s" -o "$3" --kernel "$here/kernel.s"
    chmod 700 "$3"
}
case "$*" in
    seed)
        VELA_LINKER="$link" "$bin/vela-linux" build "$here/compiler.vel" --no-foreign -o "$stage/start" ;;
    rebuild)
        ln "$core" "$stage/start" ;;
    *)
        if [ "$#" -ne 3 ] || [ "$2" != "-o" ] || [ -z "$3" ]; then
            echo "usage: build.sh seed | rebuild | FILE.vel -o NEW_EXE" >&2
            exit 1
        fi
        case "$3" in
            *.vel|*.s|-*) echo "expected a new executable path" >&2; exit 1 ;;
        esac
        compile_source "$core" "$1" "$stage/program"
        # Link only to a new name. Never truncate a source or a running tool.
        ln -T "$stage/program" "$3"
        exit 0 ;;
esac
compile_source "$stage/start" "$here/compiler.vel" "$stage/one"
compile_source "$stage/one" "$here/compiler.vel" "$stage/two"
compile_source "$stage/two" "$here/compiler.vel" "$stage/three"
cmp "$stage/one.s" "$stage/two.s"
cmp "$stage/two.s" "$stage/three.s"
cmp "$stage/one" "$stage/two"
cmp "$stage/two" "$stage/three"
mv "$stage/three" "$core"
echo "Verified three identical generations of $core"
