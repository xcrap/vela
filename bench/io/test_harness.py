"""Unit tests for the harness. Run with python3.12 -B bench/io/test_harness.py.

They use their own lock file and small Python children, and never judge speed."""
import contextlib
import copy
import fcntl
import io
import json
import os
from collections import Counter
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness  # noqa: E402
import verdict  # noqa: E402
from harness import Case, Context, Lock, Runner, measure, sample  # noqa: E402

PY = sys.executable
BURN = "x = 0\nwhile time.process_time() < %s: x += 1\n"


def program(body):
    return [PY, "-c", "import os, sys, time\n" + body]


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.saved, harness.LOCK = harness.LOCK, self.dir.name + "/lock"
        self.addCleanup(setattr, harness, "LOCK", self.saved)
        Lock.__init__.__defaults__ = (30, harness.LOCK)
        self.addCleanup(setattr, Lock.__init__, "__defaults__", (30, self.saved))
        self.ctx = Context(self.dir.name + "/work", "small")
        self.out = self.ctx.work / "stdout"

    def run_one(self, body, **options):
        return sample(program(body), self.ctx.env, self.out, **options)


class Sampling(Base):
    def test_counts_cpu_time_but_not_sleep(self):
        got = self.run_one(BURN % .2 + "time.sleep(.3)")
        self.assertGreater(got["cpu_ns"], .19e9)
        self.assertLess(got["cpu_ns"], .45e9)
        self.assertGreater(got["wall_ns"], .49e9)

    def test_counts_every_thread(self):
        got = self.run_one("import threading, hashlib\ndef f():\n b = bytes(1 << 20)\n e = time.thread_time() + .15\n"
                           " while time.thread_time() < e: hashlib.sha256(b).digest()\n"
                           "t = [threading.Thread(target=f) for _ in range(4)]\n[x.start() for x in t]\n[x.join() for x in t]")
        self.assertGreater(got["cpu_ns"], .58e9)

    def test_counts_children_and_grandchildren(self):
        burn = "e = time.process_time() + .15\n  while time.process_time() < e: pass\n"
        got = self.run_one("if os.fork() == 0:\n  p = os.fork()\n  " + burn + "  if p: os.waitpid(p, 0)\n  os._exit(0)\nos.wait()")
        self.assertGreater(got["cpu_ns"], .29e9)

    def test_counts_a_child_nobody_waited_for(self):
        got = self.run_one("r, w = os.pipe()\nif os.fork() == 0:\n  " + "while time.process_time() < .15: pass\n"
                           "  os._exit(0)\nos.close(w)\nos.read(r, 1)\ntime.sleep(.1)")
        self.assertGreater(got["cpu_ns"], .14e9)

    def test_refuses_a_child_that_outlives_the_program(self):
        with self.assertRaisesRegex(ValueError, "left a child"):
            self.run_one("if os.fork() == 0: time.sleep(20)")

    def test_stops_a_stuck_program_and_its_children(self):
        start = time.monotonic()
        with self.assertRaisesRegex(ValueError, "stopped after"):
            self.run_one("os.fork()\ntime.sleep(30)", timeout=.5)
        self.assertLess(time.monotonic() - start, 10)

    def test_reports_status_memory_and_counters(self):
        got = self.run_one("b = bytearray(64 << 20)\nsys.exit(3)")
        self.assertEqual(got["status"], 3)
        self.assertGreater(got["max_rss"], 64 << 20)
        self.assertLess(got["max_rss"], 256 << 20)
        if harness.DARWIN:
            self.assertGreater(got["instructions"], 10 ** 6)
            self.assertGreater(got["cycles"], 10 ** 5)
            self.assertLessEqual(got["efficiency_core_ns"], got["cpu_ns"] * 1.01)
            # A cycle count and a CPU time that disagree mean the wrong words were read.
            self.assertTrue(.5 < got["cycles"] / got["cpu_ns"] < 6, got)

    def test_standard_streams(self):
        text = Path(self.dir.name, "in")
        text.write_bytes(b"given")
        self.run_one("sys.stdout.write(sys.stdin.read())", stdin=text)
        self.assertEqual(self.out.read_bytes(), b"given")
        self.run_one("sys.stdout.write(repr(sys.stdin.read()))")
        self.assertEqual(self.out.read_bytes(), b"''")


class Answers(Base):
    def case(self, body, expect, **options):
        return Case("t", {"vela": program(body)}, expect, **options)

    def refuses(self, case, message, turns=1):
        runner = Runner(self.ctx, case)
        with self.assertRaisesRegex(ValueError, message):
            for _ in range(turns):
                runner.once("vela")

    def test_exact_output(self):
        Runner(self.ctx, self.case("print(5)", b"5\n")).once("vela")
        self.refuses(self.case("print(5)", b"6\n"), "wrong")
        self.refuses(self.case("pass", b"6\n"), "wrong")

    def test_false_and_assertions_mean_wrong(self):
        self.refuses(self.case("print(5)", lambda d: d == b"6\n"), "wrong")

        def check(data):
            assert data == b"6\n"
        self.refuses(self.case("print(5)", check), "wrong")

    def test_every_sample_is_checked(self):
        # Correct twice, wrong the third time.
        note = self.ctx.work / "count"
        body = f"p = {str(note)!r}\nn = len(open(p).read()) if os.path.exists(p) else 0\nopen(p, 'a').write('x')\nprint(n < 2)"
        self.refuses(self.case(body, b"True\n"), "wrong", 3)
        note.unlink()
        self.refuses(self.case(body, lambda d: d.decode()), "changed its answer", 3)

    def test_status_and_stderr(self):
        self.refuses(self.case("sys.exit('went wrong')", b""), "exited with 1\nwent wrong")
        Runner(self.ctx, self.case("sys.exit(1)", b"", status=1)).once("vela")

    def test_a_stale_file_cannot_pass(self):
        made = self.ctx.work / "made"
        made.write_bytes(b"old")
        self.refuses(self.case("pass", lambda d: made.read_bytes(), fresh=[made]), "No such file")
        with self.assertRaisesRegex(ValueError, "outside"):
            Runner(self.ctx, self.case("pass", b"", fresh=[Path(self.dir.name, "elsewhere")]))


class Locking(Base):
    def held(self):
        with open(harness.LOCK, "a") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return False
            except BlockingIOError:
                return True

    def test_holds_the_lock_only_while_timing(self):
        seen = []

        def expect(_):
            seen.append(self.held())
        self.assertFalse(self.held())
        row = measure(self.ctx, Case("t", {"vela": program("pass"), "rust": program("pass")}, expect), 2)
        self.assertFalse(self.held())
        self.assertEqual(seen[:2], [False, False])  # The first check needs no clock.
        self.assertEqual(seen[2:], [True] * (len(seen) - 2))
        self.assertEqual(row["lock"]["turns"], 1)

    def test_waits_for_the_holder_and_lets_others_in(self):
        other = open(harness.LOCK, "a")
        fcntl.flock(other, fcntl.LOCK_EX)
        threading.Timer(.4, other.close).start()
        with Lock(0) as lock:
            self.assertGreater(lock.waited, .2)
            between = []
            timer = threading.Timer(.1, lambda: between.append(self.held()))
            timer.start()
            self.assertTrue(lock.breathe())
            timer.join()
            self.assertEqual(between, [False])
            self.assertTrue(self.held())

    def test_children_do_not_inherit_the_lock(self):
        with Lock() as lock:
            self.assertFalse(os.get_inheritable(lock.file.fileno()))

    def test_a_failure_releases_the_lock(self):
        flag = self.ctx.work / "flag"
        body = f"p = {str(flag)!r}\nn = os.path.exists(p)\nopen(p, 'w').close()\nsys.exit(n)"
        with self.assertRaises(ValueError):
            measure(self.ctx, Case("t", {"vela": program(body)}, b""), 1)
        self.assertFalse(self.held())


class Orders(unittest.TestCase):
    def test_positions_and_neighbours_are_balanced(self):
        for n in range(2, 10):
            turns = verdict.orders([f"n{i}" for i in range(n)])
            places = Counter((i, x) for t in turns for i, x in enumerate(t))
            follows = Counter(p for t in turns for p in zip(t, t[1:]))
            self.assertEqual((len(places), len(set(places.values()))), (n * n, 1), n)
            self.assertEqual((len(follows), len(set(follows.values()))), (n * (n - 1), 1), n)

    def test_pairs(self):
        self.assertEqual(verdict.pairs(["vela", "rust", "vela map"]), [("vela", "rust"), ("vela map", "rust")])
        self.assertEqual(verdict.pairs(["vela old", "vela new"]), [("vela new", "vela old")])


def fake(times, family=1, passes=1, native=("vela", "rust"), **extra):
    """A report whose samples are given directly, in nanoseconds of CPU time."""
    names = list(times)
    turns = verdict.orders(names)
    rows = []
    for turn in range(passes):
        count = len(times[names[0]])
        row = {"area": "a", "case": "c", "turn": turn, "bytes": 0, "native": list(native),
               "answers": {n: "x" for n in names}, "commands": {}, "programs": {n: {} for n in names}, "inputs": {},
               "order": turns * (count // len(turns)), "load": [1, 1],
               "samples": {n: [{"cpu_ns": t, "wall_ns": t, "max_rss": 1} for t in v] for n, v in times.items()}, **extra}
        rows.append(verdict.judge(row, family, 14))
    return json.loads(json.dumps({"schema": 2, "rule": verdict.RULE, "rounds": len(times[names[0]]), "passes": passes,
                                  "paired": False, "family": family, "failures": [], "host": {"cores": 14},
                                  "checkouts": [], "rows": rows}))


def result(report):
    return next(iter(verdict.combined(report).values()))["cpu"]["verdict"]


class Verdicts(unittest.TestCase):
    def test_margin(self):
        for ratio, want in ((.969, "win"), (.971, "tie"), (1.0, "tie"), (1.029, "tie"), (1.031, "loss")):
            self.assertEqual(result(fake({"vela": [1000 * ratio] * 12, "rust": [1000] * 12})), want, ratio)

    def test_a_large_but_unsteady_gap_is_inconclusive(self):
        report = fake({"vela": [500] * 7 + [1500] * 5, "rust": [1000] * 12})
        self.assertEqual(result(report), "inconclusive")
        self.assertTrue(any("quartiles" in n for n in report["rows"][0]["noise"]))

    def test_more_comparisons_need_stronger_evidence(self):
        times = {"vela": [900] * 11 + [1100], "rust": [1000] * 12}
        self.assertEqual(result(fake(times)), "win")
        self.assertEqual(result(fake(times, family=40)), "inconclusive")

    def test_passes_must_agree(self):
        report = fake({"vela": [900] * 12, "rust": [1000] * 12}, passes=2)
        self.assertEqual(result(report), "win")
        report["rows"][1] = fake({"vela": [1000] * 12, "rust": [1000] * 12})["rows"][0]
        self.assertEqual(result(report), "unrepeated")
        self.assertFalse(verdict.strict(report))
        report["rows"].pop()
        self.assertEqual(result(report), "unrepeated")

    def test_strict_counts_native_rivals_and_needs_one(self):
        times = {"vela": [900] * 12, "rust": [1000] * 12, "ripgrep": [800] * 12}
        self.assertTrue(verdict.strict(fake(times)))
        self.assertFalse(verdict.strict(fake(times, native=("vela",))))
        self.assertFalse(verdict.strict(fake(times, native=("vela", "rust", "ripgrep"))))

    def test_noise_is_reported_and_changes_nothing(self):
        report = fake({"vela": [900] * 12, "rust": [1000] * 12}, load=[3, 40])
        self.assertIn("load average", report["rows"][0]["noise"][0])
        self.assertEqual(result(report), "win")
        slow = [{"cpu_ns": 100, "wall_ns": 100, "max_rss": 1, "efficiency_core_ns": 30}] * 4
        self.assertIn("efficiency", verdict.noise({"samples": {"vela": slow}, "load": [0]}, 14)[0])


class Audits(unittest.TestCase):
    def setUp(self):
        self.report = fake({"vela": [900.0 + i for i in range(12)], "rust": [1000] * 12}, passes=2)

    def breaks(self, message, change):
        report = copy.deepcopy(self.report)
        change(report)
        self.assertTrue(any(message in w for w in verdict.replay(report)), verdict.replay(report))

    def test_accepts_an_untouched_report(self):
        self.assertEqual(verdict.replay(self.report), [])

    def test_finds_each_edit(self):
        row = lambda r: r["rows"][0]  # noqa: E731
        self.breaks("medians do not follow", lambda r: row(r)["samples"]["vela"][6].update(cpu_ns=5000))
        self.breaks("versus do not follow", lambda r: row(r)["versus"][0]["cpu"].update(verdict="loss"))
        self.breaks("missing samples", lambda r: row(r)["samples"]["vela"].pop())
        self.breaks("unbalanced", lambda r: row(r)["order"].reverse())
        self.breaks("not positive", lambda r: row(r)["samples"]["rust"][0].update(wall_ns=0))
        self.breaks("other programs", lambda r: row(r)["programs"]["rust"].update(sha256="0"))
        self.breaks("noise do not follow", lambda r: row(r).update(load=[99]))
        self.breaks("fewer comparisons", lambda r: r.update(family=0.5))
        self.breaks("different rule", lambda r: r["rule"].update(margin=.01))
        self.breaks("failed", lambda r: r["failures"].append({}))
        self.breaks("unknown", lambda r: r.update(schema=1))


class Whole(Base):
    """Drive main() over a small area, including a paired run and the audit."""
    AREA = """
from harness import Case
def build(ctx): pass
def cases(ctx):
    body = "print(5)"
    return [Case("five", {"vela": [%r, "-c", body], "rust": [%r, "-c", body]}, b"5\\n"),
            Case("bad", {"vela": [%r, "-c", body]}, b"6\\n")]
""" % (PY, PY, PY)

    def main(self, *argv):
        text = io.StringIO()
        saved = sys.argv, harness.HERE
        cases = Path(self.dir.name, "cases")
        cases.mkdir(exist_ok=True)
        (cases / "tiny.py").write_text(self.AREA)
        sys.argv, harness.HERE = ["harness.py", *map(str, argv)], Path(self.dir.name)
        try:
            with contextlib.redirect_stdout(text), contextlib.redirect_stderr(text):
                code = harness.main()
        finally:
            sys.argv, harness.HERE = saved
        return code, text.getvalue()

    def test_report_survives_a_failed_case_and_audits(self):
        path = Path(self.dir.name, "out.json")
        code, text = self.main("tiny", "--rounds", 2, "--json", path, "--work", self.ctx.work)
        self.assertEqual(code, 1, text)
        report = json.loads(path.read_text())
        self.assertEqual([r["case"] for r in report["rows"]], ["five"])
        self.assertEqual(len(report["rows"][0]["programs"]["vela"]["sha256"]), 64)
        self.assertIn("python", report["host"]["tools"])
        code, text = self.main("tiny", "--only", "five", "--rounds", 2, "--repeat", 2, "--json", path, "--work", self.ctx.work)
        self.assertEqual(code, 0, text)
        code, text = self.main("--audit", path)
        self.assertEqual(code, 0, text)
        self.assertIn("consistent", text)

    def test_check_and_paired(self):
        code, text = self.main("tiny", "--check", "--only", "five", "--work", self.ctx.work)
        self.assertEqual((code, text), (0, "ok five\n"))
        code, text = self.main("tiny", "--only", "five", "--rounds", 2, "--paired", harness.ROOT, "--work", self.ctx.work)
        self.assertEqual(code, 0, text)
        self.assertIn("vela new / vela old", text)


if __name__ == "__main__":
    unittest.main()
