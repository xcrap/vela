#!/bin/sh
# The default bootstrap starts from verified Vela executables. The optional
# seed command uses the independent reference compiler for comparison.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../../../.." && pwd)
native=$root/packages/vela/native
bin=$root/.build
core=$bin/vela-core
link=$bin/vela-core-link
mkdir -p "$bin"
case "$*" in
    rebuild|snapshot|seed|refresh)
        exec 9>"$bin/vela-core.lock"
        flock 9 ;;
esac
# Readers share the lock only while pinning their tools. Check freshness
# again after obtaining it, since another process may have just rebuilt.
if [ "$*" = refresh ]; then
    fresh=yes
    for tool in "$core" "$link" "$bin/vela-bundle" "$bin/vela-core.ready"; do
        if [ ! -f "$tool" ]; then fresh=no; fi
    done
    for input in "$here"/*.vel "$here"/*.s "$here/build.sh" "$here"/../*.vel "$native"/*.vel; do
        if [ "$input" -nt "$bin/vela-core.ready" ]; then fresh=no; break; fi
    done
    if [ "$fresh" = yes ]; then exit 0; fi
    set -- rebuild
fi
stage=$(mktemp -d "$bin/core.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
touch "$stage/started"
arch=$(uname -m)
for profile in program linker compiler; do
    cat "$here/$profile.s" "$here/kernel.s" "$here/collections.s" "$here/io.s" \
        "$here/values.s" "$here/checks.s" >"$stage/$profile-runtime.s"
    if [ "$profile" != program ]; then
        printf '\n.bss\n.p2align 3\n.Kblobs:\n.Kblobs_end:\n' >>"$stage/$profile-runtime.s"
        cat "$here/arena.s" >>"$stage/$profile-runtime.s"
    fi
done
run_arm() {
    case "$arch" in
        aarch64|arm64) "$@" ;;
        # These are static executables. A cross libc prefix can redirect
        # absolute paths used by the output directory walk.
        *) qemu-aarch64 -L / "$@" ;;
    esac
}
compile_source() {
    compiler=$1
    source_path=$2
    output=$3
    profile=$4
    shift 4
    run_arm "$compiler" "$source_path" "$@" >"$output.s"
    run_arm "$link" "$output.s" -o "$output" --kernel "$stage/$profile-runtime.s"
    chmod 700 "$output"
}
# The regular compiler uses sibling files. The standalone compiler
# receives the same files in an explicit order.
front="scanner declarations types syntax literals tree position"
build_compiler() {
    set -- "$1" "$here/compiler.vel" "$2" compiler
    for module in $front; do set -- "$@" "$here/../$module.vel"; done
    compile_source "$@" "$here/linux.vel" "$here/decimal.vel"
}
build_linker() {
    set -- "$1" "$native/main.vel" "$2" linker
    for module in elf layout encode expand a64args a64mem a64simd; do
        set -- "$@" "$native/$module.vel"
    done
    compile_source "$@"
}
case "$*" in
    seed)
        link=$bin/vela-link
        test -x "$link" || { echo "Run ./vela bootstrap-link first." >&2; exit 1; }
        cp "$here/compiler.vel" "$here/linux.vel" "$here/decimal.vel" "$stage/"
        for module in $front; do cp "$here/../$module.vel" "$stage/"; done
        "$bin/vela-linux" check "$stage/compiler.vel" --json
        VELA_LINKER="$link" "$bin/vela-linux" build "$stage/compiler.vel" --no-foreign -o "$stage/start" ;;
    rebuild|snapshot)
        if [ "$1" = rebuild ] && [ -x "$core" ] && [ -x "$link" ]; then
            ln "$core" "$stage/start"
            ln "$link" "$stage/start-link"
        else
            # Copy into the private staging directory before verifying.
            # Nothing from an unverified snapshot is executed.
            seed="$here/../seed/linux-arm64"
            cp "$seed/vela-core" "$seed/vela-core-link" "$stage/"
            (cd "$stage" && sha256sum --status -c "$seed/SHA256SUMS")
            mv "$stage/vela-core" "$stage/start"
            mv "$stage/vela-core-link" "$stage/start-link"
            chmod 700 "$stage/start" "$stage/start-link"
        fi
        link=$stage/start-link ;;
    *)
        if [ "$#" -lt 3 ] || [ "$2" != "-o" ] || [ -z "$3" ]; then
            echo "usage: build.sh rebuild | snapshot | seed | FILE.vel -o NEW_EXE [MODULE.vel ...]" >&2
            exit 1
        fi
        case "$3" in
            *.vel|*.s|-*) echo "expected a new executable path" >&2; exit 1 ;;
        esac
        input=$1
        dest=$3
        shift 3
        compile_source "$core" "$input" "$stage/program" program "$@"
        # Link only to a new name. Never truncate a source or a running tool.
        ln -T "$stage/program" "$dest"
        exit 0 ;;
esac
# A previous compiler can use a different code generator. Compile the
# updated pair once before checking its fixed point. Each generation
# builds the next compiler AND linker from their actual Vela sources.
previous=$stage/start
for generation in updated one two three; do
    build_compiler "$previous" "$stage/$generation"
    build_linker "$previous" "$stage/$generation-link"
    # The pinned seed predates recoverable source reads in the loader.
    # Only the compiler and linker are used to start the next generation.
    if [ "$generation" != updated ]; then
        compile_source "$previous" "$here/bundle.vel" "$stage/$generation-bundle" compiler
    fi
    previous=$stage/$generation
    link=$stage/$generation-link
done
for suffix in "" ".s" "-link" "-link.s" "-bundle" "-bundle.s"; do
    cmp "$stage/one$suffix" "$stage/two$suffix"
    cmp "$stage/two$suffix" "$stage/three$suffix"
done
mv "$stage/three-bundle" "$bin/vela-bundle"
mv "$stage/three-link" "$bin/vela-core-link"
mv "$stage/three" "$core"
mv "$stage/started" "$bin/vela-core.ready"
echo "Verified three identical generations of vela-core, vela-bundle and vela-core-link" >&2
