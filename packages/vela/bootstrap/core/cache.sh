# Incremental standalone checks. Resolve the real module graph on every
# invocation. Only a successful check of the identical flattened input
# under the same compiler can skip type checking and lowering.
cache_file=
cache_key=
cache_sha() {
    if [ "$target" = arm64-apple-darwin ]; then shasum -a 256 "$@"
    else sha256sum "$@"; fi
}
cache_inputs() (
    cd "$stage" || exit 1
    printf '%s\n' "vela-check-1" "$target" "$cmd" "$json"
    cache_sha program.vel vela-core || exit 1
    if [ "$cmd" = test-source ]; then
        cache_sha vela-optimize || exit 1
        if [ "$target" = arm64-apple-darwin ]; then
            cache_sha vela-darwin "$root"/tools/darwin/bootstrap.sh "$root"/tools/darwin/abi.s \
                "$root"/tools/darwin/services.s \
                "$here"/*.s "$root/packages/vela/src/hostsys_darwin.s" || exit 1
            if [ -f "$root/tools/darwin/utf8.s" ]; then
                cache_sha "$root/tools/darwin/utf8.s" || exit 1
            fi
        else
            cache_sha vela-core-link kernel.s || exit 1
        fi
    fi
)
cache_lookup() {
    if [ "${VELA_INCREMENTAL-}" = 0 ]; then return 0; fi
    # Keep one small result per entry and mode. Never persist program text,
    # diagnostics or test output. Missing hash tools just disable reuse.
    slot=$(printf '%s\0' "$cmd" "$json" "$PWD" "$entry" | cache_sha) || return 0
    slot=${slot%% *}
    cache_inputs >"$stage/inputs" || return 0
    sum=$(cache_sha <"$stage/inputs") || return 0
    cache_key=${sum%% *}
    cache_dir=$bin/incremental
    if [ -L "$cache_dir" ] || ! mkdir -p "$cache_dir"; then return 0; fi
    cache_file=$cache_dir/$slot
    if [ -L "$cache_file" ] || { [ -e "$cache_file" ] && [ ! -f "$cache_file" ]; }; then
        cache_file=
        return 0
    fi
    if [ "${VELA_INCREMENTAL-}" != refresh ] && [ -f "$cache_file" ] && [ ! -L "$cache_file" ] &&
        IFS=' ' read -r stored count <"$cache_file" && [ "$stored" = "$cache_key" ]; then
        case "$count" in
            ''|*[!0-9]*) ;;
            *)
                if [ "${VELA_INCREMENTAL-}" = trace ]; then echo "cache hit  $input" >&2; fi
                if [ "$cmd" = test-source ]; then printf 'unchanged  %s\n' "$input"
                elif [ "$json" = yes ]; then printf '{"ok":true,"functions":%s}\n' "$count"
                else printf 'OK  %s\n' "$input"; fi
                exit 0 ;;
        esac
    fi
    if [ "$cmd" = test-source ]; then
        # A forced rerun that fails must invalidate the last success.
        : >"$stage/pending" && mv -f "$stage/pending" "$cache_file" || cache_file=
    fi
    if [ "${VELA_INCREMENTAL-}" = trace ]; then echo "cache miss  $input" >&2; fi
}
cache_store() {
    [ -n "$cache_file" ] || return 0
    count=0
    if [ "$json" = yes ]; then
        response=$(tail -n 1 "$stage/program.s") || return 0
        count=${response##*:}
        count=${count%\}}
        case "$count" in ''|*[!0-9]*) return 0 ;; esac
        [ "$response" = "{\"ok\":true,\"functions\":$count}" ] || return 0
    fi
    printf '%s %s\n' "$cache_key" "$count" >"$stage/success" || return 0
    mv -f "$stage/success" "$cache_file" || :
}
