#!/bin/sh
# Linux hosted commands run before the reference compiler's freshness
# check. There is no automatic retry with another compiler on failure.
core_dir=$root/packages/vela/bootstrap/core
case "${1-}" in
    test)
        if [ "$#" = 2 ] && [ "${2-}" = --self-hosted ]; then
            exec sh "$root/tools/linux/test-selfhost.sh"
        fi
        return 0 ;;
    bootstrap-core)
        [ "$#" = 1 ] || { echo "usage: ./vela bootstrap-core" >&2; exit 1; }
        if [ "$(uname -m)" = x86_64 ] && [ "${VELA_REFERENCE_ARM64:-0}" != 1 ]; then
            exec sh "$core_dir/build.sh" --x86-64 rebuild
        fi
        exec sh "$core_dir/build.sh" rebuild ;;
    agent)
        if [ "${VELA_DRIVER-}" = self-hosted ]; then
            shift
            exec python3 "$root/tools/agent.py" "$@"
        fi
        return 0 ;;
    check|map|asm|build|run)
        if [ "${3-}" = --self-hosted ]; then
            exec sh "$core_dir/hosted.sh" "$@"
        fi ;;
    --version) ;;
    *) return 0 ;;
esac
case "${VELA_DRIVER-default}" in
    reference) return 0 ;;
    default|self-hosted) ;;
    *) echo "VELA_DRIVER must be default, self-hosted or reference" >&2; exit 1 ;;
esac
case "${VELA_STAGE:-0}:${VELA_LINKER+x}" in
    0:) ;;
    *) return 0 ;;
esac
case "$1" in
    --version)
        [ "$#" = 1 ] || return 0
        arch=arm64
        if [ "$(uname -m)" = x86_64 ] && [ "${VELA_REFERENCE_ARM64:-0}" != 1 ]; then arch=x86_64; fi
        printf 'vela 0.8.0-rc.6 (%s Linux)\n' "$arch"
        exit 0 ;;
    map)
        [ "${VELA_DRIVER-default}" = self-hosted ] && [ "$#" -ge 3 ] || return 0
        exec sh "$core_dir/hosted.sh" "$@" ;;
    check|asm)
        if [ "${VELA_DRIVER-default}:$1:${3-}" = self-hosted:check:--json ]; then
            exec sh "$core_dir/hosted.sh" "$@"
        fi
        # The default inspection commands keep the full reference API.
        if [ "$#" != 2 ]; then
            [ "$1" = asm ] && [ "${3-}" = -o ] || return 0
        fi ;;
    build|run)
        case "${3-}" in
            ''|-o|--) ;;
            --no-foreign) exec sh "$core_dir/hosted.sh" "$@" ;;
            --target)
                case "$1:${4-}:${5-}" in
                    build:aarch64-linux-gnu:|build:aarch64-linux-gnu:-o) ;;
                    build:x86_64-linux-gnu:|build:x86_64-linux-gnu:-o|run:x86_64-linux-gnu:|run:x86_64-linux-gnu:--)
                        exec sh "$core_dir/hosted.sh" "$@" ;;
                    *) return 0 ;;
                esac ;;
            *) return 0 ;;
        esac ;;
esac
[ "$#" -ge 2 ] || return 0
# Follow only imports reachable from the entry. This is a driver hint,
# not a resolver. The Vela loader still checks every module and import.
# Never inspect a symlink, pipe or arbitrary filename from a source line.
linux_imports() (
    LC_ALL=C
    export LC_ALL
    set -f
    case "$1" in */*) dir=${1%/*}/ ;; *) dir= ;; esac
    kind=ordinary
    seen=' '
    count=1
    while [ "$#" -gt 0 ]; do
        file=$1
        shift
        [ ! -L "$file" ] && [ -f "$file" ] || continue
        # The matches contain only the keyword, whitespace and an ASCII
        # identifier. Match the loader's 128-module limit even on cycles.
        imports=$(grep -aEo -m 128 '^[[:blank:]]*import[[:blank:]]+[a-zA-Z_][a-zA-Z_0-9]*' <"$file") || [ "$?" = 1 ] || exit 1
        for name in $imports; do
            case "$name" in
                import|net|json|linuxsys|ui|scan|hex) continue ;;
                sqlite) echo sqlite; exit 0 ;;
                http) kind=http; continue ;;
            esac
            case "$seen" in *" $name "*) continue ;; esac
            [ "$count" -lt 128 ] && [ "${#name}" -le 251 ] || continue
            seen="$seen$name "
            count=$((count + 1))
            # Match the loader's entry-root search. Never substitute a
            # package for a dangling or inaccessible sibling.
            candidate="$dir$name.vel"
            if [ ! -e "$candidate" ] && [ ! -L "$candidate" ] &&
               [ ! -L "${dir}packages" ] && [ ! -L "${dir}packages/$name" ]; then
                candidate="${dir}packages/$name/$name.vel"
            fi
            set -- "$@" "$candidate"
        done
    done
    echo "$kind"
)

# Explicit self-hosted commands skip detection. Only the default driver
# may select the SQLite adapter or the general reference compiler.
if [ "${VELA_DRIVER-default}" != self-hosted ]; then
    imports=$(linux_imports "$2")
    case "$imports" in
        sqlite) return 0 ;;
        ordinary)
            if [ "$(uname -m)" = x86_64 ] && [ "${VELA_REFERENCE_ARM64:-0}" != 1 ] &&
               [ "${3-}" != --target ]; then
                return 0
            fi ;;
    esac
fi
exec sh "$core_dir/hosted.sh" "$@"
