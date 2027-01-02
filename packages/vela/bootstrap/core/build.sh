#!/bin/sh
# The default bootstrap starts from verified Vela executables. The optional
# seed command uses the independent reference compiler for comparison.
set -eu
export LC_ALL=C
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../../../.." && pwd)
native=$root/packages/vela/native
bin=$root/.build
arch=$(uname -m)
target=arm64
runner=direct
case "$arch" in aarch64|arm64) ;; *) runner=qemu ;; esac
if [ "${1-}" = --x86-64 ]; then
    [ "$arch" = x86_64 ] || { echo "The x86-64 bootstrap needs a Linux x86-64 host." >&2; exit 1; }
    shift
    target=x86_64
    bin=$bin/x86_64
    runner=direct
fi
core=$bin/vela-core
link=$bin/vela-core-link
mkdir -p "$bin"
case "$*" in
    rebuild|snapshot|seed|refresh|from-arm|reference|refresh-reference|refresh-wasm|refresh-recover|refresh-explain|refresh-free-link)
        exec 9>"$bin/vela-core.lock"
        flock 9 ;;
esac
# Readers share the lock only while pinning their tools. Check freshness
# again after obtaining it, since another process may have just rebuilt.
if [ "$*" = refresh ]; then
    fresh=yes
    for tool in "$core" "$link" "$bin/vela-bundle" "$bin/vela-manifest" "$bin/vela-optimize" "$bin/vela-core.ready"; do
        if [ ! -f "$tool" ]; then fresh=no; fi
    done
    for input in "$here"/*.vel "$here"/*.s "$here/build.sh" "$here"/../*.vel "$native"/*.vel; do
        if [ "$input" -nt "$bin/vela-core.ready" ]; then fresh=no; break; fi
    done
    if [ "$fresh" = yes ]; then exit 0; fi
    set -- rebuild
fi
# Additional Vela tools are built on demand, after the normal core refresh.
# Each has its own freshness marker. A failed stage leaves the installed
# generation alone, and no reader can pin a mix of generations.
extra=
profile_name=compiler
action=$*
case "$*" in
    reference|refresh-reference)
        extra=reference
        set -- "$here/../reference/host.vel" "$here/compiler.vel" "$here"/../*.vel "$here/linux.vel" "$here/decimal.vel" "$here/fingerprint.vel" ;;
    refresh-wasm)
        extra=wasm
        wasm=$here/../wasm
        set -- "$wasm/main.vel" "$wasm/loader.vel" "$wasm/writer.vel" "$wasm/binary.vel"
        for name in scanner declarations types syntax literals tree position; do set -- "$@" "$here/../$name.vel"; done
        set -- "$@" "$here/decimal.vel" ;;
    refresh-explain)
        extra=explain
        profile_name=linker
        set -- "$here/../explain/explain.vel" "$here/../scanner.vel" "$here/diagnostic.vel" ;;
    refresh-free-link)
        extra=free-link
        profile_name=linker
        set -- "$here/freestanding.vel"
        for name in assembler elf layout encode expand a64args a64mem a64simd; do
            set -- "$@" "$native/$name.vel"
        done ;;
    refresh-recover)
        extra=recover
        set -- "$here/../recovery/recover.vel" "$here/../recovery/spelling.vel" ;;
esac
stage=$(mktemp -d "$bin/core.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
touch "$stage/started"
for profile in program linker compiler; do
    cat "$here/$profile.s" "$here/kernel.s" "$here/collections.s" "$here/io.s" \
        "$here/values.s" "$here/checks.s" >"$stage/$profile-runtime.s"
    if [ "$profile" != program ]; then
        printf '\n.bss\n.p2align 3\n.Kblobs:\n.Kblobs_end:\n' >>"$stage/$profile-runtime.s"
        cat "$here/arena.s" >>"$stage/$profile-runtime.s"
    fi
done
run_tool() {
    case "$runner" in
        direct) "$@" ;;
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
    run_tool "$compiler" "$source_path" "$@" >"$output.s"
    run_tool "$link" "$output.s" -o "$output" --kernel "$stage/$profile-runtime.s"
    chmod 700 "$output"
}
# The regular compiler uses sibling files. The standalone compiler
# receives the same files in an explicit order.
front="scanner declarations types syntax literals tree position layout"
build_compiler() {
    set -- "$1" "$here/compiler.vel" "$2" compiler
    for module in $front; do set -- "$@" "$here/../$module.vel"; done
    compile_source "$@" "$here/linux.vel" "$here/decimal.vel" "$here/fingerprint.vel"
}
build_linker() {
    entry=main
    modules="assembler elf layout encode expand a64args a64mem a64simd"
    if [ "$target" = x86_64 ]; then
        entry=x86link
        modules="$modules x86 x86control x86integer x86memory x86float x86fixed x86linux x86scan x86decimal x86varint x86bytes x86sort x86hex x86json x86quote x86compact x86writer x86validate x86parsefloat x86members x86unicode x86text x86row x86choose x86period x86indexed x86loop x86fill x86reuse x86arena x86append x86drain"
    fi
    set -- "$1" "$native/$entry.vel" "$2" linker
    for module in $modules; do
        set -- "$@" "$native/$module.vel"
    done
    compile_source "$@"
}
if [ -n "$extra" ]; then
    dest=$bin/vela-$extra
    stamp=$dest.inputs
    # Compare digests as well as file lists. A changed or removed module
    # invalidates the reference even if Git restored an older timestamp.
    sha256sum "$core" "$link" "$here/build.sh" "$@" >"$stage/inputs"
    (cd "$stage" && sha256sum "$profile_name-runtime.s") >>"$stage/inputs"
    if [ "$action" != reference ] && cmp -s "$stamp" "$stage/inputs"; then
        if [ "$extra" = reference ]; then
            if [ -x "${dest}0" ] && [ -x "${dest}1" ] && [ -x "${dest}2" ]; then exit 0; fi
        elif [ -x "$dest" ]; then exit 0; fi
    fi
    if [ "$extra" = reference ]; then
        previous=$core
        for n in 0 1 2; do
            compile_source "$previous" --tool "$stage/ref$n" compiler "$@"
            previous=$stage/ref$n
        done
        for n in 1 2; do
            cmp "$stage/ref0.s" "$stage/ref$n.s"
            cmp "$stage/ref0" "$stage/ref$n"
        done
        for n in 0 1 2; do mv "$stage/ref$n" "$dest$n"; done
        echo "Verified three identical generations of the Vela reference compiler" >&2
    else
        entry=$1
        shift
        compile_source "$core" "$entry" "$stage/extra" "$profile_name" "$@"
        mv "$stage/extra" "$dest"
    fi
    mv "$stage/inputs" "$stamp"
    exit 0
fi
case "$*" in
    from-arm)
        # Reproduce the x86-64 snapshot independently. Pin an installed
        # ARM64 pair and cross-compile the very first x86-64 tools.
        [ "$target" = x86_64 ] || { echo "Use --x86-64 from-arm" >&2; exit 1; }
        (
            flock -s 8
            ln "$root/.build/vela-core" "$stage/arm-core"
            ln "$root/.build/vela-core-link" "$stage/arm-link"
        ) 8<"$root/.build/vela-core.lock"
        runner=qemu
        link=$stage/arm-link
        build_linker "$stage/arm-core" "$stage/cross"
        link=$stage/cross
        build_compiler "$stage/arm-core" "$stage/start"
        build_linker "$stage/arm-core" "$stage/start-link"
        runner=direct
        link=$stage/start-link ;;
    seed)
        [ "$target" = arm64 ] || { echo "Use --x86-64 from-arm" >&2; exit 1; }
        link=$bin/vela-link
        test -x "$link" || { echo "Run ./vela bootstrap-link first." >&2; exit 1; }
        cp "$here/compiler.vel" "$here/linux.vel" "$here/decimal.vel" "$here/fingerprint.vel" "$stage/"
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
            seed="$here/../seed/linux-$target"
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
    # The pinned ARM64 seed predates recoverable source reads in the loader.
    # Only the compiler and linker are used to start the next generation.
    if [ "$generation" != updated ]; then
        compile_source "$previous" "$here/optimize.vel" "$stage/$generation-optimize" linker \
            "$here/../affine.vel" "$here/../alu.vel" "$here/../integers.vel" "$here/../peepholes.vel"
        compile_source "$previous" "$here/manifest.vel" "$stage/$generation-manifest" linker
        compile_source "$previous" "$here/bundle.vel" "$stage/$generation-bundle" compiler "$here/diagnostic.vel" "$here/symbols.vel" "$here/injection.vel"
    fi
    previous=$stage/$generation
    link=$stage/$generation-link
done
for suffix in "" ".s" "-link" "-link.s" "-bundle" "-bundle.s" "-manifest" "-manifest.s" "-optimize" "-optimize.s"; do
    cmp "$stage/one$suffix" "$stage/two$suffix"
    cmp "$stage/two$suffix" "$stage/three$suffix"
done
mv "$stage/three-optimize" "$bin/vela-optimize"
mv "$stage/three-manifest" "$bin/vela-manifest"
mv "$stage/three-bundle" "$bin/vela-bundle"
mv "$stage/three-link" "$bin/vela-core-link"
mv "$stage/three" "$core"
mv "$stage/started" "$bin/vela-core.ready"
echo "Verified three identical generations of vela-core, vela-bundle and vela-core-link" >&2
