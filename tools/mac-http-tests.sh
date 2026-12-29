#!/bin/sh
# The HTTP integration tests run an independent Python TLS server and use
# the OpenSSL command to create disposable certificates. Apple ships these
# tools separately. Keep peer selection local to the tests.
set -eu
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
packages="$root/packages"
peer=python3
tls13() {
    "$1" -c 'import ssl,sys; sys.exit(not (ssl.HAS_TLSv1_3 and ssl.OPENSSL_VERSION.startswith("OpenSSL ")))' 2>/dev/null
}
if ! tls13 "$peer"; then
    for candidate in /opt/homebrew/bin/python3 /opt/homebrew/opt/python@3.*/libexec/bin/python3 \
                     /usr/local/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
        if [ -x "$candidate" ] && tls13 "$candidate"; then
            peer=$candidate
            break
        fi
    done
fi
case "$(openssl version 2>/dev/null || true)" in
    "OpenSSL "*) ;;
    *) if [ -x /opt/homebrew/opt/openssl@3/bin/openssl ]; then
           PATH=/opt/homebrew/opt/openssl@3/bin:$PATH
           export PATH
       fi ;;
esac
if [ "$1" = --identity ]; then
    # Print the peer versions at the end on failure, so the Mac watcher
    # can include them in its bounded report. Do not retry a failed test.
    command -v openssl >/dev/null || { echo "The HTTP identity check requires OpenSSL." >&2; exit 1; }
    code=0
    "$peer" "$packages/vela-http/tests/client_ops.py" ClientOps.test_tls_identity || code=$?
    "$peer" -c 'import ssl,sys; print("HTTP test peer", sys.version.split()[0], ssl.OPENSSL_VERSION, "TLS 1.3", ssl.HAS_TLSv1_3)'
    openssl version
    exit "$code"
fi
staging=$1
for suite in http client client_ops transfer server direct_ops content websocket ws_ops modern concurrent_ops interop host_client host_server https_proxy certificate_paths p384_sign cert_fetch ocsp early_data tls_resumption session_reuse h1_increment h2_increment h3_increment; do
    "$peer" "$packages/vela-http/tests/$suite.py"
done
# These wait for timeouts more than they compute, so run a few together.
security="security_supervisor security_tls_protocol security_slow_clients security_certificates security_quic_admission security_rsa security_h2_server security_clients security_crypto"
if "$peer" -c "import aioquic" >/dev/null 2>&1; then
    for suite in h3_reuse h3_trailers quic_limits quic_recovery quic_migration qpack_interop early_interop; do
        "$peer" "$packages/vela-http/tests/$suite.py"
    done
    security="$security hostile security_h3_streams security_quic_core"
else
    echo "skipped: h3_reuse, h3_trailers, quic_limits, quic_recovery, quic_migration, qpack_interop, early_interop, hostile, security_h3_streams, security_quic_core need aioquic"
fi
printf '%s\n' $security | xargs -P 3 -I % "$peer" "$packages/vela-http/tests/%.py"
if command -v ld.lld >/dev/null 2>&1; then
    "$peer" "$packages/vela-http/tests/static_api.py" --build-only "$staging/http-static"
fi
