#!/bin/sh
# Closed, static Linux/ARM64 build. No path from here to the reference
# driver. All package resolution, lowering and linking run in Vela.
set -eu
here=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
root=$(CDPATH= cd -- "$here/../../../.." && pwd)
bin=$root/.build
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
if [ "${1-}" = --target ] && [ "${2-}" = aarch64-linux-gnu ]; then shift 2; fi
default=no
check_output() {
    case "$output" in
        *.[Vv][Ee][Ll]) echo "output cannot be a .vel source file" >&2; exit 1 ;;
    esac
    if [ -L "$output" ] || { [ -e "$output" ] && [ ! -f "$output" ]; }; then
        echo "output must be a regular file" >&2
        exit 1
    fi
    if [ -e "$output" ]; then
        for protected in "$input" "$root/vela" "$bin/vela-core" "$bin/vela-core-link" "$bin/vela-bundle" "$bin/vela-linux" "$bin/vela-link" "$here/../seed/linux-arm64/vela-core" "$here/../seed/linux-arm64/vela-core-link"; do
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
        if [ "$#" != 0 ]; then echo "usage: ./vela $cmd FILE --self-hosted" >&2; exit 1; fi ;;
    run)
        if [ "${1-}" = -- ]; then shift
        elif [ "$#" != 0 ]; then echo "usage: ./vela run FILE [--self-hosted] [-- ARGS...]" >&2; exit 1
        fi ;;
    *) exit 1 ;;
esac
sh "$here/build.sh" refresh
stage=$(mktemp -d "$bin/hosted.XXXXXXXX")
publish=
trap 'rm -rf "$stage"; if [ -n "$publish" ]; then rm -rf -- "$publish"; fi' EXIT
# Pin one complete generation across the three processes.
(
    flock -s 9
    for tool in vela-core vela-core-link vela-bundle; do ln "$bin/$tool" "$stage/$tool"; done
) 9<"$bin/vela-core.lock"
arch=$(uname -m)
run_arm() {
    case "$arch" in
        aarch64|arm64) "$@" ;;
        *) qemu-aarch64 -L / "$@" ;;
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
run_arm "$stage/vela-bundle" "$mode" "$root" "$entry" >"$stage/program.vel"
run_arm "$stage/vela-core" "$mode" "$stage/program.vel" >"$stage/program.s"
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
run_arm "$stage/vela-core-link" "$stage/program.s" -o "$stage/program" --kernel "$stage/kernel.s"
chmod 700 "$stage/program"
if [ "$cmd" = run ]; then
    run_arm "$stage/program" "$@"
else
    publish_file "$stage/program"
fi
