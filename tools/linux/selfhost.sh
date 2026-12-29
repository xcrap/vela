#!/bin/sh
# Run before the reference compiler's freshness check. Only fall through
# when the caller asked for another driver, target or kind of project.
core_dir=$root/packages/vela/bootstrap/core
case "${1-}" in
    bootstrap-core)
        [ "$#" = 1 ] || { echo "usage: ./vela bootstrap-core" >&2; exit 1; }
        exec sh "$core_dir/build.sh" rebuild ;;
    build|run)
        case "${3-}" in
            --self-hosted) exec sh "$core_dir/hosted.sh" "$@" ;;
        esac
        case "${VELA_STAGE:-0}:${VELA_LINKER+x}:${3-}" in
            0::|0::-o|0::--|0::--no-foreign)
                # Standalone HTTP is the default. Also cover service-only
                # applications explicitly requiring a foreign-free build.
                imports=http
                if [ "${3-}" = --no-foreign ]; then imports='(http|net)'; fi
                if [ -f "${2-}" ] && grep -Eq "^[[:space:]]*import[[:space:]]+$imports([^[:alnum:]_]|$)" -- "$2"; then
                    exec sh "$core_dir/hosted.sh" "$@"
                fi ;;
        esac ;;
esac
