"""Plant broken kernels and require fuzz.py to find each one.
Run with python3.12 -B bench/io/test_fuzz.py. It works in a private copy."""
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
from pathlib import Path
import random
import re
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
import recorded  # noqa: E402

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
# Never returns, but only for 64 KiB or more with an LF at regular places.
LOOPS = """// hook user_9600_scan_find .Nfind
""" + HEAD + """.Nfind:
    tbnz x0, #63, .Nfind_body
    ldur x3, [x0, #-8]
    cmp x3, #16, lsl #12
    b.lo .Nfind_body
    ldrb w8, [x0, #127]
    cmp w8, #10
    b.ne .Nfind_body
    ldrb w8, [x0, #255]
    cmp w8, #10
1:  b.eq 1b
    b .Nfind_body
"""
# Wrong for one six-letter word, which no random argument spells.
WORDY = """// hook user_9600_scan_find .Nfind
""" + HEAD + """.Nfind:
    ldur x4, [x2, #-8]
    cmp x4, #6
    b.ne .Nfind_body
    ldr w5, [x2]
    mov w6, #0x656e
    movk w6, #0x6465, lsl #16
    cmp w5, w6
    b.ne .Nfind_body
    mov x0, #0
    ret
"""
WORKLOAD = ("scan", ("scan.find",), """import scan
fn main() {
    data = readBlob(arg(1))?
    print(scan.find(data, 0, "needle"))
}
""", b"some text\n" * 300 + b"a needle\n", "")
UNKNOWN = "// hook user_9600_scan_missing .Nmissing\n" + HEAD + ".Nmissing:\n    b .Nmissing_body\n"


class Workshop:
    """A copy of this checkout in which a test plants a kernel."""
    @classmethod
    def setUpClass(cls):
        base = fuzz.ROOT / ".build/io-fuzz"
        base.mkdir(parents=True, exist_ok=True)
        cls.folder = tempfile.TemporaryDirectory(dir=base)
        Path(cls.folder.name, "found").mkdir()
        cls.addClassCleanup(cls.folder.cleanup)
        cls.root = hostile.copy(fuzz.ROOT, Path(cls.folder.name, "tree"), False)

    def attack(self, kernel, rounds=12, first=False):
        """The failures found for one planted kernel file, or just the first."""
        (self.root / "tools/darwin/native/planted.s").write_text(kernel)
        with tempfile.TemporaryDirectory(dir=self.folder.name) as work:
            hooks = fuzz.Hooks(self.root, Path(work), [])
            hooks.build()
            if hooks.uncovered:
                return hooks.uncovered
            (symbol, plan), = hooks.plans.items()
            rng = random.Random(1)
            make = (lambda: recorded.replay(plan, rng)) if plan.recorded else lambda: plan.arguments(rng)
            tried = (o for _ in range(rounds) for o in hooks.compare(symbol, [make() for _ in range(40)]))
            if first:  # Each runaway call costs seconds of processor time.
                return next(([(c, w)] for c, w, _ in tried if w not in (None, "trap", "slow")), [])
            found = list(tried)
            self.assertEqual(len(found), rounds * 40)  # Every call gets an outcome, also after a trap.
            self.answered = sum(a for _, _, a in found)
            return [(c, w) for c, w, _ in found if w not in (None, "trap", "slow")]


class Planted(Workshop, unittest.TestCase):
    def test_correct_kernels_pass(self):
        self.assertEqual(self.attack(FIND.format(view=VIEW, start=START)), [])
        self.assertTrue(20 < self.answered < 480, self.answered)  # It also declines some calls.
        self.assertEqual(self.attack(PUT.format(check=CHECK)), [])

    def test_a_trusted_offset(self):
        self.assertTrue(self.attack(FIND.format(view=VIEW, start=""), first=True))
        self.assertTrue(self.attack(PUT.format(check=""), first=True))

    def test_an_ignored_view(self):
        self.assertTrue(self.attack(FIND.format(view="b 1f", start=START), first=True))

    def test_a_signed_comparison(self):
        self.assertTrue(self.attack(FIND.format(view=VIEW, start="b.gt .Nfind_body"), first=True))

    def test_a_stray_write_behind_a_right_answer(self):
        self.assertTrue(self.attack(STRAY, first=True))

    def test_a_hook_nobody_can_call_is_reported(self):
        self.assertIn("no such function", self.attack(UNKNOWN)[0][2])


class Deep(Workshop, unittest.TestCase):
    """Mistakes that take longer to find, or kernels that hide."""
    def test_a_loop_that_needs_long_regular_input(self):
        with mock.patch.object(fuzz, "PATIENCE", (2, 1)):
            found = self.attack(LOOPS, first=True)
        self.assertTrue(found)
        for arguments, what in found:
            self.assertIn("processor time and its Vela body did not", what)
            self.assertGreaterEqual(int(arguments[1]), 65536)

    def test_a_mistake_that_only_recorded_calls_reach(self):
        self.assertEqual(self.attack(WORDY, 3), [])
        with mock.patch.object(recorded, "workloads", lambda: [WORKLOAD]):
            found = self.attack(WORDY, 1)
        self.assertTrue(found)
        call, _ = found[0]
        # The failure is saved whole and can be read back.
        folder = fuzz.keep(Path(self.folder.name), {"symbol": "user_9600_scan_find", "arguments": call})
        self.assertEqual((folder / "arguments").read_text().split(), list(call))
        self.assertIn(b"needle", [p.read_bytes() for p in folder.glob("recorded*")])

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


class Plans(unittest.TestCase):
    def test_every_class_here_is_in_a_part(self):
        """check.py runs this file in several parts, which list their classes."""
        listed = (fuzz.ROOT / "tools/darwin/io_parts.txt").read_text().split()
        here = re.findall(r"^class (\w+)\(.*unittest", Path(__file__).read_text(), re.M)
        self.assertEqual([c for c in here if listed.count(c) != 1], [])

    def test_every_hook_here_is_covered(self):
        library = hostile.Library(fuzz.ROOT)
        for file, symbol in hostile.hooks(fuzz.ROOT):
            with self.subTest(symbol):
                hostile.Plan(library, symbol).source()

    def test_placeholders_are_recognized(self):
        with tempfile.TemporaryDirectory() as folder:
            native = Path(folder, "tools/darwin/native")
            native.mkdir(parents=True)
            Path(native, "a.s").write_text("// hook user_9600_scan_find .Na\n// hook user_9600_scan_count .Nb\n"
                                           ".Na:\n    b .Na_body\n.Nb:\n    cbz x0, .Nb_body\n    b .Nb_body\n")
            self.assertTrue(hostile.stub(folder, "user_9600_scan_find"))
            self.assertFalse(hostile.stub(folder, "user_9600_scan_count"))

    def test_functions_behind_a_builtin_can_be_called(self):
        """Two tables once had one name, which hid sort and thaw from every plan."""
        library = hostile.Library(fuzz.ROOT)
        for symbol, call in (("user_9600_scan_sortWords", "sort(mut "), ("user_9600_scan_sortBytes", "sort(mut "),
                             ("user_9600_scan_private_thawBlob", "thaw("), ("vc_contains", "contains(")):
            self.assertIn(call, hostile.Plan(library, symbol).source())

    def test_arguments_replay_from_a_seed(self):
        plan = hostile.Plan(hostile.Library(fuzz.ROOT), "user_9600_scan_find")
        first, second = (plan.arguments(random.Random("x 5")) for _ in range(2))
        self.assertEqual(first, second)
        self.assertNotEqual(first, plan.arguments(random.Random("x 6")))

    def test_unknown_driver_is_refused(self):
        with self.assertRaises(SystemExit), contextlib.redirect_stdout(io.StringIO()):
            fuzz_drivers.ready(hostile.Library(fuzz.ROOT), ["nothing"])


class Limits(unittest.TestCase):
    def test_programs_get_an_open_folder_and_file(self):
        with tempfile.TemporaryDirectory() as folder:
            code = "import os, stat; print(stat.S_ISDIR(os.fstat(8).st_mode), os.pread(9, 99, 0))"
            Path(folder, "jobs").write_text(code)
            got = fuzz.limited([sys.executable, "jobs"], folder, 5)
        self.assertEqual(got[:2], (0, b"True " + repr(code.encode()).encode() + b"\n"), got[2])

    def test_a_busy_loop_does_not_finish(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "jobs").write_text("while True: pass")
            self.assertIsNone(fuzz.limited([sys.executable, "jobs"], folder, 1))


class Judging(unittest.TestCase):
    """What is left out of a comparison stays as small as its rule says."""
    def test_only_the_named_ranges_are_left_out(self):
        program = hostile.HELPERS + """
fn main() {
    words = array(40)
    wide = hostileSumBut(words, 32, 4, 8, 20, 24)
    narrow = hostileSumBut(words, 64, 4, 8, 20, 24)
    line = ""
    for i in 0..40 {
        words[i] = 1
        if hostileSumBut(words, 32, 4, 8, 20, 24) == wide { line = line + text(i) + " " }
        if hostileSumBut(words, 64, 4, 8, 20, 24) == narrow { line = line + "short " }
        words[i] = 0
    }
    print(line)
    bytes = heap(12)
    for i in 0..12 { bytes[i] = 0 }
    words[0] = 9
    until = hostileSumTo(bytes, words)
    line = ""
    for i in 0..12 {
        bytes[i] = 1
        if hostileSumTo(bytes, words) == until { line = line + text(i) + " " }
        bytes[i] = 0
    }
    print(line)
}
"""
        with tempfile.TemporaryDirectory(dir=fuzz.ROOT / ".build") as folder:
            source = Path(folder, "sums.vel")
            source.write_text(program)
            fuzz.build(fuzz.ROOT, source, Path(folder, "sums"))
            got = subprocess.run([Path(folder, "sums")], capture_output=True, text=True, check=True).stdout
        self.assertEqual(got.splitlines(), ["4 5 6 7 20 21 22 23 ", "9 10 11 "])

    def test_a_difference_in_an_own_table_is_counted_and_shown(self):
        strict, loose = recorded.Call(["1"]), recorded.Call(["2"])
        loose.strict = False
        differs, crash = "kernel printed 1 and plain 2", "crashed, status -11 with the kernel and 0 without"
        hooks = object.__new__(fuzz.Hooks)
        for symbol, call, what, expected in (
                ("user_9600_flate_packPrice", strict, differs, differs),
                ("user_9600_flate_packPrice", loose, differs, fuzz.OWN + differs),
                ("user_9600_flate_packPrice", loose, crash, crash),
                ("user_9600_flate_packPrice", ["3"], differs, fuzz.OWN + differs),
                ("user_9600_scan_find", loose, differs, differs)):
            hooks.outcomes = lambda *_: iter([(call, what, True)])
            self.assertEqual([w for _, w, _ in hooks.compare(symbol, [call])], [expected])
        plan = mock.Mock(recorded=[], seeds=[], arguments=lambda rng: loose)
        hooks.plans, hooks.uncovered = {"user_9600_flate_packPrice": plan}, []
        hooks.library = mock.Mock(home={"user_9600_flate_packPrice": ("", "")})
        hooks.outcomes, failures = lambda _, calls: iter([(loose, differs, True)]), []
        with contextlib.redirect_stdout(io.StringIO()):
            own = fuzz.hook_round(hooks, 1, .01, failures)
        self.assertEqual(failures, [])
        self.assertEqual(own[0]["symbol"], "user_9600_flate_packPrice")
        self.assertGreater(own[0]["calls"], 0)


class Recorded(unittest.TestCase):
    def test_parses_whole_calls_and_drops_one_that_was_cut_off(self):
        plan = mock.Mock(params=[("a", "u8[]", False), ("n", "u64", False), ("t", "u32[]", True)])
        call = b"record f\n3\n1 2 \n255 \n7\n2\n4294967295 5 \nrecorded\n"
        found = recorded.parse(b"noise\n" + call + b"record f\n3\n1 2", {"f": plan}, random.Random(1))
        self.assertEqual([[list(x) if not isinstance(x, int) else x for x in f] for f in found["f"]],
                         [[[1, 2, 255], 7, [4294967295, 5]]])

    def test_damage_stays_in_range_and_repeats_from_a_seed(self):
        table = recorded.array("I", range(200))
        for seed in range(3000):
            one, two = (recorded.damage(random.Random(seed), table, [64, 200], False) for _ in range(2))
            self.assertEqual(one, two)
        self.assertEqual(list(table), list(range(200)))

    def test_tables_often_lead_just_past_their_end(self):
        """The marking kernel of regex.s looped forever on such a row."""
        table, near = recorded.array("I", [0, 8, 16, 1 << 31] * 8), [65536, 512, 32]
        made = [recorded.damage(random.Random(s), table, near, False) for s in range(400)]
        past = [m for m in made if any(len(m) <= v < len(m) + 9 for v in m)]
        self.assertGreater(len(past), 100)


class Long(unittest.TestCase):
    """Some kernels and search strategies begin only above 16 or 64 KiB."""
    def test_scan_and_regex_also_get_long_texts(self):
        rng = random.Random(2)
        scan = [fuzz_drivers.Scan().job(rng) for _ in range(3000)]
        self.assertGreater(sum(len(job[1]) >= 65535 for job in scan), 50)
        found = [job for job in scan if job[0] == "f" and 60000 < job[4] < len(job[1])]
        self.assertGreater(len(found), 5)  # A match that lies far in.
        driver, texts = fuzz_drivers.Regex(), []
        for _ in range(60):
            source, data = driver.long(rng)
            texts.append(data)
            self.assertEqual(len(driver.ask(rng, source, data)), 5)
        self.assertGreater(sum(len(t) > 16384 for t in texts), 20)
        self.assertGreater(sum(max(map(len, t.split(b"\n"))) > 1024 for t in texts), 5)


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
