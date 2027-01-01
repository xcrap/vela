#!/usr/bin/env python3
"""Check the GPU runner with fake workers. Nothing here measures anything."""
import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

import build
import protocol
from protocol import Program, Rejected, parse
import run

DISPATCH = "vela-gpu: dispatch kernel=vela_k0 place=fill n=8 gpu_ns=40 wall_ns=90 zero_copy=1 copied_bytes=0"

# A worker with a chosen elapsed time. It follows PROTOCOL.md except for the
# fault named in its first argument.
FAKE = '''
import os, sys, time
fault, wall, log, workload, size, reps = sys.argv[1:7]
if workload != "fill":
    sys.exit(2)
# time.monotonic_ns can count from the start of each process.
now = lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC)
started = now()
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
say = lambda text: print(text, flush=True)
trace = "{}: dispatch kernel=k place=fill n=8 gpu_ns={} wall_ns=90 zero_copy=1 copied_bytes=0"
prefix = "metal" if fault == "foreign" else "vela-gpu"
device = fault not in ("cpu", "slow", "wrong", "late")
if device:
    print(trace.format(prefix, 7), file=sys.stderr, flush=True)
for number in range(int(reps)):
    say("begin")
    if device and not (fault == "silent" and number == int(reps) - 1):
        print(trace.format(prefix, 0 if fault == "zero" else 40), file=sys.stderr, flush=True)
    if fault == "fallback":
        print("vela-gpu: fallback kernel=k place=fill reason=fault code=4", file=sys.stderr, flush=True)
    say("sample " + str(int(wall) * (1 if device else int(size))))
if fault == "late":
    with open(log + ".count", "a+") as count:
        count.write("x")
        count.seek(0)
        fault = "wrong" if len(count.read()) > 3 else fault
say("checksum " + ("12" if fault == "wrong" else "11"))
with open(log, "a") as out:
    out.write(f"{os.environ.get('FAKE_OWNER', '')} {started} {now()}\\n")
if fault == "crash":
    sys.exit(70)
'''

NATIVE = '''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
const char source[] = "kernel void bench_fill(uint i) {}";
const char *volatile prefix = "bench_";
int main(int argc, char **argv) {
    char name[32];
    snprintf(name, sizeof name, "%sfill", prefix);
    setvbuf(stdout, NULL, _IOLBF, 0);
    if (argc < 4 || strcmp(argv[1], "fill")) return 2;
    if (!strstr(source, name)) return 3;
    for (int i = 0; i < atoi(argv[3]); i++) {
        puts("begin");
        fflush(stdout);
        fprintf(stderr, "metal: dispatch kernel=%s place=fill n=8 gpu_ns=40 wall_ns=90 zero_copy=1 copied_bytes=0\\n", name);
        puts("sample 900");
    }
    fflush(stdout);
    fprintf(stderr, "metal: summary device=%s\\n", name);
    puts("checksum 11");
    return 0;
}
'''


def text(*lines):
    return "\n".join(lines) + "\n"


class Workers(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="vela-gpu-test-")
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.lock = str(self.tmp / "lock")
        self.log = self.tmp / "log"
        (self.tmp / "fake.py").write_text(FAKE)

    def fake(self, name, fault="cpu", wall=100, evidence=None, env=None):
        return Program(name, [sys.executable, "-I", self.tmp / "fake.py", fault, wall, self.log], evidence, env)

    def options(self, **changes):
        return types.SimpleNamespace(**{"check": False, "cold": 0, "rounds": 6, "reps": 3, **changes})

    def measure(self, programs, sizes=(8,), **changes):
        return run.measure(programs, "fill", sizes, self.options(**changes), self.tmp, run.Turn(self.lock))


class Protocol(unittest.TestCase):
    def reject(self, pattern, lines, reps=1, evidence="vela-gpu"):
        with self.assertRaisesRegex(Rejected, pattern):
            parse(text(*lines), reps, evidence)

    def test_dispatches_belong_to_their_repetition(self):
        got = parse(text(DISPATCH, "begin", DISPATCH, DISPATCH, "sample 200", DISPATCH, "begin", DISPATCH,
                         "sample 100", DISPATCH, "checksum 11", "vela-gpu: summary device=M dispatches=6"),
                    2, "vela-gpu")
        self.assertEqual([s["gpu_ns"] for s in got["samples"]], [80, 40])
        self.assertEqual([s["dispatches"] for s in got["samples"]], [2, 1])
        self.assertEqual([s["places"] for s in got["samples"]], [{"fill n=8": 2}, {"fill n=8": 1}])
        self.assertEqual(got["checksum"], 11)
        self.assertEqual(got["trace_summary"], "device=M dispatches=6")

    def test_missing_evidence(self):
        self.reject("repetition 1 has no trace line", ["begin", "sample 200", "checksum 1"])
        # A dispatch during input preparation proves nothing about the work.
        self.reject("repetition 1 has no trace line", [DISPATCH, "begin", "sample 200", DISPATCH, "checksum 1"])
        self.reject("repetition 2 has no trace line",
                    ["begin", DISPATCH, "sample 200", "begin", "sample 200", "checksum 1"], 2)

    def test_false_evidence(self):
        fallback = "vela-gpu: fallback kernel=vela_k0 place=fill reason=fault code=4"
        self.reject("fell back to the CPU: fault", ["begin", DISPATCH, fallback, "sample 200", "checksum 1"])
        self.reject("without device time",
                    ["begin", DISPATCH.replace("gpu_ns=40", "gpu_ns=0"), "sample 200", "checksum 1"])
        self.reject("without a whole gpu_ns",
                    ["begin", DISPATCH.replace("gpu_ns=40", "gpu_ns=-4"), "sample 200", "checksum 1"])
        self.reject("more device time than elapsed", ["begin", DISPATCH, "sample 39", "checksum 1"])
        self.reject("expected metal trace lines", ["begin", DISPATCH, "sample 200", "checksum 1"], 1, "metal")
        self.reject("CPU program printed", ["begin", DISPATCH, "sample 200", "checksum 1"], 1, None)

    def test_the_automatic_mode_may_choose_the_cpu(self):
        got = parse(text("begin", "sample 200", "begin", DISPATCH, "sample 300", "checksum 1"), 2, "auto")
        self.assertEqual([s["dispatches"] for s in got["samples"]], [0, 1])

    def test_malformed_output(self):
        self.reject("expected 2 samples, got 1", ["begin", "sample 9", "checksum 1"], 2, None)
        self.reject("no checksum", ["begin", "sample 9"], 1, None)
        self.reject("unexpected output: 'sample 9'", ["sample 9", "checksum 1"], 1, None)
        self.reject("unexpected output: 'sample 0'", ["begin", "sample 0", "checksum 1"], 1, None)
        self.reject("unexpected output: 'hello'", ["hello", "begin", "sample 9", "checksum 1"], 1, None)
        self.reject("unexpected output: 'checksum", ["begin", "sample 9", f"checksum {2 ** 64}"], 1, None)
        self.reject("output after the checksum", ["begin", "sample 9", "checksum 1", "checksum 1"], 1, None)

    def test_settings_of_the_caller_do_not_leak(self):
        with mock.patch.dict(os.environ, {"VELA_GPU": "off", "MTL_DEBUG_LAYER": "1", "KEPT": "1"}):
            env = protocol.environment({"VELA_GPU_TRACE": "1"})
        self.assertEqual((env.get("VELA_GPU"), env.get("MTL_DEBUG_LAYER"), env["KEPT"], env["VELA_GPU_TRACE"]),
                         (None, None, "1", "1"))


class Variants(unittest.TestCase):
    def test_programs_that_a_workload_adds(self):
        found = [Program("rust-1", ["r"], extra=[1]), Program("rust-14", ["r"], extra=[14]),
                 Program("metal", ["m"], "metal"), Program("vela", ["v"])]
        self.assertEqual(build.variants(found, {}), [])
        added = build.variants(found, {"metal_modes": ["batch"], "rust_reference": "byRows"})
        self.assertEqual([(p.name, p.evidence, p.arguments("product", 8, 2)) for p in added],
                         [("metal-batch", "metal", ["product", "8", "2", "batch"]),
                          ("rust-1:byRows", None, ["byRows", "8", "2", "1"]),
                          ("rust-14:byRows", None, ["byRows", "8", "2", "14"])])


class Verdicts(unittest.TestCase):
    def test_compare(self):
        self.assertEqual(run.compare([50] * 9, [100] * 9)["verdict"], "win")
        self.assertEqual(run.compare([100] * 9, [50] * 9)["verdict"], "loss")
        self.assertEqual(run.compare([99] * 9, [100] * 9)["verdict"], "inconclusive")
        self.assertEqual(run.compare([50] * 7 + [200] * 2, [100] * 9)["verdict"], "inconclusive")
        self.assertEqual(run.compare([50] * 8 + [200], [100] * 9)["verdict"], "win")
        self.assertEqual(run.compare([100] * 9, [100] * 9)["verdict"], "inconclusive")

    def test_crossover_needs_every_larger_size(self):
        self.assertEqual(run.crossover({1: "loss", 2: "win", 4: "win"}), 2)
        self.assertEqual(run.crossover({1: "win", 2: "loss", 4: "win"}), 4)
        self.assertIsNone(run.crossover({1: "win", 2: "win", 4: "inconclusive"}))
        self.assertIsNone(run.crossover({1: "win", 2: "rejected"}))
        self.assertIsNone(run.crossover({}))


class Summary(unittest.TestCase):
    def test_cpu_repetitions_do_not_lower_the_device_time(self):
        samples = [{"gpu_ns": n} for n in (900, 0, 50, 70)]
        self.assertEqual(run.device_times([{"program": "vela-auto", "samples": samples},
                                           {"program": "vela", "samples": [{"gpu_ns": 0}] * 3}]),
                         {"vela-auto": {"median_ns": 60, "on_device": 2, "repetitions": 3}})

    def test_rivals(self):
        names = ["vela-gpu", "vela-auto", "vela", "metal", "metal-batch", "rust-1"]
        self.assertEqual(run.rivals("vela-gpu", names), ["vela", "metal", "metal-batch", "rust-1"])
        self.assertEqual(run.rivals("vela-auto", names), ["vela", "rust-1"])
        self.assertEqual(run.rivals("metal", names), ["vela", "metal-batch", "rust-1"])


class Runs(Workers):
    def test_losses_and_the_first_win(self):
        programs = [self.fake("vela-gpu", "device", 800, "vela-gpu"), self.fake("vela", "cpu", 10)]
        result = self.measure(programs, (8, 1024, 4096))
        self.assertEqual(result["rejected"], [])
        self.assertEqual([r["warm"]["versus"]["vela-gpu"]["vela"]["verdict"] for r in result["rows"]],
                         ["loss", "win", "win"])
        self.assertEqual(result["first_win"]["warm"]["vela-gpu"], {"vela": 1024})
        self.assertEqual(result["rows"][0]["device"],
                         {"vela-gpu": {"median_ns": 40, "on_device": 12, "repetitions": 12}})
        out = io.StringIO()
        run.show("matrix", {**result, "workload": "fill"}, out)
        self.assertIn("matrix/fill size 4096, vela-gpu ran on the device: fill n=8 (1x)", out.getvalue())
        self.assertIn("vela-gpu consistently beats: vela from 1024 on", out.getvalue())
        # Each program runs once per round, in an order that changes.
        runs = result["rows"][0]["warm_runs"]
        self.assertEqual(len(runs), 12)
        self.assertEqual({(r["round"], r["program"]) for r in runs},
                         {(n, p) for n in range(6) for p in ("vela-gpu", "vela")})
        self.assertEqual({r["position"] for r in runs if r["program"] == "vela"}, {0, 1})
        self.assertTrue(all(len(r["samples"]) == 3 and r["process_ns"] > 0 and "load" in r for r in runs))

    def test_wrong_checksum(self):
        result = self.measure([self.fake("vela"), self.fake("rust-1", "wrong")])
        self.assertEqual(result["rows"], [])
        self.assertRegex(result["rejected"][0]["reason"], "checksums differ: vela 11, rust-1 12")

    def test_wrong_checksum_in_a_timed_run(self):
        result = self.measure([self.fake("vela"), self.fake("rust-1", "late")], (8, 16))
        self.assertEqual([r["size"] for r in result["rejected"]], [8, 16])
        self.assertRegex(result["rejected"][0]["reason"], "rust-1 returned checksum 12, expected 11")

    def test_bad_evidence_rejects_the_size(self):
        for fault, reason in (("silent", "no trace line"), ("fallback", "fell back"), ("zero", "without device time"),
                              ("foreign", "expected vela-gpu"), ("crash", "exited with 70")):
            with self.subTest(fault):
                result = self.measure([self.fake("vela-gpu", fault, 100, "vela-gpu"), self.fake("vela")], rounds=1)
                self.assertEqual(result["rows"], [])
                self.assertRegex(result["rejected"][0]["reason"], reason)

    def test_check_does_not_take_the_lock(self):
        with open(self.lock, "a") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            result = self.measure([self.fake("vela"), self.fake("blood")], check=True)
        self.assertEqual(result["rows"], [{"size": 8, "checksum": 11, "places": {}}])

    def test_report(self):
        (self.tmp / "matrix").mkdir()
        (self.tmp / "matrix/workloads.json").write_text(
            json.dumps({"fill": {"about": "a fake", "sizes": [64, 8], "reps": 2}}))
        programs = [self.fake("vela-gpu", "device", 800, "vela-gpu"), self.fake("vela", "cpu", 1)]
        target = self.tmp / "out/report.json"
        out = io.StringIO()
        with mock.patch.object(build, "HERE", self.tmp), mock.patch.object(run, "LOCK", self.lock), \
                mock.patch.object(build, "programs", lambda *_: (programs, {"metal": "no source yet"}, {"vela": "ab"})), \
                contextlib.redirect_stdout(out):
            arguments = ["--domain", "matrix", "--domain", "image", "--rounds", "6", "--cold", "0", "--json", str(target)]
            self.assertEqual(run.main(arguments), 0)
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                run.main(arguments)
        report = json.loads(target.read_text())
        self.assertEqual(report["domains"]["image"], {"skipped": "no workloads.json"})
        found = report["domains"]["matrix"]
        self.assertEqual((found["missing"], found["sha256"]), ({"metal": "no source yet"}, {"vela": "ab"}))
        self.assertEqual([r["size"] for r in found["workloads"][0]["rows"]], [8, 64])
        for key in ("machine", "toolchains", "revision", "load_before", "load_after"):
            self.assertIn(key, report)
        # Two sizes with two measurements each, and every turn was short.
        self.assertEqual(report["lock_periods"], 4)
        self.assertIn("vela-gpu consistently beats: vela never", out.getvalue())
        self.assertNotIn(str(Path.home()), target.read_text())


class Locks(Workers):
    def test_no_timed_run_while_another_benchmark_holds_the_lock(self):
        done = []
        job = threading.Thread(target=lambda: done.append(run.rounds(
            [self.fake("vela")], "fill", 8, 2, 2, 11, run.Turn(self.lock), random.Random(1))))
        with open(self.lock, "a") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            job.start()
            time.sleep(0.4)
            self.assertFalse(self.log.exists())
            fcntl.flock(other, fcntl.LOCK_UN)
        job.join(20)
        self.assertEqual(len(done[0]), 2)

    def test_a_lock_that_stays_busy(self):
        with open(self.lock, "a") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            with self.assertRaisesRegex(run.Busy, "held by another benchmark"):
                with run.Turn(self.lock, timeout=0.1):
                    self.fail("entered")
            fcntl.flock(other, fcntl.LOCK_UN)
        # The abandoned wait must not keep the lock for itself.
        turn = run.Turn(self.lock, timeout=10)
        with turn:
            pass
        turn.close()

    def test_a_turn_ends_after_its_budget(self):
        held = []
        turn = run.Turn(self.lock, held=held)
        for number in range(4):
            turn.BUDGET = 0 if number == 2 else 20
            with turn:
                with open(self.lock, "a") as other, self.assertRaises(BlockingIOError):
                    fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(len(held), number // 2 if number < 3 else 1)
        turn.close()
        self.assertEqual(len(held), 2)
        with self.assertRaises(ValueError), turn:
            raise ValueError
        self.assertEqual(len(held), 3)

    def test_two_runners_never_overlap(self):
        script = ("import sys, random; sys.path.insert(0, sys.argv[1]); import run; from protocol import Program; "
                  "run.rounds([Program('vela', [sys.executable, '-I', *sys.argv[3:]])], 'fill', 8, 1, 5, 11, "
                  "run.Turn(sys.argv[2]), random.Random(1))")
        command = [sys.executable, "-c", script, str(build.HERE), self.lock,
                   str(self.tmp / "fake.py"), "cpu", "100", str(self.log)]
        jobs = [subprocess.Popen(command, env={**os.environ, "FAKE_OWNER": owner, "FAKE_SLEEP": "0.02"})
                for owner in "ab"]
        self.assertEqual([job.wait(60) for job in jobs], [0, 0])
        spans = sorted((int(a), int(b), owner) for owner, a, b in
                       (line.split() for line in self.log.read_text().splitlines()))
        self.assertEqual(len(spans), 10)
        for before, after in zip(spans, spans[1:]):
            self.assertLessEqual(before[1], after[0], (before, after))


@unittest.skipUnless(sys.platform == "darwin" and shutil.which("clang"), "needs clang and codesign on a Mac")
class Cold(Workers):
    def setUp(self):
        super().setUp()
        (self.tmp / "worker.c").write_text(NATIVE)
        self.worker = self.tmp / "worker"
        subprocess.run(["clang", "-O2", self.tmp / "worker.c", "-o", self.worker], check=True)

    def test_every_cold_start_uses_new_kernel_names(self):
        before = self.worker.read_bytes()
        metal = Program("metal", [self.worker], "metal")
        runs = run.cold_starts([metal, self.fake("vela")], "fill", 8, 2, 11, run.Turn(self.lock), random.Random(1), self.tmp)
        self.assertEqual([(r["program"], r["cache"]) for r in runs], [("metal", "cleared"), ("metal", "filled")] * 2)
        names = [r["trace_summary"] for r in runs]
        self.assertEqual((names[0], names[2]), (names[1], names[3]))
        self.assertEqual(len({*names, "device=bench_fill"}), 3)
        self.assertEqual(self.worker.read_bytes(), before)
        self.assertEqual(list(self.tmp.glob("cold-*")), [])

    def test_a_program_without_kernel_names(self):
        with self.assertRaisesRegex(Rejected, "no kernel names"):
            build.salted(self.worker, self.tmp / "copy", build.KERNELS["vela-gpu"])


if __name__ == "__main__":
    unittest.main()
