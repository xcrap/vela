"""Only reuse successful results after resolving all reachable sources."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import ROOT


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
