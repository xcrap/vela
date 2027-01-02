"""Check the JSON filter and its buffered output without running a timer."""
import json
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class FilterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name)
        cls.exe = cls.work / "filter"
        subprocess.run([ROOT / "vela", "build", HERE / "cli.vel", "-o", cls.exe],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL)

    def invoke(self, doc, limit):
        path = self.work / "input"
        path.write_bytes(doc.encode())
        return subprocess.run([self.exe, "filter", path, str(limit)], capture_output=True, timeout=10)

    def check(self, doc, limit=500):
        expected = "".join(f"{r['id']}\n" for r in json.loads(doc) if r["status"] >= limit)
        actual = self.invoke(doc, limit)
        self.assertEqual(actual.returncode, 0, actual.stderr)
        self.assertEqual(actual.stdout, expected.encode())

    def reject(self, doc):
        actual = self.invoke(doc, 0)
        self.assertNotEqual(actual.returncode, 0, doc)
        self.assertEqual(actual.stdout, b"", doc)
        self.assertIn(b"bad rows", actual.stderr, doc)

    def test_exact_array_and_no_partial_output(self):
        for doc in ("[]", " \n [ ]\t", '[{"id":0,"status":0}]'):
            self.check(doc, 0)
        # Wrapping input in an object used to admit extra members here.
        self.reject('[],"rows":[]')
        self.reject('{"rows":[]}')
        prefix = '[{"id":1,"status":500},' + '{"id":0,"status":501},' * 128
        for bad in ("", "]", "null]", '{"id":2}]', '{"id":0,"status":1}] []'):
            self.reject(prefix + bad)
        for token in ("-1", "1.0", "7e0", '"7"', "01", "true", str(1 << 64)):
            self.reject(prefix + '{"id":' + token + ',"status":0}]')
            self.reject(prefix + '{"id":1,"status":' + token + '}]')

    def test_depth_limit_matches_wrapped_rows(self):
        # The projection preserves the previous budget of three levels
        # for the wrapper, array and row object.
        def nested(n):
            return '[{"id":7,"status":500,"meta":' + "[" * n + "1" + "]" * n + "}]"

        self.check(nested(125))
        self.reject(nested(126))

    def test_output_order_and_short_keys(self):
        rng = random.Random(72)
        for n in (1, 127, 128, 129, 513):
            rows = [{"id": rng.randrange(1 << 48), "": None, "x": i, "ab": i % 2 == 0,
                     "xyz": "é" * (i % 16), "status": rng.choice([499, 500, 501])}
                    for i in range(n)]
            doc = json.dumps(rows, separators=(",", ":"), ensure_ascii=False)
            self.check(doc, 0)
            self.check(doc)
            self.check(doc, 502)

    def test_more_rows_and_matches_than_an_array_can_hold(self):
        # An array has up to 2**23 words and a vector of words grows to 2**22.
        row, n = '{"id":7,"status":5}', (1 << 22) + 5
        doc = "[" + (row + ",") * (n - 1) + row + "]"
        self.assertGreater(len(doc), 80_000_000)
        actual = self.invoke(doc, 5)
        self.assertEqual(actual.returncode, 0, actual.stderr)
        self.assertEqual(actual.stdout, b"7\n" * n)
        self.reject(doc + "]")

    def test_layout_changes_and_ignored_values(self):
        first = '{"id":1,"status":501,"ok":true,"tag":"a"}'
        for middle in ('{"status":500,"id":2}', r'{"\u0069d":2,"status":501}',
                       '{"id":null,"id":18446744073709551615,"status":500}',
                       '{"id":0,"status":0,"ok":false,"tag":{"status":501,"id":2}}'):
            self.check("[" + ",".join((first, middle, first)) + "]")
        for bad in ("tru", "falsX", "true0", "2e", "01", "[0,]", r'"\z"', r'"\uD800"'):
            middle = first.replace("true", bad)
            self.reject("[" + ",".join((first, middle, first)) + "]")


if __name__ == "__main__":
    unittest.main()
