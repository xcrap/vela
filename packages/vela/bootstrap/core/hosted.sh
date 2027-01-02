#!/bin/sh
# Both Vela compiler profiles use the Vela ELF linker on Linux.
# Apple Silicon uses the platform assembler and SDK.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -P -- "$here/../../../.." && pwd -P)
build=$root/.build
arch=$(uname -m)
target=aarch64-linux-gnu
if [ "$arch" = x86_64 ] && [ "${VELA_REFERENCE_ARM64:-0}" != 1 ]; then target=x86_64-linux-gnu; fi
if [ "$(uname -s)" = Darwin ]; then
    target=arm64-apple-darwin
    if [ "${3-}" = --no-foreign ]; then echo "--no-foreign requires Linux" >&2; exit 1; fi
fi
cmd=$1
input=$2
shift 2
foreign=
proposal=
if [ "$cmd" = propose ]; then
    [ "$#" = 1 ] && [ -n "$1" ] || exit 1
    proposal=$1
    cmd=check
    set -- --json
fi
wasm=no
freestanding=no
reference=
if [ "${VELA_DRIVER-}" = reference ]; then
    case "${VELA_STAGE:-0}" in
        0|1|2) reference=vela-reference${VELA_STAGE:-0} ;;
        *) echo "Invalid Vela stage" >&2; exit 1 ;;
    esac
fi
manifest=
case "${1-}" in --self-hosted) shift ;; esac
case "$cmd:${1-}" in
    build:--no-foreign|run:--no-foreign)
        shift
        for option in "$@"; do
            case "$option" in
                --) break ;;
                --native|--sysroot)
                    echo "--no-foreign excludes $option" >&2
                    exit 1 ;;
            esac
        done ;;
    build:--package|run:--package|build:--native|run:--native)
        while [ "${1-}" = --package ] || [ "${1-}" = --native ]; do
            if [ "$1" = --package ]; then
                if [ "$target" != arm64-apple-darwin ] || [ "${2-}" != ui ] || [ -n "$foreign" ]; then
                    echo "expected one --package ui on Apple Silicon" >&2; exit 1
                fi
                foreign=--package-ui
            else
                if [ -z "${2-}" ] || [ -n "$manifest" ]; then
                    echo "expected one trusted .link manifest" >&2; exit 1
                fi
                manifest=$2
            fi
            shift 2
        done
        if [ -n "$manifest" ]; then
            case "$target:$foreign" in
                arm64-apple-darwin:--package-ui) foreign=--darwin-native-ui ;;
                arm64-apple-darwin:) foreign=--darwin-native ;;
                *) foreign=--native ;;
            esac
        fi ;;
    build:--sqlite|run:--sqlite|asm:--sqlite) foreign=--sqlite; shift ;;
    build:--with-gpu|run:--with-gpu|explain:--with-gpu)
        foreign=--gpu
        shift
        [ "$target" = arm64-apple-darwin ] || { echo "--with-gpu requires Apple Silicon" >&2; exit 1; }
        [ -z "$reference" ] || { echo "--with-gpu cannot be combined with VELA_DRIVER=reference" >&2; exit 1; }
        case "${1-}" in
            ''|-o|--|--json) ;;
            *) echo "--with-gpu cannot be combined with $1" >&2; exit 1 ;;
        esac ;;
    native-object:*) foreign=--native ;;
esac
case "$target:$foreign" in
    *:|x86_64-linux-gnu:*|arm64-apple-darwin:--sqlite|arm64-apple-darwin:--package-ui|arm64-apple-darwin:--gpu|arm64-apple-darwin:--darwin-native*) ;;
    *) echo "Standalone native links require Linux x86-64" >&2; exit 1 ;;
esac
if [ "$cmd:${1-}:${2-}" = build:--target:wasm32-unknown-unknown ]; then
    shift 2
    wasm=yes
    if [ -n "$foreign" ] || [ "$#" != 2 ] || [ "$1" != -o ] || [ -z "$2" ]; then
        echo "WebAssembly needs an explicit -o FILE.wasm and excludes --native and --sysroot" >&2
        exit 1
    fi
elif [ "${1-}" = --target ] && [ "$#" -ge 2 ]; then
    if [ "$target" = arm64-apple-darwin ] || [ "$2" = arm64-apple-darwin ]; then
        echo "Apple Silicon standalone builds use the host target" >&2
        exit 1
    fi
    [ -z "$foreign" ] || { echo "Standalone native links use the host target" >&2; exit 1; }
    target=$2
    shift 2
    if [ "$target" = aarch64-linux-freestanding ]; then
        if [ "$cmd" != build ] || [ "$#" != 2 ] || [ "$1" != -o ] || [ -z "$2" ] || [ "${VELA_LINKER+x}" ]; then
            echo "Freestanding builds require an explicit -o FILE and exclude --native, --sysroot and VELA_LINKER" >&2
            exit 1
        fi
        # Select tools by host architecture. The freestanding linker
        # consumes the common ARM64 listing on either Linux host.
        freestanding=yes
        target=aarch64-linux-gnu
        if [ "$arch" = x86_64 ] && [ "${VELA_REFERENCE_ARM64:-0}" != 1 ]; then target=x86_64-linux-gnu; fi
    fi
fi
case "$target" in
    x86_64-linux-gnu)
        [ "$arch" = x86_64 ] || { echo "The x86-64 tools require a Linux x86-64 host." >&2; exit 1; }
        bin=$build/x86_64 ;;
    aarch64-linux-gnu) bin=$build ;;
    arm64-apple-darwin) bin=$build/darwin-arm64 ;;
    *) echo "Unsupported self-hosted target $target" >&2; exit 1 ;;
esac
if [ "${VELA_LINKER+x}" ]; then
    case "$target:$cmd:$foreign:$wasm:$VELA_LINKER" in
        aarch64-linux-gnu:build::no:/*|aarch64-linux-gnu:run::no:/*) ;;
        *) echo "VELA_LINKER requires a Linux ARM64 build and an absolute Vela linker path" >&2; exit 1 ;;
    esac
    if [ ! -f "$VELA_LINKER" ] || [ ! -x "$VELA_LINKER" ]; then
        echo "VELA_LINKER must name an executable file" >&2
        exit 1
    fi
fi
default=no
json=no
symbol=
limit=
check_output() {
    case "$output" in
        *.[Vv][Ee][Ll]) echo "output cannot be a .vel source file" >&2; exit 1 ;;
    esac
    if [ -L "$output" ] || { [ -e "$output" ] && [ ! -f "$output" ]; }; then
        echo "output must be a regular file" >&2
        exit 1
    fi
    if [ -e "$output" ]; then
        for protected in "$bin/vela-free-link" "$bin/vela-explain" "${VELA_LINKER-}" "$bin"/vela-reference[012] "$bin/vela-wasm" "$bin/vela-recover" "$bin/vela-gpu" "$input" "$root/vela" "$build/vela" "$build/vela-bootstrap" "$build/vela-stage2" \
                "$build/darwin-arm64/vela-core" "$build/darwin-arm64/vela-bundle" \
                "$build/darwin-arm64/vela-darwin" "$build/darwin-arm64/vela-host" \
                "$here/../seed/darwin-arm64/runtime.s.gz" "$here/../seed/darwin-arm64/vela-core.s.gz" "$build/vela-linux" "$build/vela-link" \
                "$build/vela-core" "$build/vela-core-link" "$build/vela-bundle" "$build/vela-manifest" \
                "$build/x86_64/vela-manifest" "$build/darwin-arm64/vela-manifest" "$build/darwin-arm64/vela-optimize" \
                "$build/vela-optimize" "$build/x86_64/vela-optimize" \
                "$build/x86_64/vela-core" "$build/x86_64/vela-core-link" "$build/x86_64/vela-bundle" \
                "$here/../seed/linux-arm64/vela-core" "$here/../seed/linux-arm64/vela-core-link" \
                "$here/../seed/linux-x86_64/vela-core" "$here/../seed/linux-x86_64/vela-core-link"; do
            if [ "$output" -ef "$protected" ]; then
                echo "output conflicts with the source or compiler" >&2
                exit 1
            fi
        done
        magic='\177ELF'
        if [ "$target" = arm64-apple-darwin ]; then magic='\317\372\355\376'; fi
        if [ "$default" = yes ] && [ "$(head -c 4 <"$output")" != "$(printf '%b' "$magic")" ]; then
            echo "default output already exists. Choose a different path with -o" >&2
            exit 1
        fi
    fi
}
case "$cmd" in
    native-object)
        [ "$#" -ge 1 ] || exit 1
        output=$1
        shift ;;
    build)
        if [ "$#" = 0 ]; then
            default=yes
            case "${input##*/}" in
                *.*) output=${input%.*} ;;
                *) output=$input.out ;;
            esac
        elif [ "$#" = 2 ] && [ "$1" = -o ] && [ -n "$2" ]; then
            output=$2
        else
            echo "usage: ./vela build FILE [--self-hosted] [-o EXE]" >&2
            exit 1
        fi
        check_output ;;
    asm)
        output=
        if [ "$#" = 2 ] && [ "$1" = -o ] && [ -n "$2" ]; then
            output=$2
            check_output
            if [ -x "$output" ]; then echo "assembly output is executable" >&2; exit 1; fi
        elif [ "$#" != 0 ]; then
            echo "usage: ./vela asm FILE [--self-hosted] [-o FILE]" >&2
            exit 1
        fi ;;
    check|explain)
        if [ "$#" = 1 ] && [ "$1" = --json ]; then json=yes
        elif [ "$#" != 0 ]; then echo "usage: ./vela $cmd FILE [--self-hosted] [--json]" >&2; exit 1
        fi ;;
    brief|map)
        module=
        program=
        offset=
        usage() {
            if [ "$cmd" = brief ]; then
                echo "usage: ./vela brief FILE [--self-hosted] [--module NAME | --symbol NAME] [--entry FILE] [--json]" >&2
                exit 1
            fi
            echo "usage: ./vela map FILE [--self-hosted] [--module NAME [--offset N] | --symbol NAME] [[--limit BYTES] --json]" >&2
            exit 1
        }
        while [ "$#" -gt 0 ]; do
            case "$1" in
                --entry)
                    [ "$cmd" = brief ] && [ -z "$program" ] && [ -n "${2-}" ] || usage
                    program=$2
                    shift ;;
                --json) [ "$json" = no ] || usage; json=yes ;;
                --symbol)
                    [ -z "$symbol" ] && [ -n "${2-}" ] || usage
                    symbol=$2
                    shift ;;
                --module)
                    [ -z "$module" ] && [ -n "${2-}" ] || usage
                    module=$2
                    shift ;;
                --offset)
                    [ -z "$offset" ] || usage
                    case "${2-}" in ''|*[!0-9]*) usage ;; esac
                    offset=$2
                    shift ;;
                --limit)
                    [ -z "$limit" ] || usage
                    case "${2-}" in ''|*[!0-9]*) usage ;; esac
                    limit=$2
                    shift ;;
                *) usage ;;
            esac
            shift
        done
        [ -z "$symbol" ] || [ -z "$module" ] || usage
        [ -z "$offset" ] || [ -n "$module" ] || usage
        [ "$cmd:$json" = map:yes ] || [ -z "$limit$offset" ] || usage ;;
    test-source) [ "$#" = 0 ] || exit 1 ;;
    run)
        if [ "${1-}" = -- ]; then shift
        elif [ "$#" != 0 ]; then echo "usage: ./vela run FILE [--self-hosted] [-- ARGS...]" >&2; exit 1
        fi ;;
    *) exit 1 ;;
esac
darwin=$root/tools/darwin/bootstrap.sh
prepare_linux() {
    if [ "$target" = x86_64-linux-gnu ]; then
        sh "$here/build.sh" --x86-64 "$1"
    else
        sh "$here/build.sh" "$1"
    fi
}
if [ "$target" = arm64-apple-darwin ]; then
    mkdir -p "$bin"
else
    prepare_linux refresh
    if [ -n "$reference" ]; then prepare_linux refresh-reference; fi
    if [ "$cmd" = explain ]; then prepare_linux refresh-explain; fi
    if [ "$freestanding" = yes ]; then prepare_linux refresh-free-link; fi
    if [ "$wasm" = yes ]; then prepare_linux refresh-wasm; fi
fi
stage=$(mktemp -d "$bin/hosted.XXXXXXXX")
publish=
trap 'rm -rf "$stage"; if [ -n "$publish" ]; then rm -rf -- "$publish"; fi' EXIT
# Pin one complete generation for the lifetime of this command.
if [ "$target" = arm64-apple-darwin ]; then
    extra=$cmd
    if [ "$foreign" = --gpu ]; then extra=gpu; fi
    if [ -n "$manifest" ]; then extra=manifest; fi
    sh "$darwin" pin "$stage" "$reference" "$wasm" "$extra"
else
    (
        flock -s 9
        ln "$bin/${reference:-vela-core}" "$stage/vela-core"
        if [ "$cmd" = explain ]; then ln "$bin/vela-explain" "$stage/vela-explain"; fi
        if [ "$freestanding" = yes ]; then ln "$bin/vela-free-link" "$stage/vela-free-link"; fi
        if [ "$wasm" = yes ]; then ln "$bin/vela-wasm" "$stage/vela-wasm"; fi
        for tool in vela-core-link vela-bundle vela-manifest vela-optimize; do ln "$bin/$tool" "$stage/$tool"; done
    ) 9<"$bin/vela-core.lock"
fi
run_tool() {
    if [ "$target" = arm64-apple-darwin ] && [ "$1" = "$stage/vela-core" ]; then
        shift
        "$stage/vela-core" --darwin "$@"
        return
    fi
    case "$target:$arch" in
        aarch64-linux-gnu:x86_64) qemu-aarch64 -L / "$@" ;;
        *) "$@" ;;
    esac
}
# Publish in the requested filesystem even when .build lives on
# another mount. Failure never truncates an earlier executable or listing.
publish_file() {
    parent=$(dirname -- "$output")
    publish=$(mktemp -d -- "$parent/.vela.XXXXXXXX")
    cp "$1" "$publish/program"
    if [ "$target" = arm64-apple-darwin ]; then
        "$stage/vela-host" "$publish/program" "$output"
    else
        mv -T -- "$publish/program" "$output"
    fi
}
# Ask the Vela driver for the compiler mode. Paths and application
# arguments remain separate. Only trusted, normalized options reach it.
reference_plan() {
    case "$target" in
        arm64-apple-darwin) host=D ;;
        x86_64-linux-gnu) host=X ;;
        *) host=L ;;
    esac
    run_tool "$stage/vela-core" --plan "$host" "$@"
}
mode=${foreign:---hosted}
case "$foreign" in --package-ui|--darwin-native|--darwin-native-ui) mode=--native ;; esac
if [ "$cmd" = native-object ] && [ "$#" -gt 0 ]; then mode=--inspect; fi
case "$cmd" in
    check|map|brief) mode=--check ;;
    asm) if [ -z "$foreign" ]; then mode=--inspect; fi ;;
esac
if [ -n "$reference" ]; then
    if [ "$wasm" = yes ]; then
        [ "$(reference_plan build "$input" --target wasm32-unknown-unknown -o "$output")" = --wasm ] || exit 1
    elif [ "$foreign" = --native ] && [ "$cmd" != native-object ]; then
        mode=$(reference_plan "$cmd" "$input" --native "$manifest")
        [ "$mode" = --native ] || exit 1
    elif [ -z "$foreign" ]; then
        case "$cmd" in
            build|run|asm|check) mode=$(reference_plan "$cmd" "$input") ;;
        esac
    fi
fi
# Resolve the directory chosen by the caller once. Leave the entry leaf
# and every import below this root to the loader's no-follow checks.
source_path() {
    case "$1" in */*) dir=${1%/*}/ ;; *) dir=. ;; esac
    directory=$(CDPATH= cd -P -- "$dir" && printf '%s/' "${PWD%/}")
    source_file=$directory${1##*/}
}
home_file=
entry=$input
if [ "$cmd" = brief ] && [ -n "$program" ]; then
    source_path "$input"
    home_file=$source_file
    source_path "$program"
    entry=$source_file
else
    case "$input" in */*) source_path "$input"; entry=$source_file ;; esac
fi
if [ "$wasm" = yes ]; then
    source_path "$input"
    run_tool "$stage/vela-wasm" "$source_file" -o "$stage/library.wasm"
    chmod 600 "$stage/library.wasm"
    publish_file "$stage/library.wasm"
    exit 0
fi
case "$cmd" in
    check|test-source) . "$here/cache.sh" ;;
esac
compile_program() {
    if [ "$cmd" = check ] && [ -n "${cache_file-}" ]; then
        run_tool "$stage/vela-core" "$@" --reuse "$stage/previous" "$stage/program.vel"
    else
        run_tool "$stage/vela-core" "$@" "$stage/program.vel"
    fi
}
# Keep the normal build mode and replay its loader only on failure. In
# particular, a native build must never fall back to a check-only compiler.
compile_mapped() {
    compile_program "$locations" "$1" >"$stage/program.s" 2>"$stage/error" || {
        status=$?
        if grep -q '^issue [0-9]' "$stage/error"; then
            run_tool "$stage/vela-bundle" --diagnose-text "$stage/error" "$bundle_mode" "$root" "$entry" >&2 ||
                cat "$stage/error" >&2
        else
            cat "$stage/error" >&2
        fi
        exit "$status"
    }
}
# Recovery can only annotate a failed check. Missing or unsupported
# inputs always retain the primary diagnostic, never a successful check.
report_failure() {
    format=
    if [ "$json" = no ]; then format=--text; fi
    if [ -n "$reference" ] && { [ "$cmd" = check ] || [ "$cmd" = explain ]; } && [ -f "$entry" ] && [ ! -L "$entry" ]; then
        if [ "$target" = arm64-apple-darwin ]; then
            sh "$darwin" recover "$stage"
        else
            prepare_linux refresh-recover
            ln "$bin/vela-recover" "$stage/vela-recover"
        fi
        if run_tool "$stage/vela-recover" "$entry" "$stage/primary" "$proposal" "$format" >"$stage/details" &&
            [ -s "$stage/details" ]; then
            if [ "$json" = yes ]; then cat "$stage/details"; else cat "$stage/details" >&2; fi
            return
        fi
    fi
    if [ "$json" = yes ]; then cat "$stage/primary"; else cat "$stage/error" >&2; fi
}
# A planner that fails costs the user the GPU, not the program. Its tests set
# VELA_GPU_PLANNER=require to see the failure. explain has no other result.
planner_failed() {
    if [ "$cmd" = explain ] || [ "${VELA_GPU_PLANNER-}" = require ]; then
        echo "internal error: the GPU planner failed: $1" >&2
        exit 1
    fi
    echo "warning: the GPU planner failed, building an ordinary CPU executable: $1" >&2
}
# Run one planning step or say why it failed. It takes a fraction of a second,
# so the limit only ends a step that hangs. It counts CPU time, which does not
# depend on how busy the machine is.
plan_step() {
    status=0
    { (ulimit -t 20 2>/dev/null; "$@"); } 2>"$stage/planner.error" || status=$?
    case $status in
        0) return 0 ;;
        152) planner_failed "no result after 20 seconds of CPU time" ;;
        129|1[3-5][0-9]) planner_failed "ended by signal $((status - 128))" ;;
        *) planner_failed "exit status $status, $(sed -n 1p "$stage/planner.error")" ;;
    esac
    return 1
}
# Only loops in the user's own modules may run on the GPU. The planner stops
# if it cannot read the names and selects nothing if there are none.
plan_loops() {
    plan_step "$stage/vela-bundle" --names "$root" "$entry" >"$stage/names" &&
        plan_step "$stage/vela-gpu" "$stage/program.vel" "$stage/gpu.vel" "$stage/gpu.s" "$stage/gpu.report" "$stage/names"
}
# Name each loop of the plan by its place in the user's modules.
describe_loops() {
    LC_ALL=C sort -n "$stage/gpu.report" >"$stage/loops" &&
        cut -d ' ' -f 1 "$stage/loops" >"$stage/offsets" &&
        plan_step "$stage/vela-bundle" --places "$stage/offsets" "$root" "$entry" >"$stage/places" &&
        plan_step "$stage/vela-gpu" --explain "$1" "$stage/loops" "$stage/places" "$stage/names" "$input" "$entry" \
            >"$stage/description" &&
        cat "$stage/description"
}
if [ "$cmd" = explain ] || [ "$json" = yes ] || { [ -n "$reference" ] && [ "$cmd" = check ]; }; then
    # Keep compiler output private until a complete check succeeds. On
    # failure replay the loader to translate the token into source space.
    if ! run_tool "$stage/vela-bundle" --inspect-json "$root" "$entry" >"$stage/program.vel" 2>"$stage/error"; then
        run_tool "$stage/vela-bundle" --problem "$entry" "$stage/error" >"$stage/primary"
        report_failure
        exit 1
    fi
    if [ "$cmd" = check ]; then cache_lookup; fi
    if ! compile_program --check-json >"$stage/program.s" 2>"$stage/error"; then
        run_tool "$stage/vela-bundle" --diagnose "$stage/error" "$root" "$entry" >"$stage/primary" ||
            run_tool "$stage/vela-bundle" --problem "$entry" "$stage/error" >"$stage/primary"
        report_failure
        exit 1
    fi
    if [ "$cmd$foreign" = explain--gpu ]; then
        plan_loops
        if [ "$json" = yes ]; then describe_loops --json; else describe_loops --text; fi
    elif [ "$cmd" = explain ]; then
        . "$here/explain.sh"
    elif [ "$cmd" = check ]; then
        cache_store
        if [ "$json" = yes ]; then tail -n 1 "$stage/program.s"; else printf 'OK  %s\n' "$input"; fi
    elif [ "$cmd" = brief ]; then
        run_tool "$stage/vela-bundle" --brief-json "$root" "$entry" "$symbol" "$module" "$home_file" "$(pwd -P)"
    elif [ -n "$symbol" ]; then
        run_tool "$stage/vela-bundle" --symbol "$symbol" "$root" "$entry" "$limit"
    else
        run_tool "$stage/vela-bundle" --map "$root" "$entry" "$limit" "$module" "$offset"
    fi
    exit 0
fi
bundle_mode=$mode
locations=--mapped
if [ "$freestanding" = no ] && [ "$foreign" != --gpu ]; then
    # Saved executables keep the compact diagnostic format shared with
    # other targets. The development command includes index sites by default.
    case "$cmd:${VELA_RUNTIME_LOCATIONS-}" in
        run:|run:1|build:1) locations=--located ;;
        run:0|build:0|build:) ;;
        run:*|build:*) echo "VELA_RUNTIME_LOCATIONS must be 0 or 1" >&2; exit 1 ;;
    esac
fi
run_tool "$stage/vela-bundle" "$bundle_mode" "$root" "$entry" >"$stage/program.vel"
# The loader shares extern qualification. The emitter selects the host
# ABI and keeps UI-only builds restricted to the package's signatures.
case "$foreign" in --package-ui|--darwin-native|--darwin-native-ui) mode=$foreign ;; esac
# Compile the program as written first. Its errors then name user source,
# and the result is ready if no loop can run on the GPU.
if [ "$foreign" = --gpu ]; then mode=--hosted; fi
if [ "$mode" = --sqlite ] && [ "$target" = x86_64-linux-gnu ]; then mode=--native; fi
if [ "$cmd" = test-source ] && [ "$target" != arm64-apple-darwin ]; then
    sh "$here/runtime.sh" >"$stage/kernel.s"
fi
case "$cmd" in check|test-source) cache_lookup ;; esac
if [ "$cmd" = test-source ] && [ -n "${cache_file-}" ]; then
    compile_mapped --test-plan
    cache_test_plan
else
    compile_mapped "$mode"
fi
if [ "$foreign" = --gpu ]; then
    # Until the planned program has compiled, program.s is the ordinary one.
    foreign=
    if plan_loops; then
        if ! grep -q '^extern fn vx_gpu_' "$stage/gpu.vel"; then
            describe_loops --warning >&2 || :
        elif run_tool "$stage/vela-core" --gpu "$stage/gpu.vel" >"$stage/planned.s" 2>"$stage/planner.error"; then
            mv "$stage/planned.s" "$stage/program.s"
            foreign=--gpu
        else
            planner_failed "invalid program, $(sed -n '1{s|.*/gpu\.vel:|gpu.vel:|;p;}' "$stage/planner.error")"
        fi
    fi
fi
case "$cmd" in
    build|run|asm|native-object|test-source)
        if [ "$target" = arm64-apple-darwin ]; then
            run_tool "$stage/vela-optimize" "$stage/program.s" --darwin-pairs >"$stage/optimized.s"
        else
            run_tool "$stage/vela-optimize" "$stage/program.s" >"$stage/optimized.s"
        fi
        mv "$stage/optimized.s" "$stage/program.s" ;;
esac
# Only cold failure labels need a source position. Keep the table in
# read-only data, separate from the instructions seen by the optimizer.
if [ "$locations" = --located ]; then
    if grep -E '^\.LboundsSite[0-9]+:$' "$stage/program.s" >"$stage/sites"; then
        grep -Eo '[0-9]+' "$stage/sites" >"$stage/indices"
        if [ "$target" = arm64-apple-darwin ]; then section=__TEXT,__const
        else section=.rodata; fi
        printf '\n.section %s\n' "$section" >>"$stage/program.s"
        run_tool "$stage/vela-bundle" --bounds "$stage/indices" "$bundle_mode" "$root" "$entry" >>"$stage/program.s"
        printf '.text\n' >>"$stage/program.s"
    else
        [ "$?" = 1 ] || exit 1
    fi
fi
# Type checking, ownership analysis and lowering run together. Buffer the
# assembly so a failed check never prints a partial program.
case "$cmd" in
    map)
        if [ -n "$symbol" ]; then
            run_tool "$stage/vela-bundle" --text-symbol "$symbol" "$root" "$entry"
        else
            run_tool "$stage/vela-bundle" --text "$root" "$entry" "" "$module"
        fi
        exit 0 ;;
    brief) run_tool "$stage/vela-bundle" --brief "$root" "$entry" "$symbol" "$module" "$home_file"; exit 0 ;;
    check) cache_store; printf 'OK  %s\n' "$input"; exit 0 ;;
    native-object)
        # Libraries go through the same module loader and reserved-name
        # checks as applications. The bridge supplies a stub entry if there
        # is no main, so mark the managed ABI here for exported functions.
        # Leave raw assembly and bootstrap units outside this path.
        if [ "$#" -gt 0 ]; then
            printf '\n.text\n.Lmanaged_pair_scans:\n' >>"$stage/program.s"
        fi
        python3 -B "$root/tools/linux/native.py" object "$stage" "$output" "$@"
        exit 0 ;;
    asm)
        if [ -z "$output" ]; then cat "$stage/program.s"; exit 0; fi
        publish_file "$stage/program.s"
        exit 0 ;;
esac
if [ "$target" = arm64-apple-darwin ]; then
    sh "$darwin" link "$stage" "$foreign" "$manifest" "${output-}"
elif [ -n "$foreign" ]; then
    python3 -B "$root/tools/linux/native.py" link "$stage" "$manifest" "${output-}"
else
    if [ "$cmd" != test-source ]; then sh "$here/runtime.sh" >"$stage/kernel.s"; fi
    linker=${VELA_LINKER-$stage/vela-core-link}
    if [ "$freestanding" = yes ]; then linker=$stage/vela-free-link; fi
    run_tool "$linker" "$stage/program.s" -o "$stage/program" --kernel "$stage/kernel.s"
fi
chmod 700 "$stage/program"
if [ "$cmd" = test-source ]; then
    run_tool "$stage/program"
    cache_store
    printf 'passed  %s\n' "$input"
elif [ "$cmd" = run ]; then
    run_tool "$stage/program" "$@"
else
    publish_file "$stage/program"
fi
