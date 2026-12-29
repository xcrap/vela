#!/bin/sh
# Native ARM64 and x86-64 GNU/Linux driver. Hosted programs use the C runtime.
set -eu
root=$1
shift
build=$root/.build
src=$root/packages/vela/src
driver=$build/vela-linux
mkdir -p "$build"
for source in "$src"/*.rs "$src"/*/*.rs "$src"/parse/lexer/*.rs "$src"/inspect/*.txt "$root"/docs/primer.md "$src"/*.s "$src"/x86/*.s "$src"/x86/*.h "$src"/freestanding/*.s "$src"/vela.h "$src"/runtime/*.vel "$root"/packages/vela-http/pure/*.vel "$root"/packages/vela-*/src/*.vel "$0"; do
    if [ ! -x "$driver" ] || [ "$source" -nt "$driver" ]; then
        stage=$(mktemp -d "$build/linux.XXXXXXXX")
        trap 'rm -rf "$stage"' EXIT
        # Changes made during compilation must invalidate the next invocation.
        touch "$stage/started"
        cc -x assembler-with-cpp -D_vela_scan_word=vela_scan_word -D_vela_scan_trivia=vela_scan_trivia \
            -c "$src/scan.s" -o "$stage/scan.o"
        rustc --edition 2021 -O -C "link-arg=$stage/scan.o" -C link-arg=-Wl,-z,noexecstack \
            "$src/main.rs" -o "$stage/driver"
        touch -r "$stage/started" "$stage/driver"
        mv "$stage/driver" "$driver"
        rm -rf "$stage"
        trap - EXIT
        break
    fi
done
. "$root/packages/vela/bootstrap/select.sh"
case "${1-}" in
    bootstrap)
        [ "$#" -eq 1 ] || { echo "usage: ./vela bootstrap" >&2; exit 1; }
        exec sh "$root/packages/vela/bootstrap/linux.sh" "$root"
        ;;
    test)
        if [ "$(uname -m)" = x86_64 ]; then
            echo "Linux x86-64 integration tests"
            for test in x86 x86_callbacks x86_integer x86_arith x86_integer_loops x86_bitsets x86_scaled x86_folds x86_rows scanning lifetimes owned_buffers vectors blobs blob_files float_buffers byte_views nested_records loop_control callbacks closures typed_results network workers reactor jobs wasm; do
                python3 -B "$root/packages/vela/tests/$test.py"
            done
            exit 0
        fi
        echo "Linux ARM64 integration tests"
        if [ "${VELA_STAGE:-0}" = 2 ]; then python3 -B "$root/packages/vela/tests/rebuild.py"; fi
        for test in freestanding lifetimes owned_buffers vectors managed_text blobs blob_files crashes network workers reactor jobs float_buffers byte_views nested_records loop_control wasm; do
            path=$root/packages/vela/tests/$test.py
            if [ -f "$path" ]; then python3 "$path"; fi
        done
        python3 "$root/packages/vela/tests/packages.py" Packages.test_discovery Packages.test_discovery_order_and_file_types
        for suite in http client client_ops transfer server direct_ops content websocket ws_ops modern concurrent_ops interop host_client host_server https_proxy certificate_paths p384_sign cert_fetch ocsp early_data tls_resumption session_reuse h1_increment h2_increment h3_increment; do
            python3 "$root/packages/vela-http/tests/$suite.py"
        done
        # These wait for timeouts more than they compute, so run a few together.
        security="security_supervisor security_tls_protocol security_slow_clients security_certificates security_quic_admission security_rsa security_h2_server security_clients security_crypto"
        if python3 -c "import aioquic" >/dev/null 2>&1; then
            for suite in h3_reuse quic_limits quic_recovery quic_migration qpack_interop early_interop; do
                python3 "$root/packages/vela-http/tests/$suite.py"
            done
            security="$security hostile security_h3_streams security_quic_core"
        else
            echo "skipped: h3_reuse, quic_limits, quic_recovery, quic_migration, qpack_interop, early_interop, hostile, security_h3_streams, security_quic_core need aioquic"
        fi
        printf '%s\n' $security | xargs -P 3 -I % python3 "$root/packages/vela-http/tests/%.py"
        python3 "$root/packages/vela-http/tests/static_api.py"
        python3 -B "$root/packages/vela-web/ci.py" --portable-only
        "$root/vela" web test "$root/packages/vela-web/example" --native
        exec "$root/vela" web test "$root/packages/vela-web/example" --native --workers 4
        ;;
    verify|bench)
        if [ "$(uname -m)" = x86_64 ]; then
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
