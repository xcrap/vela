"""Check Mac HTTP peer selection and propagation of failed test status."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "tools/mac-http-tests.sh"


class HttpPeer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = dict(os.environ, PATH=str(self.root) + os.pathsep + os.environ["PATH"])
        # Keep the test independent of the installed Mac tools.
        script = SCRIPT.read_text().replace("/opt/homebrew", str(self.root / "brew"))
        script = script.replace("/usr/local/bin/python3", str(self.root / "unavailable"))
        script = script.replace("/Library/Frameworks", str(self.root / "unavailable"))
        self.script = self.root / "peer.sh"
        self.script.write_text(script)
        self.tool("openssl", 'echo "LibreSSL stub"')
        self.tool("python3", 'case "$2" in *sys.exit*) exit 1 ;; esac; echo "default $*"')

    def tool(self, name, body):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("#!/bin/sh\n" + body + "\n")
        path.chmod(0o700)

    def invoke(self, mode="--identity"):
        return subprocess.run(["sh", self.script, mode], env=self.env, stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, text=True, timeout=15)

    def test_selects_existing_peers_and_reports_failure(self):
        self.tool("brew/opt/openssl@3/bin/openssl", 'echo "OpenSSL stub"')
        self.tool("brew/bin/python3", """
            case "$1" in
                -c) echo "new peer" ;;
                *) echo "test $2"; exit 7 ;;
            esac
        """)
        result = self.invoke()
        self.assertEqual(result.returncode, 7, result.stdout)
        self.assertEqual(result.stdout.count("test ClientOps.test_tls_identity"), 1)
        self.assertIn("new peer", result.stdout)
        self.assertIn("OpenSSL stub", result.stdout)
        self.assertNotIn("default", result.stdout)

    def test_fallback_still_runs_identity(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("client_ops.py ClientOps.test_tls_identity", result.stdout)
        self.assertIn("LibreSSL stub", result.stdout)

    def test_compatible_default_keeps_integration_suites(self):
        self.tool("python3", 'echo "default $*"')
        self.tool("brew/bin/python3", 'exit 9')
        result = self.invoke(str(self.root))
        self.assertEqual(result.returncode, 0, result.stdout)
        for suite in ("client_ops", "host_server", "tls_resumption", "h3_trailers",
                      "security_tls_protocol", "security_h3_streams"):
            self.assertEqual(result.stdout.count("/" + suite + ".py"), 1, result.stdout)


if __name__ == "__main__":
    unittest.main()
