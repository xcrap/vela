"""Plant broken kernels and require fuzz.py to find each one.
Run with python3.12 -B bench/io/test_fuzz.py. It works in a private copy."""
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fuzz  # noqa: E402
import fuzz_drivers  # noqa: E402
import hostile  # noqa: E402

HEAD = ".text\n.p2align 2\n"
# A correct one-byte search, except for the line marked in each variant.
FIND = """// hook user_9600_scan_find .Nfind
""" + HEAD + """.Nfind:
    ldur x4, [x2, #-8]
    cmp x4, #1
    b.ne .Nfind_body
    and x7, x0, #0x7fffffffffffffff
    ldur x3, [x7, #-8]
    {view}
    ldr x7, [x7]
1:  cmp x1, x3
    {start}
    ldrb w5, [x2]
2:  cmp x1, x3
    b.eq 3f
    ldrb w6, [x7, x1]
    cmp w6, w5
    b.eq 3f
    add x1, x1, #1
    b 2b
3:  mov x0, x1
    ret
"""
VIEW, START = "tbz x0, #63, 1f", "b.hi .Nfind_body"
PUT = """// hook user_9600_scan_putVarint .Nput
""" + HEAD + """.Nput:
    cmp x2, #128
    b.hs .Nput_body
    {check}
    strb w2, [x0, x1]
    add x0, x1, #1
    ret
"""
CHECK = "ldur x3, [x0, #-8]\n    cmp x1, x3\n    b.hs .Nput_body"
# The right answer, and then a write past the end of the buffer.
STRAY = """// hook user_9600_scan_putVarint .Nput
""" + HEAD + """.Nput:
    ldur x3, [x0, #-8]
    add x3, x3, #40
    strb w2, [x0, x3]
    b .Nput_body
"""
UNKNOWN = "// hook user_9600_scan_missing .Nmissing\n" + HEAD + ".Nmissing:\n    b .Nmissing_body\n"


class Planted(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        base = fuzz.ROOT / ".build/io-fuzz"
        base.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=base)
        cls.addClassCleanup(cls.folder.cleanup)
        cls.root = hostile.copy(fuzz.ROOT, Path(cls.folder.name, "tree"), False)

    def attack(self, kernel, rounds=12):
        """The failures found for one planted kernel file."""
        (self.root / "tools/darwin/native/planted.s").write_text(kernel)
        with tempfile.TemporaryDirectory(dir=self.folder.name) as work:
            hooks = fuzz.Hooks(self.root, Path(work), [])
            hooks.build()
            if hooks.uncovered:
                return hooks.uncovered
            (symbol, plan), = hooks.plans.items()
            rng = random.Random(1)
            found = [o for _ in range(rounds)
                     for o in hooks.compare(symbol, [plan.arguments(rng) for _ in range(40)])]
            self.assertEqual(len(found), rounds * 40)  # Every call gets an outcome, also after a trap.
            self.answered = sum(a for _, _, a in found)
            return [(c, w) for c, w, _ in found if w not in (None, "trap", "slow")]

    def test_correct_kernels_pass(self):
        self.assertEqual(self.attack(FIND.format(view=VIEW, start=START)), [])
        self.assertTrue(20 < self.answered < 480, self.answered)  # It also declines some calls.
        self.assertEqual(self.attack(PUT.format(check=CHECK)), [])

    def test_a_trusted_offset(self):
        self.assertTrue(self.attack(FIND.format(view=VIEW, start="")))
        self.assertTrue(self.attack(PUT.format(check="")))

    def test_an_ignored_view(self):
        self.assertTrue(self.attack(FIND.format(view="b 1f", start=START)))

    def test_a_signed_comparison(self):
        self.assertTrue(self.attack(FIND.format(view=VIEW, start="b.gt .Nfind_body")))

    def test_a_stray_write_behind_a_right_answer(self):
        self.assertTrue(self.attack(STRAY))

    def test_a_kernel_that_declines_everything_is_uncovered(self):
        (self.root / "tools/darwin/native/planted.s").write_text(
            "// hook user_9600_scan_find .Nfind\n" + HEAD + ".Nfind:\n    cbz x0, .Nfind_body\n    b .Nfind_body\n")
        with tempfile.TemporaryDirectory(dir=self.folder.name) as work, contextlib.redirect_stdout(io.StringIO()):
            hooks = fuzz.Hooks(self.root, Path(work), [])
            hooks.build()
            failures = []
            fuzz.hook_round(hooks, 1, 1, failures)
        self.assertEqual(failures, [])
        self.assertIn("declined all", hooks.uncovered[0][2])

    def test_a_hook_nobody_can_call_is_reported(self):
        self.assertIn("no such function", self.attack(UNKNOWN)[0][2])


class Plans(unittest.TestCase):
    def test_every_hook_here_is_covered(self):
        library = hostile.Library(fuzz.ROOT)
        for file, symbol in hostile.hooks(fuzz.ROOT):
            with self.subTest(symbol):
                hostile.Plan(library, symbol).source()

    def test_placeholders_and_deeper_tests_are_recognized(self):
        with tempfile.TemporaryDirectory() as folder:
            native, tests = Path(folder, "tools/darwin/native"), Path(folder, "packages/vela/tests")
            native.mkdir(parents=True)
            tests.mkdir(parents=True)
            Path(native, "a.s").write_text("// hook user_9600_scan_find .Na\n// hook user_9600_scan_count .Nb\n"
                                           ".Na:\n    b .Na_body\n.Nb:\n    cbz x0, .Nb_body\n    b .Nb_body\n")
            self.assertTrue(hostile.stub(folder, "user_9600_scan_find"))
            self.assertFalse(hostile.stub(folder, "user_9600_scan_count"))
            self.assertIsNone(hostile.deeper_test(folder, "user_9600_flate_packWrite"))
            Path(tests, "io_compress.c").write_text("packIndex")
            self.assertIsNone(hostile.deeper_test(folder, "user_9600_flate_packWrite"))
            self.assertEqual(hostile.deeper_test(folder, "user_9600_flate_packIndex"), "packages/vela/tests/io_compress.c")
            self.assertIsNone(hostile.deeper_test(folder, "user_9600_scan_find"))

    def test_arguments_replay_from_a_seed(self):
        plan = hostile.Plan(hostile.Library(fuzz.ROOT), "user_9600_scan_find")
        first, second = (plan.arguments(random.Random("x 5")) for _ in range(2))
        self.assertEqual(first, second)
        self.assertNotEqual(first, plan.arguments(random.Random("x 6")))

    def test_unknown_driver_is_refused(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            fuzz_drivers.ready(hostile.Library(fuzz.ROOT), ["nothing"])


class Flate(unittest.TestCase):
    """The flate drivers must notice wrong fixed codes, without a Vela build."""
    def test_short_inputs_cover_every_value_and_length(self):
        found = list(fuzz_drivers.short_inputs())
        self.assertEqual({d[0] for d in found if len(d) == 2}, set(range(256)))
        self.assertLessEqual(set(range(1, 301)), {len(d) for d in found})

    def test_a_stream_with_wrong_fixed_codes_is_refused(self):
        # An encoder that forgot symbols 286 and 287 wrote this for bb bb.
        bad = "1f8b08000000000004ffdbbe1d00880f5b1a02000000"
        driver = fuzz_drivers.Deflate()
        driver.fixed = 0
        *_, right = driver.request(b"\xbb\xbb", 2, 1)
        good = zlib.compressobj(9, zlib.DEFLATED, 31, 9, zlib.Z_FIXED)
        good = good.compress(b"\xbb\xbb") + good.flush()
        self.assertFalse(right("33 " + bad))
        self.assertTrue(right("33 " + good.hex()))
        self.assertFalse(right("3 " + good.hex()))  # larger than the promised bound
        self.assertFalse(right("error"))
        self.assertEqual(driver.fixed, 2)

    def test_zlib_reads_every_hand_made_stream(self):
        for form in range(3):
            for plain in fuzz_drivers.short_inputs():
                data = fuzz_drivers.fixed_stream(plain, form)
                self.assertEqual(fuzz_drivers.first_block(data, form), 1)
                self.assertEqual(fuzz_drivers.python_inflate(data, form, len(plain)), plain)

    def test_python_side_rejects_what_zlib_rejects(self):
        data = zlib.compress(b"abc")
        self.assertEqual(fuzz_drivers.python_inflate(data, 1, 3), b"abc")
        for bad, limit in ((data, 2), (data[:-1], 3), (data + b"x", 3), (data[:-1] + b"x", 3), (b"", 3)):
            self.assertIsNone(fuzz_drivers.python_inflate(bad, 1, limit))


class Capping(unittest.TestCase):
    def most(self, load, programs=12):
        """The largest number of programs that run at once under a given load."""
        saved, fuzz.os.getloadavg = fuzz.os.getloadavg, lambda: (load(), 0, 0)
        self.addCleanup(setattr, fuzz.os, "getloadavg", saved)
        lock, now, seen = threading.Lock(), [0], []
        start = subprocess.run

        def noted(*args, **options):
            with lock:
                now[0] += 1
                seen.append(now[0])
            time.sleep(.05)
            with lock:
                now[0] -= 1
            return start(["/usr/bin/true"], capture_output=True)
        with mock.patch.object(fuzz.subprocess, "run", noted), ThreadPoolExecutor(programs) as pool:
            list(pool.map(lambda _: fuzz.run(["x"], "/"), range(programs)))
        return max(seen), seen

    def test_a_busy_machine_gets_fewer_programs(self):
        self.assertEqual(self.most(lambda: 3)[0], fuzz.WORKERS)
        self.assertEqual(self.most(lambda: 20)[0], 4)
        self.assertEqual(self.most(lambda: 200)[0], 2)

    def test_the_cap_follows_the_load_during_a_run(self):
        started = time.monotonic()
        _, seen = self.most(lambda: 3 if time.monotonic() - started < .04 else 200, 16)
        self.assertEqual(max(seen[:fuzz.WORKERS]), fuzz.WORKERS)
        self.assertLessEqual(max(seen[-4:]), 2)

    def test_a_failure_gives_its_place_back(self):
        self.assertIsNone(fuzz.run(["/bin/sleep", "5"], "/", .1))
        with self.assertRaises(FileNotFoundError):
            fuzz.run(["/no/such/program"], "/")
        self.assertEqual(fuzz.GATE.running, 0)


if __name__ == "__main__":
    unittest.main()
