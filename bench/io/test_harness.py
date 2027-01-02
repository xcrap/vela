"""Unit tests for the harness. Run with python3.12 -B bench/io/test_harness.py.

They use their own lock file and small Python children, and never judge speed."""
import contextlib
import copy
import fcntl
import hashlib
import io
import json
import os
from collections import Counter
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import threading
import time
import tomllib
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harness  # noqa: E402
import verdict  # noqa: E402
import runner_priority  # noqa: E402
from harness import Case, Context, Lock, Runner, measure, sample  # noqa: E402

PY = sys.executable
BURN = "x = 0\nwhile time.process_time() < %s: x += 1\n"


def program(body):
    return [PY, "-c", "import os, sys, time\n" + body]


def timed(ctx, cases, rounds, **options):
    """Rows of cases that must all succeed."""
    rows = []
    for _, row in measure(ctx, cases, rounds, **options):
        if isinstance(row, Exception):
            raise row
        rows.append(row)
    return rows


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.saved, harness.LOCK = harness.LOCK, self.dir.name + "/lock"
        self.addCleanup(setattr, harness, "LOCK", self.saved)
        self.ctx = Context(self.dir.name + "/work", "small")
        self.out = self.ctx.work / "stdout"

    def run_one(self, body, **options):
        return sample(program(body), self.ctx.env, self.out, **options)


class Building(Base):
    def test_paired_stream_uses_the_previous_line_counter(self):
        old = Context(self.ctx.work, "small", Path(self.dir.name) / "old", "bin-old", True)
        source = old.root / "bench/io/programs/stream.vel"
        source.parent.mkdir(parents=True)
        source.write_text('if mode == "count" {}')
        self.ctx.only_vela = True
        stream = harness.load("stream")
        with mock.patch.object(harness, "load", return_value=stream), mock.patch.object(Context, "vela") as build, \
                mock.patch.object(Context, "run", side_effect=AssertionError("unexpected rival build")), \
                mock.patch.object(stream, "rows", return_value=b"one\n"), \
                mock.patch.object(stream, "table", return_value=b"1\t2\t3\n"):
            first = harness.gather("stream", [old, self.ctx])[0]
        self.assertEqual(build.call_args_list[0].args[0], source)
        self.assertEqual(first.commands["vela chunks old"][1], "count")
        self.assertEqual(first.commands["vela chunks new"][1], "countChunks")
        self.assertEqual(first.commands["vela chunks old"][2], first.commands["vela chunks new"][2])

    def test_paired_compressor_needs_no_external_compiler(self):
        self.ctx.only_vela = True
        compress = harness.load("compress")
        with mock.patch.object(self.ctx, "vela", return_value="program"), \
                mock.patch.object(compress, "corpus", return_value={}), \
                mock.patch.object(compress, "messages", return_value=mock.Mock(read_bytes=lambda: b"")), \
                mock.patch.object(compress, "MESSAGES", ()), \
                mock.patch.object(compress, "build_rust", side_effect=AssertionError("unexpected rival build")):
            compress.build(self.ctx)
        self.assertEqual(compress.PROGRAMS, {"vela": "program"})

    def test_builds_do_not_depend_on_the_shell(self):
        shell = {"SDKROOT": "/old", "RUSTFLAGS": "-C opt-level=0", "VELA_DRIVER": "reference", "VELA_LATER": "1"}
        with mock.patch.dict(os.environ, shell):
            env = Context(self.dir.name + "/other", "small").env
            self.assertEqual(os.environ["SDKROOT"], "/old")
        self.assertEqual(env, self.ctx.env)

    def test_names_the_compiler_driver(self):
        root = Path(self.dir.name, "checkout")
        (root / ".build/darwin-arm64").mkdir(parents=True)
        (root / ".build/darwin-arm64/vela-core").write_bytes(b"core")
        vela = root / "vela"
        vela.write_text('#!/bin/sh\nif [ "${VELA_DRIVER-}" = legacy ]; then echo "vela 1"; else echo "vela 1 · standalone compiler"; echo more; fi\n')
        vela.chmod(0o755)
        found = harness.checkout(root, self.ctx.env)["driver"]
        self.assertEqual((found["setting"], found["stage"], found["help"]), ("default", "0", "vela 1 · standalone compiler"))
        self.assertEqual(found["programs"]["vela-core"]["sha256"], hashlib.sha256(b"core").hexdigest())
        self.assertTrue(harness.standalone(found))
        for other in ({"VELA_DRIVER": "legacy"}, {"VELA_DRIVER": "reference"}, {"VELA_STAGE": "1"}):
            self.assertFalse(harness.standalone(harness.driver(root, dict(self.ctx.env, **other))), other)

    def test_rustc_gets_the_release_profile_of_the_cargo_projects(self):
        with mock.patch.object(self.ctx, "run") as run:
            self.ctx.rust("x.rs", "x")
        flags = " ".join(str(a) for a in run.call_args.args)
        for path in (harness.HERE).rglob("Cargo.toml"):
            profile = tomllib.loads(path.read_text())["profile"]["release"]
            self.assertEqual(profile.pop("opt-level", 3), 3, path)
            self.assertEqual(profile, {"lto": "fat", "codegen-units": 1, "panic": "abort"}, path)
        for flag in ("opt-level=3", "lto=fat", "codegen-units=1", "panic=abort", "target-cpu=native"):
            self.assertIn("-C " + flag, flags)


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

    @unittest.skipUnless(sys.platform == "linux", "Linux child subreaper")
    def test_leaves_no_children_and_restores_subreaper(self):
        import ctypes
        def setting():
            value = ctypes.c_int()
            self.assertEqual(ctypes.CDLL(None).prctl(37, ctypes.byref(value), 0, 0, 0), 0)
            return value.value

        before = setting()
        for code, problem in (("if os.fork() == 0: time.sleep(20)", "left a child"),
                              ("os.fork()\ntime.sleep(20)", "stopped after")):
            with self.assertRaisesRegex(ValueError, problem):
                self.run_one("print(os.getpid(), flush=True)\n" + code, timeout=1)
            self.assertEqual(setting(), before)
            with self.assertRaises(ProcessLookupError):
                os.killpg(int(self.out.read_text()), 0)

    def test_refuses_a_child_that_outlives_the_program(self):
        with self.assertRaisesRegex(ValueError, "left a child"):
            self.run_one("if os.fork() == 0: time.sleep(20)")

    @unittest.skipUnless(harness.DARWIN, "macOS")
    def test_an_empty_group_is_not_a_child(self):
        # A busy Mac answers EPERM for a group that has just become empty.
        with mock.patch.object(harness.os, "killpg", side_effect=PermissionError):
            self.assertEqual(self.run_one("pass")["status"], 0)
            with self.assertRaisesRegex(ValueError, "left a child"):
                self.run_one("if os.fork() == 0: time.sleep(1)")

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

    def watch(self, name, log):
        """Note whether the lock is held each time a harness function runs."""
        original = getattr(harness, name)
        self.addCleanup(setattr, harness, name, original)

        def noted(*args):
            log.append(self.held())
            value = original(*args)
            log.append(self.held())
            return value
        setattr(harness, name, noted)

    def rounds(self, expect, rounds=6, count=1, budget=8, **options):
        """Time two programs and return the rows, the lock states seen by each run
        and check, and whether the lock was free before each hold."""
        runs, checks, free = [], [], []
        self.watch("sample", runs)
        self.watch("answer", checks)
        enter = Lock.__enter__
        self.addCleanup(setattr, Lock, "__enter__", enter)

        def noted(lock):
            free.append(not self.held())
            return enter(lock)
        Lock.__enter__ = noted
        cases = [Case(f"t{i}", {"vela": program("pass"), "rust": program("pass")}, expect, **options) for i in range(count)]
        return timed(self.ctx, cases, rounds, budget=budget), runs, checks, free

    def test_held_for_every_timed_run_and_free_between_holds(self):
        (row,), runs, checks, free = self.rounds(b"")
        self.assertEqual(free, [True] * 2)
        self.assertEqual(runs[:4], [False] * 4)  # The first check reads no clock.
        self.assertEqual(runs[4:], [True] * 2 * (2 + 6 + 2 + 6))  # Each half warms two programs and times three rounds.
        self.assertEqual(checks, [False] * 2 * (2 + 6 * 2))  # Exact bytes are compared after release.
        self.assertEqual({n: len(v) for n, v in row["samples"].items()}, {"vela": 6, "rust": 6})
        self.assertEqual([h["rounds"] for h in row["holds"]], [[0, 1], [2, 3, 4, 5]])
        for hold in row["holds"]:
            self.assertEqual(set(hold), {"id", "rounds", "waited_s", "held_s", "load", "load_after"})
            self.assertGreater(hold["held_s"], 0)

    def test_short_cases_share_holds_but_their_halves_do_not(self):
        rows, _, _, free = self.rounds(b"", 4, 3)
        self.assertEqual(len(free), 2)
        self.assertEqual([r["case"] for r in rows], ["t0", "t1", "t2"])
        ids = {tuple(h["id"] for h in r["holds"]) for r in rows}
        self.assertEqual(len(ids), 1)
        self.assertEqual(len(set(ids.pop())), 2)

    def test_a_long_round_gets_a_hold_of_its_own(self):
        (row,), runs, _, free = self.rounds(b"", 4, budget=.001)
        self.assertEqual(free, [True] * 4)
        self.assertEqual([h["rounds"] for h in row["holds"]], [[0], [1], [2], [3]])
        self.assertEqual(len(runs[4:]), 2 * 4 * 3)  # One warm-up and two timed runs each.

    def test_stops_near_the_budget(self):
        case = Case("t", {"vela": program("time.sleep(.2)"), "rust": program("time.sleep(.2)")}, b"")
        row, = timed(self.ctx, [case], 8, budget=1.5)
        for hold in row["holds"]:
            if len(hold["rounds"]) > 1:
                last = max(a["wall_ns"] + b["wall_ns"] for a, b in zip(*row["samples"].values())) / 1e9
                self.assertLess(hold["held_s"], 1.5 + last)
        self.assertGreaterEqual(len(row["holds"]), 3)
        self.assertEqual([i for h in row["holds"] for i in h["rounds"]], list(range(8)))

    def test_warming_leaves_time_for_the_round(self):
        case = Case("t", {n: program("time.sleep(.3)") for n in ("vela", "rust", "blood")}, b"")
        run = Runner(self.ctx, case)
        run.verify()
        run.plan(6)
        self.assertGreater(run.length, .9)  # The wait counts, not only the CPU time.
        for length, warmed in ((.9, 3), (1.7, 1)):
            run.length, started = length, []
            with mock.patch.object(run, "start", side_effect=lambda name: (started.append(name), time.sleep(.3))):
                run.warm(4, time.monotonic() - (0 if warmed == 3 else 2.1))
            self.assertEqual(len(started), warmed)

    def test_much_waiting_output_ends_a_hold(self):
        self.addCleanup(setattr, harness, "BACKLOG", harness.BACKLOG)
        harness.BACKLOG = 1000
        big = program("sys.stdout.write('x' * 600)")
        row, = timed(self.ctx, [Case("t", {"vela": big, "rust": big}, b"x" * 600)], 6)
        self.assertEqual(len(row["holds"]), 6)
        self.assertEqual(list(self.ctx.work.glob("timed-*")), [])

    def test_a_check_that_may_read_files_stays_inside_the_hold(self):
        _, _, checks, _ = self.rounds(lambda data: data.decode(), 2)
        self.assertEqual(checks, [False] * 4 + [True] * 8)
        _, _, checks, _ = self.rounds(lambda data: data.decode(), 2, stdout_only=True)
        self.assertEqual(set(checks), {False})

    def test_every_timed_output_is_checked(self):
        # One check and one warm-up come first, so run 6 is the fourth of the
        # six rounds in the first hold. Later ones are correct again.
        note = self.ctx.work / "count"
        body = f"open({str(note)!r}, 'a').write('x')\nprint(os.path.getsize({str(note)!r}) != 6)"
        for expect, message in ((b"True\n", "wrong"), (lambda d: d.decode(), "changed its answer")):
            note.unlink(missing_ok=True)
            case = Case("t", {"vela": program(body)}, expect, stdout_only=True)
            (_, found), = measure(self.ctx, [case], 12)
            self.assertRegex(str(found), message)

    def test_a_failure_spares_the_other_cases(self):
        flag = self.ctx.work / "flag"
        body = f"p = {str(flag)!r}\nn = os.path.exists(p)\nopen(p, 'w').close()\nsys.exit(n)"
        good = {"vela": program("pass"), "rust": program("pass")}
        cases = [Case("a", good, b""), Case("bad", {"vela": program(body)}, b""), Case("b", good, b"")]
        found = {c.name: r for c, r in measure(self.ctx, cases, 2)}
        self.assertRegex(str(found.pop("bad")), "exited with 1")
        self.assertEqual({n: len(r["samples"]["vela"]) for n, r in found.items()}, {"a": 2, "b": 2})
        self.assertFalse(self.held())

    def test_an_output_named_in_the_command_is_not_an_input(self):
        made, given = self.ctx.data / "made", self.ctx.data / "given"
        given.write_bytes(b"given")
        made.write_bytes(b"from an earlier run")
        copy = ["/bin/cp", str(given), str(made)]
        row, = timed(self.ctx, [Case("t", {"vela": copy}, b"")], 2)
        self.assertEqual(list(row["inputs"]), [str(given)])

    def test_a_changed_input_is_refused(self):
        given = self.ctx.data / "given"
        given.write_bytes(b"given")
        note = self.ctx.work / "count"
        body = (f"n = open({str(note)!r}, 'a').write('x')\n"
                f"if os.path.getsize({str(note)!r}) == 3: open(sys.argv[1], 'a').write('more')")
        (_, found), = measure(self.ctx, [Case("t", {"vela": program(body) + [str(given)]}, b"")], 4)
        self.assertRegex(str(found), "changed while timing")

    def test_another_team_gets_in_between_holds_and_never_during_one(self):
        stop, turns, runs = threading.Event(), [], []
        original = harness.sample
        self.addCleanup(setattr, harness, "sample", original)

        def noted(*args):
            start = time.monotonic()
            value = original(*args)
            runs.append((start, time.monotonic()))
            return value
        harness.sample = noted

        def rival():
            while not stop.is_set():
                with open(harness.LOCK, "a") as file:
                    fcntl.flock(file, fcntl.LOCK_EX)
                    start = time.monotonic()
                    time.sleep(.01)
                    turns.append((start, time.monotonic()))
                time.sleep(.001)
        other = threading.Thread(target=rival)
        other.start()
        try:
            row, = timed(self.ctx, [Case("t", {"vela": program("pass"), "rust": program("pass")}, b"")], 8, budget=.001)
        finally:
            stop.set()
            other.join()
        runs = runs[2:]  # Skip the first check.
        holds = [(runs[3 * i][0], runs[3 * i + 2][1]) for i in range(8)]
        for a, b in holds:
            self.assertFalse([t for t in turns if t[0] < b and a < t[1]])
        between = sum(any(a[1] <= t[0] <= b[0] for t in turns) for a, b in zip(holds, holds[1:]))
        self.assertGreaterEqual(between, 5)
        self.assertGreater(sum(h["waited_s"] for h in row["holds"]), 0)

    def test_patience_is_shared_by_every_case(self):
        left = [.3]
        with open(harness.LOCK, "a") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            harness.quiet(left)
            self.assertEqual(left, [0])
            start = time.monotonic()
            harness.quiet(left)
            self.assertLess(time.monotonic() - start, .2)

    def test_waits_for_the_holder(self):
        other = open(harness.LOCK, "a")
        fcntl.flock(other, fcntl.LOCK_EX)
        threading.Timer(.4, other.close).start()
        with Lock() as lock:
            self.assertGreater(lock.waited, .2)
            self.assertTrue(self.held())
        self.assertFalse(self.held())

    def test_children_do_not_inherit_the_lock(self):
        with Lock() as lock:
            self.assertFalse(os.get_inheritable(lock.file.fileno()))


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
               "order": turns * (count // len(turns)),
               "holds": [{"id": i, "rounds": list(r), "waited_s": 0, "held_s": 1, "load": 1, "load_after": 1}
                         for i, r in enumerate((range(count // 2), range(count // 2, count)))],
               "samples": {n: [{"cpu_ns": t, "wall_ns": t, "max_rss": 1} for t in v] for n, v in times.items()}, **extra}
        rows.append(verdict.judge(row, family, 14))
    return json.loads(json.dumps({"schema": 4, "rule": verdict.RULE, "rounds": len(times[names[0]]), "passes": passes,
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
        report = fake({"vela": [900] * 12, "rust": [1000] * 12}, holds=[{"waited_s": 0, "held_s": 1, "load": 3, "load_after": x} for x in (3, 40)])
        self.assertIn("load average", report["rows"][0]["noise"][0])
        self.assertEqual(result(report), "win")
        slow = [{"cpu_ns": 100, "wall_ns": 100, "max_rss": 1, "efficiency_core_ns": 30}] * 4
        self.assertIn("efficiency", verdict.noise({"samples": {"vela": slow}, "holds": [{"load": 0}]}, 14)[0])


class Audits(unittest.TestCase):
    def setUp(self):
        self.report = fake({"vela": [900.0 + i for i in range(12)], "rust": [1000] * 12}, passes=2)

    def breaks(self, message, change):
        report = copy.deepcopy(self.report)
        change(report)
        self.assertTrue(any(message in w for w in verdict.replay(report)), verdict.replay(report))

    def test_accepts_an_untouched_report(self):
        self.assertEqual(verdict.replay(self.report), [])

    def test_still_reads_version_3(self):
        report = copy.deepcopy(self.report)
        report["schema"] = 3
        for row in report["rows"]:
            row["holds"] = [{"waited_s": 0, "held_s": 1, "load": 1}] * 12
        self.assertEqual(verdict.replay(report), [])

    def test_finds_each_edit(self):
        row = lambda r: r["rows"][0]  # noqa: E731
        self.breaks("medians do not follow", lambda r: row(r)["samples"]["vela"][6].update(cpu_ns=5000))
        self.breaks("versus do not follow", lambda r: row(r)["versus"][0]["cpu"].update(verdict="loss"))
        self.breaks("missing samples", lambda r: row(r)["samples"]["vela"].pop())
        self.breaks("missing samples", lambda r: row(r)["holds"].pop())
        self.breaks("missing samples", lambda r: row(r)["holds"][0]["rounds"].append(6))
        self.breaks("single hold", lambda r: row(r).update(holds=[dict(row(r)["holds"][0], rounds=list(range(12)))]))
        self.breaks("unbalanced", lambda r: row(r)["order"].reverse())
        self.breaks("not positive", lambda r: row(r)["samples"]["rust"][0].update(wall_ns=0))
        self.breaks("other programs", lambda r: row(r)["programs"]["rust"].update(sha256="0"))
        self.breaks("noise do not follow", lambda r: row(r)["holds"][0].update(load=99))
        self.breaks("fewer comparisons", lambda r: r.update(family=0.5))
        self.breaks("different rule", lambda r: r["rule"].update(margin=.01))
        self.breaks("failed", lambda r: r["failures"].append({}))
        self.breaks("unknown", lambda r: r.update(schema=1))

    def test_an_unfinished_report_is_never_consistent(self):
        finished = dict(schema=5, complete=True, planned=len(self.report["rows"]))
        self.breaks("stopped early, after 2 of 2", lambda r: r.update(finished, complete=False))
        self.breaks("stopped early, after 2 of an unknown", lambda r: r.update(finished, complete=False, planned=None))
        self.breaks("do not add up", lambda r: r.update(finished, planned=3))
        self.assertEqual(verdict.replay(dict(self.report, **finished)), [])


NORMAL = {"nice": 0, "background": False, "qos": "user interactive", "disk": "default"}


class Priority(Base):
    """Programs inherit a lowered priority, so nothing may be timed with one.
    These tests start real processes, since the tests themselves may run at nice 5."""
    def state(self, *prefix, inherited=False):
        """What a process started like this finds, or a program that it samples."""
        ask = "import json, harness; print(json.dumps(harness.priority()))"
        if inherited:
            out = str(self.ctx.work / "state")
            ask = (f"import os, sys, harness; harness.sample([sys.executable, '-B', '-c', {ask!r}], dict(os.environ), {out!r}); "
                   f"print(open({out!r}).read())")
        done = subprocess.run([*prefix, PY, "-B", "-c", ask], cwd=Path(harness.__file__).parent, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_runner_checks_both_parent_and_sampled_child(self):
        slow = dict(NORMAL, qos="utility")
        with contextlib.redirect_stderr(io.StringIO()), mock.patch.object(runner_priority, "probe") as probe:
            for states in ([slow, NORMAL], [NORMAL, slow], [NORMAL, NORMAL]):
                probe.return_value = states
                self.assertEqual(runner_priority.foreground(), slow not in states)

    def test_runner_does_not_time_a_throttled_child(self):
        folder = Path(self.dir.name)
        args = ["runner_priority.py", "--once", str(folder), "batch"]
        with mock.patch.object(sys, "argv", args), mock.patch.object(runner_priority, "normal_priority"), \
                mock.patch.object(runner_priority, "foreground", return_value=False), \
                mock.patch.object(harness, "main") as main, contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(runner_priority.main(), 3)
            main.assert_not_called()
        self.assertEqual((folder / "status").read_text(), "3")

    def test_runner_removes_its_job_on_an_error(self):
        folder = Path(self.dir.name)
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run, \
                mock.patch.object(time, "sleep", side_effect=RuntimeError("stop")):
            with self.assertRaisesRegex(RuntimeError, "stop"):
                runner_priority.interactive(folder)
        self.assertEqual([call.args[0][1] for call in run.call_args_list], ["bootstrap", "bootout"])

    def test_runner_uses_a_real_sample(self):
        parent, child = runner_priority.probe()
        self.assertEqual(parent["nice"], os.nice(0))
        self.assertEqual(child["nice"], parent["nice"])

    def test_nice_is_seen_and_inherited(self):
        for inherited in (False, True):
            state = self.state("nice", "-n", "5", inherited=inherited)
            self.assertEqual(state["nice"], os.nice(0) + 5)
            self.assertIn(f"nice {os.nice(0) + 5}", verdict.lowered(state))

    @unittest.skipUnless(harness.DARWIN, "macOS")
    def test_every_taskpolicy_is_seen_and_inherited(self):
        for options, text in ((("-b",), "the background state"), (("-c", "utility"), "the utility QoS class"),
                              (("-c", "background"), "the background QoS class"), (("-d", "throttle"), "the throttle disk policy")):
            for inherited in (False, True):
                with self.subTest(options=options, inherited=inherited):
                    self.assertIn(text, verdict.lowered(self.state("taskpolicy", *options, inherited=inherited)))

    def test_zsh_lowers_what_it_starts_in_the_background(self):
        if not Path("/bin/zsh").exists():
            self.skipTest("no zsh")
        ask = f"cd {Path(harness.__file__).parent}; {PY} -B -c 'import harness; print(harness.priority()[\"nice\"])' & wait"
        for setup, more in (("", 5), ("setopt nobgnice; ", 0)):
            done = subprocess.run(["/bin/zsh", "-fc", setup + ask], capture_output=True, text=True)
            self.assertEqual(done.stdout.strip(), str(os.nice(0) + more), done.stderr)

    def test_a_normal_process_is_fine(self):
        self.assertEqual(verdict.lowered(NORMAL), "")
        self.assertEqual(verdict.lowered({"nice": 0}), "")
        self.assertIn("nice -5", verdict.lowered({"nice": -5}))

    def test_programs_that_time_refuse_to_start(self):
        folder = Path(harness.__file__).parent
        for name, arguments in (("harness.py", ["file"]), ("map_cold.py", ["--only", "none"]), ("compare.py", ["run", "--out", self.dir.name + "/out"])):
            with self.subTest(name):
                done = subprocess.run(["nice", "-n", "5", PY, "-B", folder / name, *arguments], capture_output=True, text=True, timeout=60)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("not timing anything: this process has nice", done.stderr)
                self.assertIn("setopt nobgnice", done.stderr)
                self.assertEqual(done.stdout, "")
        self.assertFalse(Path(self.dir.name, "out").exists())


class Whole(Base):
    """Drive main() over a small area, including a paired run and the audit."""
    def setUp(self):
        super().setUp()
        patch = mock.patch.object(harness, "priority", lambda: NORMAL)
        patch.start()
        self.addCleanup(patch.stop)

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
        self.assertEqual([f.get("case") for f in report["failures"]], ["bad"])  # It came after the last row.
        self.assertEqual(len(report["rows"][0]["programs"]["vela"]["sha256"]), 64)
        self.assertIn("python", report["host"]["tools"])
        self.assertEqual(report["host"]["priority"], NORMAL)
        code, text = self.main("tiny", "--only", "five", "--rounds", 2, "--repeat", 2, "--json", path, "--work", self.ctx.work)
        self.assertEqual(code, 0, text)
        code, text = self.main("--audit", path)
        self.assertEqual(code, 0, text)
        self.assertIn("consistent", text)
        self.assertTrue(json.loads(path.read_text())["complete"])
        self.assertEqual(json.loads(Path(f"{path}.previous").read_text()), report)
        self.assertEqual(list(Path(self.dir.name).glob(".*partial")), [])

    def stopped(self, how):
        """Stop a real run during its second case. Returns the report's path and
        the process number of the program that was being timed."""
        folder = Path(self.dir.name)
        path, mark = folder / "out.json", folder / "pid"
        path.write_text(json.dumps({"complete": True, "old": 1}))
        (folder / "cases").mkdir(exist_ok=True)
        (folder / "cases" / "tiny.py").write_text("""
from harness import Case
def build(ctx): pass
def cases(ctx):
    return [Case("quick", {"vela": [%r, "-c", "print(5)"]}, b"5\\n"),
            Case("endless", {"vela": [%r, "-c", "import os, time; open(%r, 'w').write(str(os.getpid())); time.sleep(50)"]}, b"")]
""" % (PY, PY, str(mark)))
        run = subprocess.Popen([PY, "-B", "-c", "import sys, pathlib, harness\n"
                                "harness.LOCK, harness.HERE = sys.argv.pop(1), pathlib.Path(sys.argv.pop(1))\n"
                                "harness.priority = lambda: {'nice': 0}\n"
                                "sys.exit(harness.main())", harness.LOCK, folder, "tiny", "--rounds", "2", "--json", path,
                                "--work", self.ctx.work], cwd=Path(harness.__file__).parent,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end = time.monotonic() + 60
            while not (mark.exists() and mark.read_text()):
                self.assertIsNone(run.poll())
                self.assertLess(time.monotonic(), end)
                time.sleep(.05)
            run.send_signal(how)
            run.wait(30)
        finally:
            run.kill()
            run.wait()
        return path, int(mark.read_text())

    def test_a_killed_run_is_not_mistaken_for_a_finished_one(self):
        path, timed = self.stopped(signal.SIGKILL)
        os.kill(timed, signal.SIGKILL)  # Nobody else could.
        report = json.loads(path.read_text())
        self.assertFalse(report["complete"])
        self.assertNotIn("old", report)
        code, text = self.main("--audit", path)
        self.assertEqual(code, 1, text)
        self.assertIn("stopped early", text)
        self.assertEqual(json.loads(Path(f"{path}.previous").read_text())["old"], 1)

    def test_a_terminated_run_ends_the_program_it_was_timing(self):
        path, timed = self.stopped(signal.SIGTERM)
        self.assertFalse(json.loads(path.read_text())["complete"])
        with self.assertRaises(ProcessLookupError):
            os.kill(timed, 0)

    def test_stored_files_are_whole(self):
        path = Path(self.dir.name, "a", "input")
        harness.store(path, b"one")
        with mock.patch.object(Path, "replace", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            harness.store(path, b"two")  # stopped before the last step
        self.assertEqual(path.read_bytes(), b"one")

        def parts():
            yield b"th"
            raise ValueError("stopped between two parts")
        with self.assertRaises(ValueError):
            harness.store(path, parts())
        self.assertEqual(path.read_bytes(), b"one")
        harness.store(path, (part for part in (b"thr", b"ee")))
        self.assertEqual(path.read_bytes(), b"three")

    def test_an_area_without_cases_is_named(self):
        folder, path = Path(self.dir.name), Path(self.dir.name, "out.json")
        (folder / "cases").mkdir(exist_ok=True)
        (folder / "cases" / "later.py").write_text("def build(ctx): pass\ndef cases(ctx): return []\n")
        with mock.patch.object(harness, "HERE", folder):
            code, text = self.main("tiny", "later", "--only", "five", "--rounds", 2, "--json", path, "--work", self.ctx.work)
        self.assertEqual(code, 0, text)
        self.assertEqual(json.loads(path.read_text())["empty"], ["later"])
        self.assertIn("later had no cases", self.main("--audit", path)[1])

    def test_check_saves_nothing_and_says_so(self):
        with self.assertRaises(SystemExit):
            self.main("tiny", "--check", "--json", Path(self.dir.name, "out.json"))

    def test_a_lowered_priority_stops_timing_but_not_checking(self):
        path = Path(self.dir.name, "out.json")
        with mock.patch.object(harness, "priority", lambda: dict(NORMAL, nice=5)):
            code, text = self.main("tiny", "--only", "five", "--rounds", 2, "--json", path, "--work", self.ctx.work)
            self.assertEqual(code, 3)
            self.assertIn("nice 5", text)
            self.assertFalse(path.exists())
            code, text = self.main("tiny", "--check", "--only", "five", "--work", self.ctx.work)
        self.assertEqual(code, 0, text)
        self.assertIn("warning: this process has nice 5", text)
        self.assertIn("ok five", text)

    def test_the_audit_names_a_lowered_priority(self):
        path = Path(self.dir.name, "out.json")
        self.main("tiny", "--only", "five", "--rounds", 2, "--json", path, "--work", self.ctx.work)
        report = json.loads(path.read_text())
        self.assertEqual(report["scale"], "full")
        report["host"]["priority"]["nice"] = 5
        path.write_text(json.dumps(report))
        code, text = self.main("--audit", path)
        self.assertEqual(code, 1)
        self.assertIn("everything ran with nice 5", text)
        del report["host"]["priority"]
        path.write_text(json.dumps(report))
        self.assertIn("does not record its priority", self.main("--audit", path)[1])

    def test_check_and_paired(self):
        code, text = self.main("tiny", "--check", "--only", "five", "--work", self.ctx.work)
        self.assertEqual(code, 0, text)
        self.assertRegex(text, r"^ok five(   M instructions: vela [\d.]+, rust [\d.]+)?\n$")
        code, text = self.main("tiny", "--only", "five", "--rounds", 2, "--paired", harness.ROOT, "--work", self.ctx.work)
        self.assertEqual(code, 0, text)
        self.assertIn("vela new / vela old", text)


if __name__ == "__main__":
    unittest.main()
