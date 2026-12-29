#!/bin/sh
# Closed, static Linux build. No path from here to the reference
# driver. All package resolution, lowering and linking run in Vela.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../../../.." && pwd)
build=$root/.build
arch=$(uname -m)
target=aarch64-linux-gnu
if [ "$arch" = x86_64 ] && [ "${VELA_REFERENCE_ARM64:-0}" != 1 ]; then target=x86_64-linux-gnu; fi
cmd=$1
input=$2
shift 2
case "${1-}" in --no-foreign|--self-hosted) shift ;; esac
for option in "$@"; do
    case "$option" in
        --) break ;;
        --native|--sysroot) echo "The standalone compiler excludes --native and --sysroot" >&2; exit 1 ;;
    esac
done
if [ "${1-}" = --target ] && [ "$#" -ge 2 ]; then
    target=$2
    shift 2
fi
case "$target" in
    x86_64-linux-gnu)
        [ "$arch" = x86_64 ] || { echo "The x86-64 tools require a Linux x86-64 host." >&2; exit 1; }
        bin=$build/x86_64 ;;
    aarch64-linux-gnu) bin=$build ;;
    *) echo "Unsupported self-hosted target $target" >&2; exit 1 ;;
esac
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
        for protected in "$input" "$root/vela" "$build/vela-linux" "$build/vela-link" \
                "$build/vela-core" "$build/vela-core-link" "$build/vela-bundle" \
                "$build/x86_64/vela-core" "$build/x86_64/vela-core-link" "$build/x86_64/vela-bundle" \
                "$here/../seed/linux-arm64/vela-core" "$here/../seed/linux-arm64/vela-core-link" \
                "$here/../seed/linux-x86_64/vela-core" "$here/../seed/linux-x86_64/vela-core-link"; do
            if [ "$output" -ef "$protected" ]; then
                echo "output conflicts with the source or compiler" >&2
                exit 1
            fi
        done
        if [ "$default" = yes ] && [ "$(head -c 4 -- "$output")" != "$(printf '\177ELF')" ]; then
            echo "default output already exists. Choose a different path with -o" >&2
            exit 1
        fi
    fi
}
case "$cmd" in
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
    check)
        if [ "$#" = 1 ] && [ "$1" = --json ]; then json=yes
        elif [ "$#" != 0 ]; then echo "usage: ./vela check FILE --self-hosted [--json]" >&2; exit 1
        fi ;;
    map)
        usage() {
            echo "usage: ./vela map FILE --self-hosted [--symbol NAME] [--limit N] --json" >&2
            exit 1
        }
        while [ "$#" -gt 0 ]; do
            case "$1" in
                --json) [ "$json" = no ] || usage; json=yes ;;
                --symbol)
                    [ -z "$symbol" ] && [ -n "${2-}" ] || usage
                    symbol=$2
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
        [ "$json" = yes ] || usage ;;
    run)
        if [ "${1-}" = -- ]; then shift
        elif [ "$#" != 0 ]; then echo "usage: ./vela run FILE [--self-hosted] [-- ARGS...]" >&2; exit 1
        fi ;;
    *) exit 1 ;;
esac
if [ "$target" = x86_64-linux-gnu ]; then sh "$here/build.sh" --x86-64 refresh
else sh "$here/build.sh" refresh
fi
stage=$(mktemp -d "$bin/hosted.XXXXXXXX")
publish=
trap 'rm -rf "$stage"; if [ -n "$publish" ]; then rm -rf -- "$publish"; fi' EXIT
# Pin one complete generation across the three processes.
(
    flock -s 9
    for tool in vela-core vela-core-link vela-bundle; do ln "$bin/$tool" "$stage/$tool"; done
) 9<"$bin/vela-core.lock"
run_tool() {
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
    mv -T -- "$publish/program" "$output"
}
mode=--hosted
case "$cmd" in check|asm) mode=--inspect ;; esac
# Resolve the directory chosen by the caller once. Leave the entry leaf
# and every import below this root to the loader's no-follow checks.
entry=$input
case "$input" in
    */*)
        directory=$(CDPATH= cd -P -- "${input%/*}/" && printf '%s/' "$PWD")
        entry=$directory${input##*/} ;;
esac
if [ "$json" = yes ]; then
    # Keep compiler output private until a complete check succeeds. On
    # failure replay the loader to translate the token into source space.
    if ! run_tool "$stage/vela-bundle" --inspect-json "$root" "$entry" >"$stage/program.vel" 2>"$stage/error"; then
        run_tool "$stage/vela-bundle" --problem "$entry" "$stage/error"
        exit 1
    fi
    if ! run_tool "$stage/vela-core" --inspect-json "$stage/program.vel" >"$stage/program.s" 2>"$stage/error"; then
        run_tool "$stage/vela-bundle" --diagnose "$stage/error" "$root" "$entry" ||
            run_tool "$stage/vela-bundle" --problem "$entry" "$stage/error"
        exit 1
    fi
    if [ "$cmd" = check ]; then
        tail -n 1 "$stage/program.s"
    elif [ -n "$symbol" ]; then
        run_tool "$stage/vela-bundle" --symbol "$symbol" "$root" "$entry" "$limit"
    else
        run_tool "$stage/vela-bundle" --map "$root" "$entry" "$limit"
    fi
    exit 0
fi
run_tool "$stage/vela-bundle" "$mode" "$root" "$entry" >"$stage/program.vel"
run_tool "$stage/vela-core" "$mode" "$stage/program.vel" >"$stage/program.s"
# Type checking, ownership analysis and lowering run together. Buffer the
# assembly so a failed check never prints a partial program.
case "$cmd" in
    check) printf 'OK  %s\n' "$input"; exit 0 ;;
    asm)
        if [ -z "$output" ]; then cat "$stage/program.s"; exit 0; fi
        publish_file "$stage/program.s"
        exit 0 ;;
esac
sh "$here/runtime.sh" >"$stage/kernel.s"
run_tool "$stage/vela-core-link" "$stage/program.s" -o "$stage/program" --kernel "$stage/kernel.s"
chmod 700 "$stage/program"
if [ "$cmd" = run ]; then
    run_tool "$stage/program" "$@"
else
    publish_file "$stage/program"
fi
