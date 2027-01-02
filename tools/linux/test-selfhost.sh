#!/bin/sh
# Exercise the self-hosted tools independently from the reference driver.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
cd "$root"
unset VELA_STAGE VELA_LINKER VELA_COMPARE_SEED
export VELA_DRIVER=self-hosted
export QEMU_LD_PREFIX=/
core=packages/vela/bootstrap/core
if [ "$(uname -m)" = x86_64 ] && [ "${VELA_REFERENCE_ARM64:-0}" != 1 ]; then
    sh "$core/build.sh" --x86-64 snapshot
    python3 -B packages/vela/native/x86linux_test.py
    python3 -B packages/vela/native/x86integer_test.py InPlace
    python3 -B packages/vela/native/x86comparison_test.py
    python3 -B packages/vela/native/x86memory_test.py
    python3 -B packages/vela/native/x86row_test.py
    python3 -B packages/vela/native/x86loop_test.py
    python3 -B packages/vela/native/x86choose_test.py
    python3 -B packages/vela/native/x86indexed_test.py
    python3 -B packages/vela/native/x86fill_test.py
    python3 -B packages/vela/native/x86reuse_test.py
    python3 -B packages/vela/native/x86float_test.py
    python3 -B packages/vela/native/x86arena_test.py
    python3 -B packages/vela/native/x86vector_test.py
    python3 -B packages/vela/native/x86json_test.py
    python3 -B packages/vela/native/x86quote_test.py
    python3 -B packages/vela-json/tests/compact_test.py
    python3 -B packages/vela/native/x86writer_test.py
    python3 -B packages/vela/native/x86validate_test.py
    python3 -B packages/vela/native/x86unicode_test.py
    python3 -B packages/vela/native/x86parsefloat_test.py
    python3 -B packages/vela/native/x86flat_test.py
    python3 -B packages/vela/native/x86rowsdecimal_test.py
    python3 -B packages/vela/native/x86sort_test.py
    python3 -B packages/vela/tests/scanning.py Scanning.test_integer_prefixes Scanning.test_scan_types_and_index Scanning.test_equal_borrows_and_compares_complete_buffers
    python3 -B packages/vela/tests/byte_ops.py ByteOps.test_search_candidates ByteOps.test_unsigned
    if command -v as >/dev/null 2>&1 && command -v ld >/dev/null 2>&1; then
        python3 -B tools/linux/bridge_test.py
        python3 -B tools/linux/native_test.py
    fi
else
    sh "$core/build.sh" snapshot
fi
python3 -B "$core/test.py"
for suite in modules project constant freestanding decimal lowering records record_buffers packed32 system app_ports scan_text pair_return builder local_text prefix_text append_text sum divide overwrite vector_growth word_sort line_lengths scan_fast fast_paths runtime_fast values arena files linux services bundle injection symbols diagnostic iteration inspection incremental modelcheck last_word taskgroup native_calls optimize loop register_loop protocol selfhost; do
    python3 -B "$core/${suite}_test.py"
done
python3 -B packages/vela/tests/derive.py
python3 -B packages/vela-json/tests/portable_test.py
for suite in managed_services managed_sockets managed_workers; do
    python3 -B "packages/vela/tests/$suite.py"
done
http=packages/vela-http/tests
set -- http host_server concurrent_ops host_client endurance
# OpenSSL and aioquic are independent loopback peers only.
if command -v openssl >/dev/null 2>&1; then
    set -- "$@" tls_resumption
    if python3 -B -c "import aioquic, pylsqpack" >/dev/null 2>&1; then
        set -- "$@" h3_trailers h3_endurance
    else
        echo "skipped: h3_trailers and h3_endurance need aioquic and pylsqpack"
    fi
else
    echo "skipped: tls_resumption, h3_trailers and h3_endurance need OpenSSL"
fi
case "$(uname -m):${VELA_REFERENCE_ARM64:-0}" in
    aarch64:*|arm64:*|x86_64:0)
        python3 -B "$http/arm64.py" --native "$@" ;;
    *) python3 -B "$http/arm64.py" "$@" ;;
esac
printf '%s\n' 'Linux self-hosted checks passed'
