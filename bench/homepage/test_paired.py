"""Offline checks for the before/after decimal and filter trials."""
import copy
import tempfile
import unittest
from pathlib import Path

import paired


class Paired(unittest.TestCase):
    def test_oracles(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "input"
            data.write_text('[{"status":500,"id":2},{"status":499,"id":1}]')
            self.assertEqual(paired.oracle("filter", data), "2\n")
            data.write_bytes(b"-0.0\r\n\n5e-324")
            sign = 1 << 63
            self.assertEqual(paired.oracle("decimals", data), f"2\n{sign + 1}\n{sign + 1}\n")

    def test_reject_damaged_trials(self):
        # Synthetic observations exercise replay only.
        report = {"rounds": 4, "rows": {}}
        for name, (_, exe, file) in paired.CASES.items():
            report["rows"][name] = {
                "commands": {k: [exe, *paired.arguments(name, file)] for k in paired.ARMS},
                "order": [paired.ARMS, paired.ARMS[::-1]] * 2,
                "binaries_sha256": dict.fromkeys(paired.ARMS, "0" * 64),
                "seconds": {k: [1, 3, 5, 7] for k in paired.ARMS},
                "median": dict.fromkeys(paired.ARMS, 4),
            }
        paired.validate(report)
        for key, value in (("order", [paired.ARMS] * 4), ("commands", {}), ("binaries_sha256", {})):
            bad = copy.deepcopy(report)
            bad["rows"]["filter"][key] = value
            with self.assertRaises(ValueError):
                paired.validate(bad)
        for key, value in (("seconds", [0, 3, 5, 7]), ("seconds", [1, 7]),
                           ("seconds", [1, 3, 5, float("inf")]), ("median", 4.1)):
            bad = copy.deepcopy(report)
            bad["rows"]["canada"][key]["before"] = value
            with self.assertRaises(ValueError):
                paired.validate(bad)


if __name__ == "__main__":
    unittest.main()
