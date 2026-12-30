"""Offline boundary cases for a previously built stream comparison."""
import itertools
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from run import DRIVERS, expected, orders

OUT = Path(sys.argv.pop(1)).resolve() if __name__ == "__main__" and len(sys.argv) > 1 else None


class Checks(unittest.TestCase):
    def test_orders(self):
        labels = list(DRIVERS)
        cycle = orders(labels, 4)
        for column in zip(*cycle):
            self.assertCountEqual(column, labels)
        neighbors = [p for row in cycle for p in zip(row, row[1:])]
        self.assertCountEqual(neighbors, itertools.permutations(labels, 2))
        self.assertEqual(orders(["a", "b"], 2), [["a", "b"], ["b", "a"]])
        with self.assertRaises(ValueError):
            orders(labels, 3)

    def test_reference(self):
        self.assertEqual(expected(b'{"x":0,"x":1}', 2).split()[:7],
                         b"iters=2 objs=2 arrs=0 keys=4 strs=0 nums=4 trues=0".split())
        self.assertTrue(expected(b"-0", 1).endswith(b"num_bits_sum=8000000000000000\n"))
        with self.assertRaises(ValueError):
            expected(b"NaN", 1)

    @unittest.skipUnless(OUT, "supply the build directory")
    def test_parsers(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "fixture"

            def check(text, languages):
                data.write_bytes(text.encode("utf-8"))
                want = expected(data.read_bytes(), 3)
                for lang in languages:
                    exe, *mode = DRIVERS[lang]
                    run = subprocess.run([OUT / exe, *mode, data, "3"], capture_output=True, timeout=20)
                    self.assertEqual(run.returncode, 0, (lang, run.stderr))
                    self.assertEqual(run.stdout, want, (lang, text[:100]))

            check('{"x":{"é": [1.01, 2, null, true, false, {}, []]}, "x": "🌊", '
                  '"\\u2603":"\\ud83c\\udf0a\\n\\t\\""}', DRIVERS)
            # Exercise exact integer rounding, subnormals, exponents, signs,
            # and decimal tie boundaries independently of aggregate hashes.
            for literal in ["-0", "-0.0", "1.25", "0.49999999999999999", "5e-324",
                            "9007199254740993", "-9007199254740995", "1.7976931348623157E308",
                            "123456789012345678", "12345678901234567.8", "18446744073709551615",
                            "3.1415926535897932384626433832795028841971"]:
                check("[" + literal + "]", ["vela"])
            rng = random.Random(37)
            values = []
            for n in range(1, 19):
                for i in range(100):
                    digits = str(rng.randrange(10**(n - 1), 10**n))
                    split = rng.randrange(1, n + 1)
                    values.append(("-" if i % 2 else "") + digits[:split] +
                                  ("." + digits[split:] if split < n else ""))
            check("[" + ",".join(values) + "]", DRIVERS)
            for bad in [b"", b"   ", b"[1,]", b"[+2]", b"[00]", b"[1.]", b"[1e]", b'["\xc0\x80"]',
                        b'{"a":0 "b":1}', b'{"a":false,}', b'{"a":"\\ud800"}', b'{}[]',
                        b'["\\u0000"]', b"[1e999]", b"[" * 129 + b"]" * 129]:
                data.write_bytes(bad)
                run = subprocess.run([OUT / "vela-json", data, "1"], capture_output=True, timeout=20)
                self.assertNotEqual(run.returncode, 0, bad)
                self.assertNotIn(b"iters=", run.stdout, bad)


if __name__ == "__main__":
    unittest.main()
