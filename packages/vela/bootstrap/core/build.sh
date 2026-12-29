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
    compiler=$1
    source_path=$2
    output=$3
    shift 3
    run_arm "$compiler" "$source_path" "$@" >"$output.s"
    run_arm "$link" "$output.s" -o "$output" --kernel "$here/kernel.s"
    chmod 700 "$output"
}
# Stage siblings for the full compiler's project loader. The standalone
# compiler receives exactly the same files in an explicit order.
front="scanner declarations types syntax literals tree position"
build_compiler() {
    set -- "$1" "$here/compiler.vel" "$2"
    for module in $front; do set -- "$@" "$here/../$module.vel"; done
    compile_source "$@"
}
case "$*" in
    seed)
        cp "$here/compiler.vel" "$stage/"
        for module in $front; do cp "$here/../$module.vel" "$stage/"; done
        "$bin/vela-linux" check "$stage/compiler.vel" --json
        VELA_LINKER="$link" "$bin/vela-linux" build "$stage/compiler.vel" --no-foreign -o "$stage/start" ;;
    rebuild)
        ln "$core" "$stage/start" ;;
    *)
        if [ "$#" -lt 3 ] || [ "$2" != "-o" ] || [ -z "$3" ]; then
            echo "usage: build.sh seed | rebuild | FILE.vel -o NEW_EXE [MODULE.vel ...]" >&2
            exit 1
        fi
        case "$3" in
            *.vel|*.s|-*) echo "expected a new executable path" >&2; exit 1 ;;
        esac
        input=$1
        dest=$3
        shift 3
        compile_source "$core" "$input" "$stage/program" "$@"
        # Link only to a new name. Never truncate a source or a running tool.
        ln -T "$stage/program" "$dest"
        exit 0 ;;
esac
# A previous compiler can use a different code generator. Compile the
# updated implementation once before checking its own fixed point.
build_compiler "$stage/start" "$stage/updated"
build_compiler "$stage/updated" "$stage/one"
build_compiler "$stage/one" "$stage/two"
build_compiler "$stage/two" "$stage/three"
cmp "$stage/one.s" "$stage/two.s"
cmp "$stage/two.s" "$stage/three.s"
cmp "$stage/one" "$stage/two"
cmp "$stage/two" "$stage/three"
mv "$stage/three" "$core"
echo "Verified three identical generations of $core"
