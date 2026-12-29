#!/bin/sh
# Linux host, AArch64 output. Keep the seed build separate from program links.
set -eu
root=$1
shift
build=$root/.build
src=$root/packages/vela/src
driver=$build/vela-linux
machine=$(uname -m)

# Track only files the seed actually embeds. Editing a test, sample or
# unbundled Vela module must not start a new Rust compilation.
stale() {
    [ -x "$driver" ] && [ -s "$driver.deps" ] || return 0
    [ "$0" -nt "$driver" ] && return 0
    [ "$root/packages/vela/bootstrap/depinfo.awk" -nt "$driver" ] && return 0
    while IFS= read -r source; do
        [ -f "$source" ] && [ ! "$source" -nt "$driver" ] || return 0
    done < "$driver.deps"
    return 1
}

prepare() (
    # A test runner and an editor can arrive together on a fresh checkout.
    flock 9
    stale || exit 0
    stage=$(mktemp -d "$build/linux.XXXXXXXX")
    trap 'rm -rf "$stage"' EXIT
    touch "$stage/started"
    if [ "$machine" = x86_64 ]; then
        scanner="$src/x86/scan.s"
        sed 's,//.*$,,' "$scanner" | as -o "$stage/scan.o"
    else
        scanner="$src/scan.s"
        sed 's/_vela_scan_/vela_scan_/g' "$scanner" > "$stage/scan.s"
        as "$stage/scan.s" -o "$stage/scan.o"
    fi
    rustc --edition 2021 -O -C "link-arg=$stage/scan.o" -C link-arg=-Wl,-z,noexecstack \
        "$src/main.rs" --emit "dep-info=$stage/driver.d,link=$stage/driver"
    {
        printf '%s\n' "$scanner"
        awk -v all_inputs=1 -f "$root/packages/vela/bootstrap/depinfo.awk" "$stage/driver.d"
    } > "$stage/deps"
    touch -r "$stage/started" "$stage/driver"
    mv "$stage/deps" "$driver.deps"
    mv "$stage/driver" "$driver"
)
if stale; then
    case "${1-}:${3-}" in
        build:--no-foreign|run:--no-foreign)
            echo "The Linux seed needs rebuilding. --no-foreign will not invoke rustc." >&2
            exit 1 ;;
    esac
    mkdir -p "$build"
    prepare 9>"$build/linux.lock"
fi
# Only this launcher knows where it installed its trusted tools. Never
# search a source directory for an executable. The seed can also run
# detached, or link a fresh assembler before there is an installed one.
unset VELA_INSTALLED_LINKER
case "${1-}" in
    build|run)
        if [ -x "$build/vela-link" ] && [ -z "${VELA_LINKER+x}" ]; then
            export VELA_INSTALLED_LINKER="$build/vela-link"
        fi ;;
esac
. "$root/packages/vela/bootstrap/select.sh"
case "${1-}" in
    bootstrap-link)
        [ "$#" -eq 1 ] || { echo "usage: ./vela bootstrap-link" >&2; exit 1; }
        export VELA_REFERENCE_ARM64=1
        exec sh "$root/tools/linux/bootstrap-link.sh" "$root" "$driver" ;;
    bootstrap)
        [ "$#" -eq 1 ] || { echo "usage: ./vela bootstrap" >&2; exit 1; }
        exec sh "$root/packages/vela/bootstrap/linux.sh" "$root"
        ;;
    test)
        http="http client client_ops transfer server direct_ops content websocket ws_ops modern concurrent_ops interop host_client host_server endurance https_proxy certificate_paths p384_sign cert_fetch ocsp early_data tls_resumption session_reuse h1_increment h2_increment h3_increment"
        quic="h3_reuse h3_trailers h3_endurance quic_limits quic_recovery quic_migration qpack_interop early_interop"
        if [ "$machine" = x86_64 ]; then
            if [ "$#" = 1 ]; then
                export VELA_DRIVER=reference
                echo "Linux x86-64 integration tests"
                for test in x86 x86_callbacks x86_integer x86_arith x86_integer_loops x86_bitsets x86_scaled x86_folds x86_rows scanning lifetimes owned_buffers vectors blobs blob_files float_buffers byte_views nested_records loop_control callbacks closures typed_results network workers reactor jobs wasm; do
                    python3 -B "$root/packages/vela/tests/$test.py"
                done
                exit 0
            fi
            if [ "$#" != 2 ] || [ "$2" != --arm64 ]; then
                echo "usage: ./vela test [--self-hosted|--arm64]" >&2
                exit 1
            fi
            export VELA_REFERENCE_ARM64=1 QEMU_LD_PREFIX=/
            echo "Linux x86-64 cross-host tests (ARM64 HTTP under qemu-aarch64)"
            tests=$root/packages/vela-http/tests
            python3 -B "$root/packages/vela/tests/managed_services.py"
            python3 -B "$root/packages/vela/tests/managed_sockets.py"
            python3 -B "$root/packages/vela/tests/managed_workers.py"
            python3 -B "$root/packages/vela/tests/vela_link.py"
            python3 -B "$root/packages/vela/tests/hosted_http.py"
            python3 -B "$tests/static_api.py"
            if python3 -c "import aioquic" >/dev/null 2>&1; then
                python3 -B "$tests/pure.py" --interop
            else
                echo "skipped: independent QUIC tests need aioquic"
                quic=""
                python3 -B "$tests/pure.py"
            fi
            exec python3 -B "$tests/arm64.py" $http $quic
        fi
        echo "Linux ARM64 integration tests"
        if [ "${VELA_STAGE:-0}" = 2 ]; then python3 -B "$root/packages/vela/tests/rebuild.py"; fi
        for test in managed_services managed_sockets managed_workers vela_link hosted_http freestanding lifetimes owned_buffers vectors managed_text blobs blob_files crashes network workers reactor jobs float_buffers byte_views nested_records loop_control wasm; do
            path=$root/packages/vela/tests/$test.py
            if [ -f "$path" ]; then python3 "$path"; fi
        done
        python3 "$root/packages/vela/tests/packages.py" Packages.test_discovery Packages.test_discovery_order_and_file_types
        for suite in $http; do
            python3 "$root/packages/vela-http/tests/$suite.py"
        done
        # These wait for timeouts more than they compute, so run a few together.
        security="security_supervisor security_tls_protocol security_slow_clients security_certificates security_quic_admission security_rsa security_h2_server security_clients security_crypto"
        if python3 -c "import aioquic" >/dev/null 2>&1; then
            for suite in $quic; do
                python3 "$root/packages/vela-http/tests/$suite.py"
            done
            security="$security hostile security_h3_streams security_quic_core"
        else
            echo "skipped: h3_reuse, h3_trailers, h3_endurance, quic_limits, quic_recovery, quic_migration, qpack_interop, early_interop, hostile, security_h3_streams, security_quic_core need aioquic"
        fi
        printf '%s\n' $security | xargs -P 3 -I % python3 "$root/packages/vela-http/tests/%.py"
        python3 "$root/packages/vela-http/tests/static_api.py"
        python3 -B "$root/packages/vela-web/ci.py" --portable-only
        "$root/vela" web test "$root/packages/vela-web/example" --native
        exec "$root/vela" web test "$root/packages/vela-web/example" --native --workers 4
        ;;
    verify|bench)
        if [ "$(uname -m)" = x86_64 ]; then
            export VELA_DRIVER=reference
            command=$1
            shift
            if [ "$command" = verify ]; then
                "$root/vela" test
                set -- --strict "$@"
            fi
            exec python3 -B "$root/bench/run.py" "$@"
        fi
        echo "The comparative benchmark harness requires Apple Silicon macOS or Linux x86-64." >&2
        exit 1 ;;
    tokens)
        shift
        exec "$driver" run "$root/apps/vela-tokens/report.vel" -- "$@" ;;
    web) shift; exec python3 "$root/packages/vela-web/cli.py" "$@" ;;
    agent) shift; exec python3 "$root/tools/agent.py" "$@" ;;
    *) exec "$driver" "$@" ;;
esac
