"""Check the Apple Silicon record kernel beside unreadable pages."""
import platform
import subprocess
import sys
import tempfile
import unittest

if platform.system() == "Darwin" and platform.machine() == "arm64":
    import kernel_case


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64",
                     "requires native Apple Silicon")
class Arm64Rows(unittest.TestCase):
    def test_against_model_beside_guard_pages(self):
        rounds = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].isdigit() else "60000"
        with tempfile.TemporaryDirectory() as work:
            program = kernel_case.build(
                work, "arm64_rows.c", ("row.s", "value.s"),
                {"portableRepeat": "body_repeat", "portableRepeats": "body_repeats", "portableScan": "body_scan"},
                {"repeats": "portableRepeats"})
            result = subprocess.run([program, rounds], capture_output=True, text=True, errors="replace")
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            print(result.stdout, end="")
            rows, slow, refused, stops = (int(word) for word in result.stdout.split() if word.isdigit())
            # Most records must take the vector path, and some of each other kind.
            self.assertGreater(rows, 5 * slow)
            self.assertTrue(slow and refused and stops)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
