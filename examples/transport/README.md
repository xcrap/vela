# HTTPS and HTTP/3 client

This opt-in example connects directly using Homebrew libcurl with TLS, HTTP/2 and HTTP/3 enabled. The adapter is a trusted dependency selected explicitly by the link manifest. It uses no HTTP-specific language syntax.

Run from the repository root on Apple Silicon with Homebrew curl installed at `/opt/homebrew/opt/curl`. For a local server listening on port 18443 with a trusted development CA, use

```sh
./vela run examples/transport/main.vel --native examples/transport/curl.link -- https://localhost:18443/ 3 /path/to/ca.pem
```

The version argument accepts `1.1`, `2` or `3`. Omit the final path to use libcurl's default CA configuration. The client verifies peer certificates and hostnames, enables ALPN and checks the actual HTTP version. HTTP/3 uses QUIC without TCP fallback. The adapter disables proxies, declines credentials in the URL and follows no redirects. A GET can still reach an HTTP/1.1 server when requesting HTTP/2. If the negotiated version differs, the client rejects that response.

The client prints a checked byte count and the body as hex. The C callback checks every chunk against the remaining capacity of the borrowed output. On failure it can leave partial data in the buffer, so the caller uses the output only after `?` succeeds. Responses must have a 2xx status and fit within 65,536 bytes.

## Local checks

```sh
python3 examples/transport/test.py
```

The tests use Python, OpenSSL and an ephemeral loopback listener. They create a disposable self-signed certificate for localhost and cover binary and empty content, limits, HTTP errors, certificate trust, hostname mismatch and protocol downgrade.

To test all three protocols, set `VELA_TEST_QUIC_SERVER` to an absolute path to a trusted local interop server before running the tests. The test starts that executable with two arguments, a certificate and a private key inside the temporary test directory. It expects HTTPS on TCP port 18443 and HTTP/3 on UDP port 18443. A GET to `/` must return `Hello over HTTP/1.1`, `Hello over HTTP/2` or `Hello over HTTP/3` followed by a newline. Without that fixture only the cross-protocol test is skipped.
