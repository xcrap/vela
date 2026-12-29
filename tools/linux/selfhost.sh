#!/bin/sh
# Run before the reference compiler's freshness check. Only fall through
# when the caller asked for another driver, target or kind of project.
core_dir=$root/packages/vela/bootstrap/core
case "${1-}" in
    bootstrap-core)
        [ "$#" = 1 ] || { echo "usage: ./vela bootstrap-core" >&2; exit 1; }
        exec sh "$core_dir/build.sh" rebuild ;;
    check|asm|build|run)
        if [ "${3-}" = --self-hosted ]; then
            exec sh "$core_dir/hosted.sh" "$@"
        fi
        case "${VELA_STAGE:-0}:${VELA_LINKER+x}:$1" in
            0::build|0::run) ;;
            *) return 0 ;;
        esac
        imports=http
        case "${3-}" in
            ''|-o|--) ;;
            --no-foreign) imports='(http|net)' ;;
            --target)
                # A hosted target by itself has the same ABI as the
                # default. Leave sysroots and native links to the driver.
                case "$1:${4-}:${5-}" in
                    build:aarch64-linux-gnu:|build:aarch64-linux-gnu:-o) ;;
                    *) return 0 ;;
                esac ;;
            *) return 0 ;;
        esac
        if [ -f "${2-}" ] && grep -Eq "^[[:space:]]*import[[:space:]]+$imports([^[:alnum:]_]|$)" -- "$2"; then
            exec sh "$core_dir/hosted.sh" "$@"
        fi ;;
esac
