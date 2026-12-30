# Incremental standalone checks. Resolve the real module graph on every
# invocation. Only an identical flattened input skips the compiler.
# For edits, the compiler validates each reusable body against the
# ordered interface and a previous successful check.
cache_file=
cache_key=
cache_sha() {
    if [ "$target" = arm64-apple-darwin ]; then shasum -a 256 "$@"
    else sha256sum "$@"; fi
}
cache_inputs() (
    cd "$stage" || exit 1
    printf '%s\n' "vela-check-2" "$target" "$cmd" "$json"
    cache_sha vela-core || exit 1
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
# Bind both the exact input key and the stored result to the same pinned
# compiler and options. Hash relative names so temporary paths never matter.
cache_digest() (
    cd "$stage" || exit 1
    cache_sha context "$1" >pair || exit 1
    cache_sha <pair
)
cache_restore() {
    # Read the checksum and payload from one open file. Another command
    # can replace the cache entry without mixing the two generations.
    IFS= read -r checksum || return 1
    cat >"$stage/result" || return 1
    sum=$(cache_digest result) || return 1
    [ "$checksum" = "${sum%% *}" ] || return 1
    IFS=' ' read -r stored count <"$stage/result" || return 1
    case "$count" in ''|*[!0-9]*) return 1 ;; esac
    if [ "$stored" = "$cache_key" ]; then
        if [ "${VELA_INCREMENTAL-}" = trace ]; then echo "cache hit  $input" >&2; fi
        if [ "$cmd" = test-source ]; then printf 'unchanged  %s\n' "$input"
        elif [ "$json" = yes ]; then printf '{"ok":true,"functions":%s}\n' "$count"
        else printf 'OK  %s\n' "$input"; fi
        exit 0
    fi
    if [ "$cmd" = check ]; then
        tail -n +2 "$stage/result" >"$stage/bodies" && mv "$stage/bodies" "$stage/previous"
    fi
}
cache_lookup() {
    if [ "${VELA_INCREMENTAL-}" = 0 ]; then return 0; fi
    # Keep one small result per entry and mode. Never persist program text,
    # diagnostics or test output. Missing hash tools just disable reuse.
    slot=$(printf '%s\0' "$cmd" "$json" "$PWD" "$entry" | cache_sha) || return 0
    slot=${slot%% *}
    cache_inputs >"$stage/context" || return 0
    sum=$(cache_digest program.vel) || return 0
    cache_key=${sum%% *}
    cache_dir=$bin/incremental
    if [ -L "$cache_dir" ] || ! mkdir -p "$cache_dir"; then return 0; fi
    cache_file=$cache_dir/$slot
    if [ -L "$cache_file" ] || { [ -e "$cache_file" ] && [ ! -f "$cache_file" ]; }; then
        cache_file=
        return 0
    fi
    if [ "$cmd" = check ]; then : >"$stage/previous"; fi
    if [ "${VELA_INCREMENTAL-}" != refresh ] && [ -f "$cache_file" ] && [ ! -L "$cache_file" ]; then
        cache_restore <"$cache_file" || :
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
    printf '%s %s\n' "$cache_key" "$count" >"$stage/result" || return 0
    if [ "$cmd" = check ]; then
        if [ "${VELA_INCREMENTAL-}" = trace ]; then
            grep -E '^bodies checked [0-9]+ reused [0-9]+$' "$stage/program.s" >&2 || :
        fi
        grep -E '^cache [0-9a-f]{64}$' "$stage/program.s" >>"$stage/result" || return 0
    fi
    sum=$(cache_digest result) || return 0
    printf '%s\n' "${sum%% *}" >"$stage/success" || return 0
    cat "$stage/result" >>"$stage/success" || return 0
    mv -f "$stage/success" "$cache_file" || :
}
