# Incremental standalone checks. Resolve the real module graph on every
# invocation. Only an identical flattened input skips the compiler.
# For edits, the compiler validates each reusable body against the
# ordered interface and a previous successful check.
cache_file=
cache_key=
previous_test=
test_digest=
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
            for file in "$root"/tools/darwin/native/*.s "$root"/packages/vela-json/src/arm64/*.s; do
                if [ -f "$file" ]; then cache_sha "$file" || exit 1; fi
            done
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
    IFS=' ' read -r stored value <"$stage/result" || return 1
    if [ "$cmd" = test-source ]; then
        case "$value" in ''|*[!0-9a-f]*) return 1 ;; esac
        [ "${#value}" = 64 ] || return 1
        previous_test=$value
    else
        case "$value" in ''|*[!0-9]*) return 1 ;; esac
    fi
    if [ "$stored" = "$cache_key" ]; then
        if [ "${VELA_INCREMENTAL-}" = trace ]; then echo "cache hit  $input" >&2; fi
        if [ "$cmd" = test-source ]; then printf 'unchanged  %s\n' "$input"
        elif [ "$json" = yes ]; then printf '{"ok":true,"functions":%s}\n' "$value"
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
# Only consult reachability after the compiler has successfully checked
# and lowered every function. Invalid unused bodies still fail the test.
cache_test_plan() {
    line=$(tail -n 1 "$stage/program.s" | grep -E '^// test-input [0-9a-f]{64}$') || {
        cache_file=
        return 0
    }
    test_digest=${line##* }
    if [ "$test_digest" = "$previous_test" ]; then
        # The new full-input key can now take the exact hit path as well.
        cache_store
        if [ "${VELA_INCREMENTAL-}" = trace ]; then echo "test inputs unchanged  $input" >&2; fi
        printf 'unchanged  %s\n' "$input"
        exit 0
    fi
}
cache_store() {
    [ -n "$cache_file" ] || return 0
    value=0
    if [ "$cmd" = test-source ]; then
        [ -n "$test_digest" ] || return 0
        value=$test_digest
    elif [ "$json" = yes ]; then
        response=$(tail -n 1 "$stage/program.s") || return 0
        value=${response##*:}
        value=${value%\}}
        case "$value" in ''|*[!0-9]*) return 0 ;; esac
        [ "$response" = "{\"ok\":true,\"functions\":$value}" ] || return 0
    fi
    printf '%s %s\n' "$cache_key" "$value" >"$stage/result" || return 0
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
