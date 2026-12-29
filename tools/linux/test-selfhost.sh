#!/bin/sh
# Exercise the self-hosted tools independently from the reference driver.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
cd "$root"
unset VELA_STAGE VELA_LINKER VELA_COMPARE_SEED
export VELA_DRIVER=self-hosted
export QEMU_LD_PREFIX=/
core=packages/vela/bootstrap/core
sh "$core/build.sh" snapshot
python3 -B "$core/test.py"
for suite in modules project decimal lowering values arena files linux services bundle protocol selfhost; do
    python3 -B "$core/${suite}_test.py"
done
for suite in managed_services managed_sockets managed_workers; do
    python3 -B "packages/vela/tests/$suite.py"
done
http=packages/vela-http/tests
set -- http host_server concurrent_ops host_client endurance
# OpenSSL and aioquic are independent loopback peers only.
if command -v openssl >/dev/null 2>&1; then
    set -- "$@" tls_resumption
    if python3 -B -c "import aioquic, pylsqpack" >/dev/null 2>&1; then
        set -- "$@" h3_trailers
    else
        echo "skipped: h3_trailers needs aioquic and pylsqpack"
    fi
else
    echo "skipped: tls_resumption and h3_trailers need OpenSSL"
fi
case "$(uname -m)" in
    aarch64|arm64)
        for suite in "$@"; do python3 -B "$http/$suite.py" -v; done ;;
    *) python3 -B "$http/arm64.py" "$@" ;;
esac
printf '%s\n' 'Linux self-hosted checks passed'
