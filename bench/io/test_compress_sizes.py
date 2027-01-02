"""Run with python3.12 -B bench/io/test_compress_sizes.py."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent / "cases"))
import compress  # noqa: E402


class ShortMessages(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.raw = Path(folder.name)
        self.body = b"short messages"
        self.sizes, self.rows = {}, []
        for size in compress.MESSAGES:
            for level in compress.LEVELS:
                length = size + level
                self.sizes.setdefault(f"short-{size}", {})[str(level)] = {"vela": length}
                self.rows.append({"case": f"compress-short-{level}-{size}", "answers": {"vela": [length, 0]},
                                  "inputs": {"WORK/data/messages.bin": {"sha256": hashlib.sha256(self.body).hexdigest()}}})
        for turn in (1, 2):
            folder = self.raw / f"pass-{turn}"
            folder.mkdir()
            (folder / "deflate.json").write_text(json.dumps({"rows": self.rows}))

    def test_equal_or_smaller(self):
        compress.check_short_sizes(self.body, self.sizes, self.raw)
        self.sizes["short-200"]["1"]["vela"] -= 1
        compress.check_short_sizes(self.body, self.sizes, self.raw)

    def test_one_extra_byte_in_one_row(self):
        self.sizes["short-1000"]["6"]["vela"] += 1
        with self.assertRaisesRegex(ValueError, "compress-short-6-1000.*1006.*1007"):
            compress.check_short_sizes(self.body, self.sizes, self.raw)

    def test_same_length_different_input(self):
        with self.assertRaisesRegex(ValueError, "different input"):
            compress.check_short_sizes(self.body[::-1], self.sizes, self.raw)

    def test_incomplete_second_pass(self):
        (self.raw / "pass-2/deflate.json").write_text(json.dumps({"rows": self.rows[:-1]}))
        with self.assertRaisesRegex(ValueError, "compress-short-9-4096"):
            compress.check_short_sizes(self.body, self.sizes, self.raw)


if __name__ == "__main__":
    unittest.main()
