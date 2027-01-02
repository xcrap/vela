"""Check the kernels for records of any layout beside unreadable pages."""
import platform
import subprocess
import sys
import tempfile
import unittest

if platform.system() == "Darwin" and platform.machine() == "arm64":
    import kernel_case


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64",
                     "requires native Apple Silicon")
class Arm64Records(unittest.TestCase):
    def test_against_models_beside_guard_pages(self):
        arguments = [word for word in sys.argv[1:3] if word.isdigit()] or ["60000"]
        with tempfile.TemporaryDirectory() as work:
            program = kernel_case.build(
                work, "arm64_records.c", ("record.s", "value.s"),
                {"portableMixedRow": "body_row", "portableMixedRows": "body_rows", "portableScan": "body_scan"},
                {"rows": "portableMixedRows", "scan": "portableScan"})
            result = subprocess.run([program, *arguments], capture_output=True, text=True, errors="replace")
            self.assertEqual((result.returncode, result.stderr), (0, ""))
            print(result.stdout, end="")
            rows, slow, refused, scans, whole, _, _ = (int(word) for word in result.stdout.split() if word.isdigit())
            # Most records must stay in the kernel, and some of each other kind.
            self.assertGreater(rows, 3 * slow)
            self.assertGreater(whole, scans // 4)
            self.assertTrue(slow and refused)


if __name__ == "__main__":
    unittest.main(argv=sys.argv[:1])
