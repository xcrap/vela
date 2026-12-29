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
        exec sh "$core_dir/build.sh" rebuild ;;
    check|asm|build|run)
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
        if [ "$(uname -m)" = x86_64 ] && [ "${VELA_DRIVER-default}" != self-hosted ] && [ "${VELA_REFERENCE_ARM64:-0}" != 1 ]; then arch=x86_64; fi
        printf 'vela 0.8.0-rc.6 (%s Linux)\n' "$arch"
        exit 0 ;;
    check|asm)
        # Structured diagnostics and other inspection modes still need
        # the reference driver.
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
                    *) return 0 ;;
                esac ;;
            *) return 0 ;;
        esac ;;
esac
[ "$#" -ge 2 ] || return 0
# Preserve native x86-64 builds for other projects. HTTP and explicit
# ARM64 builds use the static toolchain, also available for any project
# through --self-hosted or VELA_DRIVER=self-hosted.
if [ "$(uname -m)" = x86_64 ] && [ "${VELA_DRIVER-default}" != self-hosted ] &&
   [ "${VELA_REFERENCE_ARM64:-0}" != 1 ] && [ "${3-}" != --target ]; then
    if [ ! -f "$2" ] || ! grep -Eq '^[[:space:]]*import[[:space:]]+http([^[:alnum:]_]|$)' -- "$2"; then
        return 0
    fi
fi
# A direct database import explicitly requests the SQLite adapter.
# --self-hosted and --no-foreign above always refuse that adapter.
if [ -f "$2" ] && grep -Eq '^[[:space:]]*import[[:space:]]+sqlite([^[:alnum:]_]|$)' -- "$2"; then
    return 0
fi
exec sh "$core_dir/hosted.sh" "$@"
