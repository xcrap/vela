"""Loopback only. No global trust-store changes or external downloads."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest

HERE = Path(__file__).resolve().parent
VELA = HERE.parents[1] / "vela"
SECURE = os.environ.get("VELA_TEST_QUIC_SERVER")
BODY = bytes(range(256))


def certificates(folder):
    openssl = Path("/opt/homebrew/opt/openssl@3/bin/openssl")
    cmd = [openssl if openssl.is_file() else "openssl", "req", "-x509", "-nodes", "-days", "1",
           "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-subj", "/CN=localhost",
           "-addext", "subjectAltName=DNS:localhost", "-addext", "basicConstraints=critical,CA:TRUE",
           "-keyout", "server.key", "-out", "server.pem"]
    subprocess.run(cmd, check=True, cwd=folder, timeout=15, capture_output=True)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def do_GET(self):
        if self.connection.selected_alpn_protocol() != "http/1.1":
            self.send_error(400)
            return
        data = {"/exact": BODY * 256, "/large": BODY * 257, "/empty": b""}.get(self.path, BODY)
        self.send_response(404 if self.path == "/missing" else 200)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


class Transport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.folder = folder = Path(tmp.name)
        cls.client = folder / "transport"
        cls.pem = folder / "server.pem"
        certificates(folder)
        subprocess.run([VELA, "build", HERE / "main.vel", "--native", HERE / "curl.link",
                        "-o", cls.client], check=True, cwd=folder, timeout=60)
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        cls.addClassCleanup(server.server_close)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cls.pem, folder / "server.key")
        ctx.set_alpn_protocols(["http/1.1"])
        server.socket = ctx.wrap_socket(server.socket, server_side=True)
        cls.url = f"https://localhost:{server.server_port}/"
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.shutdown)

    def get(self, url, version, body=None, error="", trust=True):
        args = [self.client, url, version]
        if trust:
            args.append(self.pem)
        result = subprocess.run(args, cwd=self.folder, capture_output=True, text=True, timeout=12)
        if body is None:
            self.assertEqual(result.returncode, 1, result.stderr)
            self.assertFalse(result.stdout)
            self.assertTrue(result.stderr)
            self.assertIn(error, result.stderr)
        else:
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(result.stdout, f"HTTP/{version} · {len(body)} bytes\n{body.hex()}\n")

    def test_binary_and_limits(self):
        self.get(self.url, "1.1", BODY)
        self.get(self.url + "empty", "1.1", b"")
        self.get(self.url + "exact", "1.1", BODY * 256)
        self.get(self.url + "large", "1.1", error="exceeds buffer capacity")
        self.get(self.url + "missing", "1.1", error="HTTP status")

    def test_tls_and_protocol_errors(self):
        self.get(self.url, "1.1", trust=False)
        self.get(self.url.replace("localhost", "127.0.0.1"), "1.1")
        self.get(self.url.replace("https:", "http:"), "1.1", error="https://")
        self.get(self.url, "2", error="negotiated HTTP version mismatch")
        self.get(self.url, "4", error="expected HTTP version")

    @unittest.skipUnless(SECURE, "set VELA_TEST_QUIC_SERVER to a trusted local interop fixture")
    def test_http_and_quic(self):
        with subprocess.Popen([Path(SECURE).resolve(), self.pem, self.folder / "server.key"],
                              cwd=self.folder) as process:
            try:
                for _ in range(100):
                    self.assertIsNone(process.poll(), "secure fixture exited before listening")
                    try:
                        socket.create_connection(("127.0.0.1", 18443), 0.2).close()
                        break
                    except ConnectionRefusedError:
                        time.sleep(0.02)
                for version in ("1.1", "2", "3"):
                    with self.subTest(version=version):
                        self.get("https://localhost:18443/", version, f"Hello over HTTP/{version}\n".encode())
            finally:
                process.terminate()


if __name__ == "__main__":
    unittest.main(verbosity=2)
