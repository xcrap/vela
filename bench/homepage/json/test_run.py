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
            samples, rounds = run.measure_cases({"quote": ({"vela": ["v"], "rust": ["r"]}, b"ok")}, 4, notes)
        self.assertEqual(rounds["quote", "vela"], 100)
        for name in ("vela", "rust"):
            self.assertEqual(samples["quote"][name]["cpu_ns"], [1, 1, 1, 1])
            self.assertEqual([len(notes["quote"][name][key]) for key in ("started", "load_1m")], [4, 4])
            self.assertRegex(notes["quote"][name]["started"][0], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def started(self, names, turns, mac):
        """The order in which the harness really starts the programs of one case, as complete turns."""
        seen = []

        def measure(command):
            if command[-1] == "1":
                seen.append(command[0])
            n = int(command[-1])
            return 0, b"ok", b"", {"cycles": 1000000 * n, "instructions": n, "cpu_ns": n}

        table = {name: [name] for name in names}
        with patch.object(run.counters, "measure", measure), patch.object(run, "child_cpu", measure):
            if mac:
                with patch.object(run, "CYCLES", 1000):
                    run.measure_cases({"case": (table, b"ok")}, turns)
                # The first sample of a program follows its calibration, which also starts it with one round.
                seen = [name for i, name in enumerate(seen) if i >= 2 * len(names) or i % 2]
            else:
                run.measure(table, b"ok", 4, turns)
        return [seen[i:i + len(names)] for i in range(0, len(seen), len(names))]

    def test_balanced_order(self):
        """Every program comes first equally often, and equally often right after every other one."""
        for mac in (True, False):
            for mode, count in (("quote", 20), ("filter", 28), ("minify", 24)):
                names = list(run.PROGRAMS[mode])
                turns = self.started(names, 20, mac)
                self.assertEqual(len(turns), count, mode)
                self.assertTrue(all(sorted(turn) == sorted(names) for turn in turns))
                for place in zip(*turns):
                    self.assertEqual({place.count(name) for name in names}, {count // len(names)}, mode)
                after = [pair for turn in turns for pair in zip(turn, turn[1:])]
                self.assertEqual(len({after.count((a, b)) for a in names for b in names if a != b}), 1, mode)
        # With one more Vela program, filter has eight and minify seven.
        self.assertEqual([len(run.latin.complete(list(range(n)), 24)) for n in (8, 7)], [24, 28])

    def test_keep_mac_counters(self):
        values = {"cycles": [15, 25], "instructions": [30, 50], "cpu_ns": [50, 70]}
        with redirect_stdout(io.StringIO()):
            got = run.report("quote", 10, {"vela": values})
        self.assertEqual(got["vela"], {"cycles_per_byte": 2, "instructions_per_byte": 4, "cpu_ns_per_byte": 6})


if __name__ == "__main__":
    unittest.main()
