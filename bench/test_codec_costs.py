"""Probe validation without native builds or measurement."""
import subprocess
import unittest
from unittest.mock import patch

from codec_costs import sample, summarize


class CodecCosts(unittest.TestCase):
    def collect(self, rows, output="ROW codec 42 100"):
        process = subprocess.CompletedProcess([], 0, stdout=output, stderr=rows)
        with patch("codec_costs.subprocess.run", return_value=process):
            return sample("fixture", "codec", "42")

    def test_separate_first_call_in_every_process(self):
        first = self.collect("3 0 90 5 10 0\n" + "4 0 10 0 7 0\n" * 4)
        second = self.collect("2 0 70 3 12 0\n" + "1 0 12 0 5 0\n" * 4)
        result = summarize([first, second])
        self.assertEqual(result["first"]["adapter"], {"wall_ns": 80, "minor_faults": 4})
        self.assertEqual(result["later"]["adapter"], {"wall_ns": 11, "minor_faults": 0})
        self.assertEqual(result["later"]["finish"]["wall_ns"], 6)

    def test_bad_checksum_or_invalid_stage_data(self):
        good = "1 0 5 0 1 0\n"
        with self.assertRaises(ValueError):
            self.collect(good * 5, "ROW codec 41 100")
        for rows in (good * 4, good * 6, "1 0 5 0\n" * 5, "1 0 2 -1 0 0\n" * 5):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.collect(rows)


if __name__ == "__main__":
    unittest.main()
