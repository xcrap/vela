# Sourced after the host has prepared its seed compiler. An explicit
# bootstrap always uses the seed, including during automatic refresh.
case "${VELA_STAGE:-0}" in
    0) ;;
    1|2)
        if [ "${1-}" != bootstrap ]; then
            front=$root/packages/vela/bootstrap
            stage_driver=$build/vela-bootstrap
            if [ "$VELA_STAGE" = 2 ]; then stage_driver=$build/vela-stage2; fi
            for input in "$driver" "$front"/*.vel "$front"/*.py "$front"/*.rs "$front"/*.sh \
                         "$root"/packages/vela/src/parse/lexer/*.rs "$root/vela" \
                         "$root"/packages/vela/src/*.[ch] "$root"/packages/vela/src/runtime/*.[ch] \
                         "$root"/packages/vela-*/src/*.[ch]; do
                if [ ! -x "$stage_driver" ] || [ "$input" -nt "$stage_driver" ]; then
                    case "${1-}:${3-}" in
                        build:--no-foreign|run:--no-foreign)
                            echo "The requested bootstrap stage is stale. --no-foreign will not rebuild it." >&2
                            exit 1 ;;
                    esac
                    VELA_DRIVER=reference VELA_STAGE=0 "$root/vela" bootstrap >&2
                    break
                fi
            done
            driver=$stage_driver
        fi
        ;;
    *) echo "Use VELA_STAGE=0 for the seed or VELA_STAGE=1 or 2 for the Vela modules." >&2; exit 1 ;;
esac
