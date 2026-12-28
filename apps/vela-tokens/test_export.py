"""Cross-check exported rows and prices with decimal arithmetic on synthetic data."""
from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

APP = Path(__file__).resolve().parent
ROOT = APP.parents[1]


class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.path = Path(temp.name) / "export.json"
        cls.exe = Path(temp.name) / "tokens"
        subprocess.run([ROOT / "vela", "build", APP / "main.vel", "-o", cls.exe], check=True)

    def report(self, prices):
        # Keep the original decimal spelling, including trailing zeros.
        row = dict(input=11, output=12345678, cacheRead=0, cacheWrite=7, messageCount=1)
        prefix = json.dumps(row)[:-1] + ', "cost":'
        rows = [prefix + value + "}" for value in prices]
        self.path.write_text('{"entries":[' + ",".join(rows) + "]}\n")
        return subprocess.run([self.exe, self.path], capture_output=True, text=True)

    def test_rounding(self):
        prices = ["0.0000005", "0.9999995", "0.00000049", "999999.9999999", "1000000.0",
                  "1.00001e+2", "1.2345E-4", "0.00000123000000000000001", "0", "7e-20"]
        rng = random.Random(770)
        for size in range(1, 13):
            for _ in range(20):
                prices.append(f"{rng.randrange(1000000)}.{rng.randrange(10**size):0{size}d}")
        total = sum(int((Decimal(p) * 1000000).to_integral_value(rounding=ROUND_HALF_UP))
                    for p in prices)
        result = self.report(prices)
        self.assertEqual(result.returncode, 0, result.stderr)
        n = len(prices)
        self.assertEqual(result.stdout, f"models {n}\nmessages {n}\ntokens {n * 12345696}\n"
                         f"cost_usd {total // 1000000}.{total % 1000000:06d}\n")

    def test_invalid_price(self):
        for price in ["1.", "1.2e", "-0.1", "1000000.0000001", "1.0e7", '"0.4"', "null"]:
            with self.subTest(price=price):
                self.assertEqual(self.report(["0.5", price]).returncode, 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
