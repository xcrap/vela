"""Only reuse successful results after resolving all reachable sources."""
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest

from toolchain import BIN, ROOT


class Incremental(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="vela source tests ")
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.leaf = self.work / "leaf.vel"
        self.leaf.write_text("fn value() -> u64 { return 1 }\n")
        (self.work / "mid.vel").write_text(
            "import leaf\nfn read() -> u64 { return leaf.value() }\n")
        self.test = self.work / "test_first_test.vel"
        self.test.write_text("import mid\nfn main() { print(mid.read()) }\n")
        self.other = self.work / "other_test.vel"
        self.other.write_text('fn main() { print("other") }\n')

    def invoke(self, *args, ok=True, incremental="trace"):
        env = dict(os.environ, VELA_DRIVER="self-hosted", VELA_INCREMENTAL=incremental)
        p = subprocess.run([ROOT / "vela", *args], cwd=self.work, env=env,
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(p.returncode == 0, ok, (p.stdout, p.stderr))
        return p

    def test_check_json(self):
        args = ("check", self.test, "--json")
        first = self.invoke(*args)
        self.assertIn("cache miss", first.stderr)
        self.assertTrue(json.loads(first.stdout)["ok"])
        self.other.write_text("unreachable error")
        seen = self.invoke(*args)
        self.assertEqual(seen.stdout, first.stdout)
        self.assertIn("cache hit", seen.stderr)
        stamp = self.leaf.stat()
        self.leaf.write_text("fn value() -> u64 { return true }\n")
        os.utime(self.leaf, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
        for _ in range(2):
            failed = self.invoke(*args, ok=False)
            self.assertFalse(json.loads(failed.stdout)["ok"])
            self.assertNotIn("cache hit", failed.stderr)
        self.leaf.unlink()
        self.invoke(*args, ok=False)

    def test_body_edits(self):
        for options in ((), ("--json",)):
            with self.subTest(options=options):
                args = ("check", self.test, *options)
                self.leaf.write_text("fn value() -> u64 { return 1 }\n")
                first = self.invoke(*args)
                self.assertRegex(first.stderr, r"bodies checked [1-9][0-9]* reused 0")
                self.assertNotIn("cache ", first.stdout)
                self.leaf.write_text("fn value() -> u64 { return 12345 }\n")
                changed = self.invoke(*args)
                self.assertEqual(changed.stdout, first.stdout)
                self.assertRegex(changed.stderr, r"bodies checked 1 reused [1-9]")
                self.assertIn("cache hit", self.invoke(*args).stderr)
                self.leaf.write_text("fn value() -> u64 { return false }\n")
                for _ in range(2):
                    self.invoke(*args, ok=False)
                # Reverting the failed edit restores the last successful hit.
                self.leaf.write_text("fn value() -> u64 { return 12345 }\n")
                self.assertIn("cache hit", self.invoke(*args).stderr)
                # A signature edit must recheck the caller, even when its
                # own body and the other declarations have not changed.
                self.leaf.write_text("fn value() -> bool { return false }\n")
                self.invoke(*args, ok=False)

    def test_check_integrity_and_modes(self):
        args = ("check", self.test, "--json")
        first = self.invoke(*args)
        parts = ("check", "yes", self.work.resolve(), self.test.resolve())
        slot = hashlib.sha256(b"".join(os.fsencode(v) + b"\0" for v in parts)).hexdigest()
        tools = ROOT / ".build/darwin-arm64" if platform.system() == "Darwin" else BIN
        path = tools / "incremental" / slot
        lines = path.read_text().splitlines()
        self.assertRegex(lines[0], r"^[0-9a-f]{64}$")
        self.assertRegex(lines[1], r"^[0-9a-f]{64} [0-9]+$")
        self.assertGreater(len(lines), 3)
        for line in lines[2:]:
            self.assertRegex(line, r"^cache [0-9a-f]{64}$")
        # A damaged manifest cannot authorize any reuse, even if most
        # of its body digests are intact and the interface still matches.
        path.write_text("\n".join(lines[:-1] + [lines[-2]]) + "\n")
        self.leaf.write_text("fn value() -> u64 { return 2 }\n")
        rebuilt = self.invoke(*args)
        self.assertRegex(rebuilt.stderr, r"bodies checked [1-9][0-9]* reused 0")
        original = path.read_bytes()
        self.leaf.write_text("fn value() -> u64 { return 3 }\n")
        self.assertEqual(self.invoke(*args, incremental="0").stdout, first.stdout)
        self.assertEqual(path.read_bytes(), original)
        refreshed = self.invoke(*args, incremental="refresh")
        self.assertNotIn("bodies checked", refreshed.stderr)
        self.assertNotEqual(path.read_bytes(), original)
        self.assertIn("cache hit", self.invoke(*args).stderr)

    def test_changed_selection(self):
        cmd = ("test", "--changed", ".")
        first = self.invoke(*cmd)
        self.assertEqual(first.stdout.count("passed  "), 2)
        self.assertEqual(self.invoke(*cmd).stdout.count("unchanged  "), 2)
        self.leaf.write_text("fn value() -> u64 { return 2 }\n")
        update = self.invoke(*cmd)
        self.assertIn("2\npassed  ./test_first_test.vel", update.stdout)
        self.assertIn("unchanged  ./other_test.vel", update.stdout)
        self.assertEqual(self.invoke("test", "--all", ".").stdout.count("passed  "), 2)
        self.test.write_text('fn main() { fail("retry") }')
        for _ in range(2):
            self.assertIn("retry", self.invoke("test", "--changed", self.test, ok=False).stderr)
        self.assertIn("passed  ", self.invoke("test", "--changed", self.other, incremental="0").stdout)

    def test_no_tests_or_bad_path(self):
        (self.work / "empty").mkdir()
        for bad in ("empty", "no.vel", "bogus"):
            self.invoke("test", "--changed", bad, ok=False)


if __name__ == "__main__":
    unittest.main()
