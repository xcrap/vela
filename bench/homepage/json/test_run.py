"""Portable checks of the JSON transform timing protocol."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

import run


class TransformClock(unittest.TestCase):
    def setUp(self):
        # These samples are made up, so they must not wait for the shared benchmark lock.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        private = patch.object(run.lock, "PATH", str(Path(folder.name) / "lock"))
        private.start()
        self.addCleanup(private.stop)

    def test_batch_size(self):
        for size in (1, 2000000, 8000000, 100000000):
            self.assertEqual(run.batch_size(size, 16), max(4, min(400, (16 << 20) // size)))
        self.assertEqual(run.batch_size(3 << 20, 128), 42)

    def test_child_result(self):
        command = [sys.executable, "-c", "import sys; print('ok'); sys.exit(3)"]
        status, out, err, usage = run.child_cpu(command)
        self.assertEqual((status, out, err), (3, b"ok\n", b""))
        self.assertEqual(set(usage), {"cpu_ns"})
        self.assertGreater(usage["cpu_ns"], 0)

    def test_cpu_turn_uses_both_answers(self):
        def child(args):
            return 0, b"ok", b"", {"cpu_ns": 200 + int(args[-1]) * 12}

        with patch.object(run.counters, "available", False), patch.object(run, "child_cpu", side_effect=child):
            samples = run.measure({"vela": ["v"], "rust": ["r"]}, b"ok", 4, 2)
        self.assertEqual(samples["vela"], {"cpu_ns": [12, 12]})
        with redirect_stdout(io.StringIO()):
            row = run.report("strings", 3, samples)
        self.assertEqual(row["rust"], {"cpu_ns_per_byte": 4})

    def test_invalid_sample_never_times(self):
        for bad in (0, 1):
            pair = [(0, b"ok", b"", {"cpu_ns": n}) for n in (1, 100)]
            pair[bad] = (0, b"wrong", b"", {"cpu_ns": 0})
            with patch.object(run.counters, "available", False), patch.object(run, "child_cpu", side_effect=pair):
                with self.assertRaisesRegex(ValueError, "changed its output"):
                    run.measure({"vela": ["v"]}, b"ok", 4, 1)

    def test_mac_samples_keep_their_time_and_load(self):
        def measure(command):
            n = int(command[-1])
            return 0, b"ok", b"", {"cycles": 1000000 * n, "instructions": n, "cpu_ns": n}

        notes = {}
        with patch.object(run.counters, "measure", measure):
            samples, rounds = run.measure_cases({"quote": ({"vela": ["v"], "rust": ["r"]}, b"ok")}, 3, notes)
        self.assertEqual(rounds["quote", "vela"], 100)
        for name in ("vela", "rust"):
            self.assertEqual(samples["quote"][name]["cpu_ns"], [1, 1, 1])
            self.assertEqual([len(notes["quote"][name][key]) for key in ("started", "load_1m")], [3, 3])
            self.assertRegex(notes["quote"][name]["started"][0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_keep_mac_counters(self):
        values = {"cycles": [15, 25], "instructions": [30, 50], "cpu_ns": [50, 70]}
        with redirect_stdout(io.StringIO()):
            got = run.report("quote", 10, {"vela": values})
        self.assertEqual(got["vela"], {"cycles_per_byte": 2, "instructions_per_byte": 4, "cpu_ns_per_byte": 6})


if __name__ == "__main__":
    unittest.main()
