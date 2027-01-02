# Historical compiler and compatibility suites. Sourced only by the workspace launcher.
export PATH="$PATH:$HOME/.cargo/bin:$HOME/Library/Developer/Blood/bin:/opt/homebrew/opt/lld@22/bin"
# These sources are compiled into the driver, including for a standalone file.
require_source() {
    if [ ! -f "$root/$1" ]; then
        printf 'Missing %s. In %s run git submodule update --init --recursive\n' "$1" "$root" >&2
        exit 1
    fi
}
require_source packages/vela-http/src/http.vel
host=$(uname -sm)
# Only Darwin embeds the SQLite C adapter into the compiler. Linux reads
# it when a build explicitly requests the database runtime.
if [ "$host" = "Darwin arm64" ]; then require_source packages/vela-sqlite/src/sqlite.c; fi
require_source packages/vela-ui/src/ui.vel
case "${1-}" in
    web) require_source packages/vela-web/cli.py ;;
    tokens) require_source apps/vela-tokens/report.vel ;;
    bootstrap|rebuild)
        require_source apps/vela-expenses/main.vel
        require_source apps/vela-tokens/main.vel
        ;;
    test|verify)
        require_source packages/vela-web/ci.py
        for app in balance dashboard expenses fanout httpbench ledger manifest netbench textstat tokens; do
            require_source "apps/vela-$app/main.vel"
        done
        ;;
esac
# This command must not enter the ordinary rustc refresh path. The saved
# host is checked by content, even after copying a checkout or changing mtimes.
if [ "${1-}" = rebuild ]; then
    [ "$#" -eq 1 ] || { echo "usage: ./vela rebuild" >&2; exit 1; }
    exec python3 -B "$compiler/bootstrap/cycle.py"
fi
if [ "$host" = "Linux aarch64" ] || [ "$host" = "Linux x86_64" ]; then
    exec sh "$root/tools/linux/driver.sh" "$root" "$@"
fi
if [ "$host" != "Darwin arm64" ]; then
    echo "This prototype requires Apple Silicon or a Linux ARM64 or x86-64 host." >&2
    exit 1
fi

compile_driver() {
    mkdir -p "$build"
    staging=$(mktemp -d "$build/stage.XXXXXXXX")
    trap 'rm -rf "$staging"; if [ -n "${lock:-}" ]; then rm -f "$lock"; fi' EXIT
    # Changes made during compilation must invalidate the next invocation.
    touch "$staging/started"
    if [ "${1-}" = --bootstrap ]; then
        # Pin the selected inode before another client can replace the seed
        # for a different Darwin deployment target. Probes run after unlock.
        ln "$build/vela" "$staging/seed"
        rm -f "$lock"
        unset lock
        # Fingerprint source files before Clang embeds any of them.
        python3 -B "$compiler/bootstrap/host.py" "$staging"
    else
        /usr/bin/clang -arch arm64 -c "$source_dir/scan.s" -o "$staging/scan.o"
        set -- -C "link-arg=$staging/scan.o" "$@"
    fi
    export VX_RUNTIME="$staging"
    # Each runtime variant has private outputs. Reap every assembler before
    # inspecting symbols or clearing the staging directory, even on failure.
    jobs=
    for package in core db server dbserver; do
        (
            /usr/bin/clang -arch arm64 -O3 -S -D"VX_${package}" "$source_dir/core.c" -o "$staging/$package.s" &&
            /usr/bin/clang -arch arm64 -c "$staging/$package.s" -o "$staging/$package.o"
        ) &
        jobs="$jobs $!"
    done
    failed=0
    for pid in $jobs; do
        wait "$pid" || failed=1
    done
    if [ "$failed" != 0 ]; then return 1; fi
    # Collect C helper and library symbols once, outside the compiler hot path.
    LC_ALL=C awk -F '[^a-zA-Z0-9_]+' '{for (i=1;i<=NF;i++) if ($i ~ /^_./) print substr($i,2)}' \
        "$staging"/*.s | LC_ALL=C sort -u > "$staging/symbols"
    if [ "${1-}" = --bootstrap ]; then
        python3 -B "$compiler/bootstrap/rebuild.py" "$staging/seed" "$staging"
        return
    fi
    # The dep-info lists every file rustc read, including embedded package sources.
    rustc --edition 2021 -O "$source_dir/main.rs" "$@" \
        --emit "dep-info=$staging/driver.d,link=$staging/driver"
}
# Clang embeds its Darwin target in every runtime variant. Bootstrap
# must compare against a seed built with the same target and SDK.
if [ "$(uname -s)" = Darwin ]; then
    export MACOSX_DEPLOYMENT_TARGET=${MACOSX_DEPLOYMENT_TARGET:-11.0}
fi
darwin_key="macos=${MACOSX_DEPLOYMENT_TARGET-} sdk=${SDKROOT-} developer=${DEVELOPER_DIR-}"
compiler_stale() {
    [ -x "$build/vela" ] || return 0
    for source in "$source_dir"/*.rs "$source_dir"/*/*.rs "$source_dir"/parse/lexer/*.rs \
        "$source_dir"/*.s "$source_dir"/freestanding/*.s "$source_dir"/*.c "$source_dir"/*.h \
        "$source_dir"/runtime/*.c "$source_dir"/runtime/*.h "$packages"/vela-*/src/*.c \
        "$packages"/vela-*/src/*.h "$root/vela" "$compiler/bootstrap/depinfo.awk"; do
        if [ "$source" -nt "$build/vela" ]; then return 0; fi
    done
    [ -s "$build/vela.deps" ] || return 0
    {
        IFS= read -r cached_key || return 0
        [ "$darwin_key" = "$cached_key" ] || return 0
        found=
        while IFS= read -r source; do
            if [ ! -e "$source" ] || [ "$source" -nt "$build/vela" ]; then return 0; fi
            found=1
        done
        [ -n "$found" ] || return 0
    } < "$build/vela.deps"
    return 1
}
if [ "${1-}" = bootstrap ] || compiler_stale; then
    case "${1-}:${3-}" in
        build:--no-foreign|run:--no-foreign)
            echo "The Darwin seed needs rebuilding. --no-foreign will not invoke clang or rustc." >&2
            exit 1 ;;
    esac
    mkdir -p "$build"
    if [ "${1-}" = tokens ] && [ -t 0 ] && [ -t 1 ]; then
        printf 'Preparing the Vela compiler…\n' >&2
    fi
    # Parallel editor, MCP and test clients share one compiler rebuild.
    lock="$build/compiler.lock"
    until /usr/bin/shlock -f "$lock" -p "$$"; do sleep 0.1; done
    trap 'rm -f "$lock"' EXIT
    if compiler_stale; then
        compile_driver
        printf '%s\n' "$darwin_key" > "$staging/deps"
        awk -f "$compiler/bootstrap/depinfo.awk" "$staging/driver.d" >> "$staging/deps"
        touch -r "$staging/started" "$staging/driver"
        mv -f "$staging/deps" "$build/vela.deps"
        mv -f "$staging/driver" "$build/vela"
        rm -rf "$staging"
    fi
    if [ "${1-}" = bootstrap ]; then
        [ "$#" -eq 1 ] || { echo "usage: ./vela bootstrap" >&2; exit 1; }
        compile_driver --bootstrap
        exit 0
    fi
    rm -f "$lock"
    unset lock
    trap - EXIT
fi
driver=$build/vela
. "$root/packages/vela/bootstrap/select.sh"
case "${1-}" in
    test|verify)
        export VELA_DRIVER=legacy
        mode=$1
        shift
        if [ "$mode" = verify ]; then
            sh "$root/tools/mac-http-tests.sh" --identity
        fi
        compile_driver --test
        "$staging/driver"
        python3 -B "$compiler/bootstrap/check.py" "$build/vela"
        python3 "$compiler/tests/launcher_deps.py"
        python3 -B "$compiler/tests/bootstrap_stages.py"
        if [ "${VELA_STAGE:-0}" = 2 ]; then python3 -B "$compiler/tests/rebuild.py"; fi
        python3 "$compiler/tests/language.py"
        python3 "$compiler/tests/optimizer.py"
        python3 "$compiler/tests/features.py"
        python3 "$compiler/tests/crashes.py"
        python3 "$compiler/tests/lifetimes.py"
        python3 "$compiler/tests/owned_buffers.py"
        python3 "$compiler/tests/float_buffers.py"
        python3 "$compiler/tests/nested_records.py"
        python3 "$compiler/tests/byte_views.py"
        python3 "$compiler/tests/loop_control.py"
        python3 "$compiler/tests/wasm.py"
        python3 "$compiler/tests/blobs.py"
        python3 "$compiler/tests/managed_text.py"
        python3 "$compiler/tests/blob_files.py"
        python3 "$compiler/tests/typed_results.py"
        python3 "$compiler/tests/callbacks.py"
        python3 "$compiler/tests/closures.py"
        python3 "$compiler/tests/vectors.py"
        python3 "$compiler/tests/rows.py"
        python3 "$compiler/tests/lists.py"
        python3 "$compiler/tests/byte_ops.py"
        python3 "$compiler/tests/formatting.py"
        python3 "$compiler/tests/loop_transforms.py"
        python3 "$compiler/tests/modules.py"
        python3 "$compiler/tests/agents.py"
        python3 "$compiler/tests/brief.py"
        python3 "$compiler/tests/primer.py"
        python3 "$compiler/tests/diagnostics.py"
        python3 "$compiler/tests/fixes.py"
        python3 "$compiler/tests/numbers.py"
        python3 "$compiler/tests/names.py"
        python3 "$compiler/tests/word_loops.py"
        python3 "$compiler/tests/small_calls.py"
        python3 "$compiler/tests/explain.py"
        python3 "$compiler/tests/containers.py"
        python3 "$compiler/tests/extern.py"
        python3 "$compiler/tests/freestanding.py"
        python3 "$compiler/tests/scanning.py"
        python3 "$compiler/tests/wire.py"
        python3 "$compiler/tests/packages.py"
        python3 "$compiler/tests/network.py"
        python3 "$compiler/tests/workers.py"
        python3 "$compiler/tests/reactor.py"
        python3 "$compiler/tests/jobs.py"
        python3 "$compiler/tests/linked.py"
        python3 "$packages/vela-json/tests/json_api.py"
        python3 "$packages/vela-sqlite/tests/sqlite_api.py"
        sh "$root/tools/mac-http-tests.sh" "$staging"
        python3 "$packages/vela-ui/tests/ui.py"
        python3 "$root/apps/vela-expenses/test.py"
        python3 "$tokens/test_export.py"
        python3 "$tokens/local/test.py"
        python3 -B "$tokens/local/tui_test.py"
        python3 "$root/apps/bench.py" --check --vela-only
        python3 "$root/apps/vela-httpbench/bench.py" --check --vela-only
        python3 "$root/apps/vela-httpbench/bench.py" --check --vela-only --structured
        if [ -f /opt/homebrew/opt/llhttp/include/llhttp.h ]; then
            python3 -B "$web/ci.py" --portable-only
            "$driver" check "$web/example/main.vel" --json
            "$root/vela" web test "$web/example" --native
        else
            python3 "$web/test.py"
            python3 "$web/concurrent/test_cli.py"
            python3 "$web/concurrent/test_isolation.py"
            echo "Native Web preview tests skipped. Install llhttp to run them." >&2
        fi
        if [ "$mode" = verify ]; then python3 "$root/bench/run.py" --strict "$@"; fi
        ;;
    web)
        shift
        exec python3 "$web/cli.py" "$@"
        ;;
    tokens)
        shift
        exe="$build/vela-tokens"
        if [ "${VELA_STAGE:-0}" != 0 ]; then exe="$exe-stage$VELA_STAGE"; fi
        for source in "$driver" "$tokens"/*.vel "$tokens"/local/*.c "$tokens/local/build.sh"; do
            if [ ! -x "$exe" ] || [ "$source" -nt "$exe" ]; then
                if [ -t 1 ] && [ -t 0 ]; then printf 'Building Vela Tokens…\n' >&2; fi
                sh "$tokens/local/build.sh" "$driver" "$exe"
                break
            fi
        done
        exec "$exe" "$@"
        ;;
    agent)
        shift
        exec python3 "$root/tools/agent.py" "$@"
        ;;
    bench)
        export VELA_DRIVER=legacy
        shift
        exec python3 "$root/bench/run.py" "$@"
        ;;
    *) exec "$driver" "$@" ;;
esac
