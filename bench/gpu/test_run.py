#!/usr/bin/env python3
"""Check the GPU runner with fake workers. Nothing here measures anything."""
import contextlib
import fcntl
import gzip
import io
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock

import build
import clock
import compare
import first_change
import first_loop
import first_run
import measure
import protocol
from protocol import Program, Rejected, parse
import report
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

# A device program that compiles its shader unless the cache has one.
COMPILING = '''#!/bin/sh
[ "$1" = fill ] || exit 2
state=cached
[ -f "{cache}/com.apple.metal/32024/libraries.data" ] || state=compiled
echo "$state" >> "{log}"
[ "{fault}" = forgets ] || {{ mkdir -p "{cache}/com.apple.metal/32024"; echo shader > "{cache}/com.apple.metal/32024/libraries.data"; }}
for _ in $(seq "$3"); do
    echo begin
    echo "metal: dispatch kernel=k place=fill n=8 gpu_ns=40 wall_ns=90 zero_copy=1 copied_bytes=0"
    echo "sample 900"
done
echo "metal: summary device=$state"
echo "checksum 11"
'''

KERNELS = '''
#include <stdint.h>
#include <stdio.h>
struct kernel { const char *name, *place; const uint8_t *roles; uint64_t count, dims, flags; };
extern const struct kernel vela_gpu_kernels[];
extern const uint64_t vela_gpu_kernel_count;
const uint8_t roles[] = { 6 };
const struct kernel vela_gpu_kernels[COUNT] = { { "vela_k0", "fractal", roles, 1, 2, FLAGS } };
const uint64_t vela_gpu_kernel_count = COUNT;
int main(int argc, char **argv) {
    const struct kernel *k = &vela_gpu_kernels[argc - 1];
    printf("%s %s %llu %llu %llu\\n", k->name, k->place, k->count, k->dims, k->flags);
    return 0;
}
'''


def text(*lines):
    return "\n".join(lines) + "\n"


class Readings:
    """Stands for clock.Clock and gives the repetitions these clocks in turn."""

    def __init__(self, values):
        self.values = list(values)

    def mark(self):
        return object()

    def between(self, marks):
        return [{"mhz": self.values.pop(0), "steady": True} for _ in marks[1:]] if self.values else []


class Workers(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="vela-gpu-test-")
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.lock = str(self.tmp / "lock")
        self.log = self.tmp / "log"
        (self.tmp / "fake.py").write_text(FAKE)
        # The workers use no GPU. Nothing has to rest, there are no clocks, and no
        # test may wait for the lock of the machine or touch a cache of macOS.
        self.caches = self.tmp / "caches"
        for patch in (mock.patch.object(measure.Turn, "REST", 0), mock.patch.object(protocol.Ready, "__call__", lambda _: None),
                      mock.patch.object(protocol.Ready, "WARM", 0), mock.patch.object(protocol, "library", lambda: None),
                      mock.patch.object(measure, "LOCK", self.lock), mock.patch.object(build, "caches", lambda: self.caches),
                      mock.patch.object(clock, "shared", lambda: Readings([]))):
            patch.start()
            self.addCleanup(patch.stop)

    def fake(self, name, fault="cpu", wall=100, evidence=None, env=None):
        return Program(name, [sys.executable, "-I", self.tmp / "fake.py", fault, wall, self.log], evidence, env)

    def turn(self, **options):
        turn = measure.Turn(self.lock, **options)
        self.addCleanup(turn.close)
        return turn

    def options(self, **changes):
        return types.SimpleNamespace(**{"cold": 0, "rounds": 6, "large_rounds": 6, "reps": None, "forced_process": True,
                                        "cold_workload": None, "fewer": None, "spare": False, **changes})

    def measure(self, programs, size=8, plan=None, **changes):
        plan = {"sizes": [8], "reps": 3, **(plan or {})}
        return measure.measure(programs, "fill", size, plan, self.options(**changes), self.turn())

    def report(self, *rows, workload="fill"):
        return {"kind": "k", "format": 6, "rest_for_all": True, "work_before_ms": 50, "shader_caches": {"matrix/metal": 2000000},
                "lock_s": 1, "lock_periods": 1, "longest_lock_s": 1,
                "machine": {"cpu": "M", "cores": 1, "os": "1"}, "rounds": 6, "large_rounds": 6,
                "revision": {"commit": "c" * 40, "clean": True}, "load_before": [1.0], "load_after": [2.0],
                "domains": {"matrix": {"missing": {}, "sha256": {"vela": "ab"}, "workloads": [
                    {"workload": workload, "about": "", "reps": 3, "rows": list(rows)}]}}}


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

    def test_the_pieces_of_a_loop(self):
        found = parse(text("begin", DISPATCH + " pieces=7", "sample 100", "begin", DISPATCH, "sample 100", "checksum 5"),
                      2, "vela-gpu")
        self.assertEqual([(s["pieces"], s["loop_ns"]) for s in found["samples"]], [(7, 90), (1, 90)])
        self.reject("without a whole pieces", ["begin", DISPATCH + " pieces=many", "sample 100", "checksum 5"])

    def test_a_batch_counts_all_its_dispatches(self):
        batch = "vela-gpu: batch place=scene steps=50 dispatches=100 gpu_ns=70 wall_ns=90 zero_copy=2 copied_bytes=8"
        sample, = parse(text("begin", batch, DISPATCH, "sample 200", "checksum 1"), 1, "vela-gpu")["samples"]
        self.assertEqual((sample["dispatches"], sample["gpu_ns"]), (101, 110))
        self.assertEqual(sample["places"], {"scene steps=50": 1, "fill n=8": 1})
        self.reject("batch without device time", ["begin", batch.replace("=100", "=0"), "sample 200", "checksum 1"])
        # The loops of a failed batch run again one by one, so its time is no measurement.
        failed = "vela-gpu: fallback kernel=batch place=scene reason=command code=1"
        self.reject("fell back to the CPU: command", ["begin", failed, DISPATCH, "sample 200", "checksum 1"])

    def test_missing_evidence(self):
        self.reject("repetition 1 has no trace line", ["begin", "sample 200", "checksum 1"])
        # A dispatch during input preparation proves nothing about the work.
        self.reject("repetition 1 has no trace line", [DISPATCH, "begin", "sample 200", DISPATCH, "checksum 1"])
        self.reject("repetition 2 has no trace line",
                    ["begin", DISPATCH, "sample 200", "begin", "sample 200", "checksum 1"], 2)

    def test_false_evidence(self):
        fallback = "vela-gpu: fallback kernel=vela_k0 place=fill reason=fault code=4"
        self.reject("ran again on the CPU: .*code=4", ["begin", DISPATCH, fallback, "sample 200", "checksum 1"])
        # The default mode may choose the CPU, but not after a failed attempt.
        # That also counts while the inputs are prepared.
        long = "vela-gpu: fallback kernel=vela_k0 place=fill reason=fault code=5 detail=an_iteration_ran_too_long"
        for lines in (["begin", long, "sample 200"], [long, "begin", DISPATCH, "sample 200"]):
            self.reject("ran again on the CPU: .*detail=an_iteration_ran_too_long", [*lines, "checksum 1"], evidence="auto")
        cost = "vela-gpu: fallback kernel=vela_k0 place=fill reason=cost code=0 detail=long_iterations"
        found = parse("\n".join(["begin", cost, "sample 200", "checksum 1"]), 1, "auto")
        self.assertEqual(found["samples"][0]["fallbacks"], ["cost"])
        self.reject("fell back to the CPU: cost", ["begin", DISPATCH, cost, "sample 200", "checksum 1"])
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


def runs(**times):
    """Raw runs of whole processes with the given milliseconds per round."""
    return [{"program": name.replace("_", "-").replace("0by", ":by"), "round": number, "load": 1.0, "process_ns": value * 10 ** 6,
             "samples": [{"wall_ns": 1, "gpu_ns": 0, "places": {}}]}
            for name, values in times.items() for number, value in enumerate(values)]


class Programs(unittest.TestCase):
    def test_programs_that_a_workload_adds(self):
        plan = {"metal_modes": ["batch"], "cpu_reference": {"rust": "byRows", "vela": "byRows"}}
        found = build.programs(Path("b"), {"vela-gpu", "vela", "rust", "metal"}, 14, plan)
        self.assertEqual([(p.name, p.evidence, p.arguments("product", 8, 2)[:1] + p.arguments("product", 8, 2)[3:])
                          for p in found],
                         [("vela-gpu", "vela-gpu", ["product"]), ("vela-auto", "auto", ["product"]),
                          ("vela", None, ["product"]), ("rust-1", None, ["product", "1"]),
                          ("rust-14", None, ["product", "14"]), ("metal", "metal", ["product"]),
                          ("metal-batch", "metal", ["product", "batch"]), ("vela:byRows", None, ["byRows"]),
                          ("rust-1:byRows", None, ["byRows", "1"]), ("rust-14:byRows", None, ["byRows", "14"])])
        # The better order never runs in the build with the flag.
        self.assertEqual(Path(found[7].command[0]).name, "vela")

    def test_a_program_left_out_at_a_size(self):
        found = build.programs(Path("b"), {"vela", "rust"}, 14, {"cpu_reference": {"rust": "byRows"}})
        kept, left = measure.chosen(found, {"rust": "slow"})
        self.assertEqual([p.name for p in kept], ["vela", "rust-1:byRows", "rust-14:byRows"])
        self.assertEqual(left, {"rust-1": "slow", "rust-14": "slow"})


class Verdicts(unittest.TestCase):
    def test_compare(self):
        compared = lambda ours, theirs: report.compare(ours, theirs)["verdict"]
        self.assertEqual(compared([50] * 9, [100] * 9), "win")
        self.assertEqual(compared([100] * 9, [50] * 9), "loss")
        self.assertEqual(compared([99] * 9, [100] * 9), "inconclusive")
        self.assertEqual(compared([50] * 7 + [200] * 2, [100] * 9), "inconclusive")
        self.assertEqual(compared([50] * 8 + [200], [100] * 9), "win")
        self.assertEqual(compared([100] * 9, [100] * 9), "inconclusive")

    def test_crossover_needs_every_larger_size(self):
        self.assertEqual(report.crossover({1: "loss", 2: "win", 4: "win"}), 2)
        self.assertEqual(report.crossover({1: "win", 2: "loss", 4: "win"}), 4)
        self.assertIsNone(report.crossover({1: "win", 2: "win", 4: "inconclusive"}))
        self.assertIsNone(report.crossover({}))

    def test_cpu_repetitions_do_not_lower_the_device_time(self):
        samples = [{"gpu_ns": n} for n in (900, 0, 50, 70)]
        self.assertEqual(report.device_times([{"program": "vela-auto", "samples": samples},
                                              {"program": "vela", "samples": [{"gpu_ns": 0}] * 3}]),
                         {"vela-auto": {"median_ns": 60, "on_device": 2, "repetitions": 3}})

    def test_rivals(self):
        names = ["vela-gpu", "vela-auto", "vela", "metal", "metal-batch", "rust-1"]
        self.assertEqual(report.rivals("vela-gpu", names), ["vela", "metal", "metal-batch", "rust-1"])
        self.assertEqual(report.rivals("vela-auto", names), ["vela", "rust-1"])
        self.assertEqual(report.rivals("metal", names), ["vela", "metal-batch", "rust-1"])


class Tables(Workers):
    def setUp(self):
        super().setUp()
        self.rows = [{"size": size, "large": True, "omitted": {}, "checksum": 1, "complete": runs(
            vela_gpu=[20] * 6, rust_1=[rust] * 6, rust_10by=[10] * 6)} for size, rust in ((8, 10), (16, 40), (32, 60))]
        self.rows[2]["omitted"] = {"blood": "takes an hour", "vela-auto": "no"}

    def test_every_rival_has_a_ratio_and_a_verdict(self):
        text = report.render(self.report(*self.rows))
        self.assertIn("| matrix/fill |    8 |          20 |  0.5 L |      0.5 L |", text)
        self.assertIn("| matrix/fill |   32 |          20 |    3 W |      0.5 L | not run |", text)
        self.assertIn("- rust-1 alt in matrix/fill is by", text)
        self.assertIn("- blood in matrix/fill at 32 was not run: takes an hour", text)
        self.assertIn(report.RULE, text)
        self.assertRegex(text, r"\| matrix/fill \|\s+never \|\s+16 \|\s+never \|\n")

    def test_a_rejected_size_ends_a_series_of_wins(self):
        result = self.report(*self.rows[1:], {"size": 64, "rejected": "checksums differ"})
        self.assertRegex(report.render(result), r"\| matrix/fill \|\s+never \|\s+never \|")
        self.assertIn("matrix/fill at 64 REJECTED: checksums differ", report.render(result))
        alone = self.report(self.rows[1])
        self.assertIn("16 (only)", report.render(alone))

    def test_parts_of_one_plan(self):
        joined = report.combine([self.report(self.rows[2]), self.report(self.rows[0]),
                                 self.report(self.rows[1], workload="other")])
        found = joined["domains"]["matrix"]["workloads"]
        self.assertEqual([(w["workload"], [r["size"] for r in w["rows"]]) for w in found],
                         [("fill", [8, 32]), ("other", [16])])
        with self.assertRaisesRegex(ValueError, "matrix/fill at 8 has the same complete rounds"):
            report.combine([self.report(self.rows[0]), self.report(self.rows[0])])
        other = self.report(self.rows[1])
        other["domains"]["matrix"]["sha256"] = {"vela": "cd"}
        with self.assertRaisesRegex(ValueError, "different matrix programs"):
            report.combine([self.report(self.rows[0]), other])
        other["revision"] = {"commit": "d" * 40, "clean": True}
        with self.assertRaisesRegex(ValueError, "differ in revision"):
            report.combine([self.report(self.rows[0]), other])

    def test_pieces_of_one_size(self):
        row = self.rows[1]
        piece = lambda keep, **changes: self.report({**row, "complete": [r for r in row["complete"] if keep(r["round"])],
                                                     **changes})
        halves = piece(lambda n: n < 2), piece(lambda n: n >= 2)
        self.assertEqual(report.verdicts(report.combine(halves)["domains"]["matrix"]["workloads"][0]["rows"][0],
                                         "complete", "vela-gpu"), report.verdicts(row, "complete", "vela-gpu"))
        # Without the other half nothing can be decided, and the report says why.
        text = report.render(halves[0])
        self.assertIn("- matrix/fill at 16: 2 of 6 complete rounds", text)
        self.assertIn("2 = |", text)
        self.assertNotIn("complete rounds", report.render(report.combine(halves)))
        with self.assertRaisesRegex(ValueError, "at 16 has different checksums"):
            report.combine([halves[0], piece(lambda n: n >= 2, checksum=2)])
        bad = self.report({"size": 16, "rejected": "crashed"})
        for parts in ([halves[0], bad], [bad, halves[0]]):
            self.assertIn("matrix/fill at 16 REJECTED: crashed", report.render(report.combine(parts)))

    def test_beating_one_thread_is_not_beating_the_cpu(self):
        rows = [{"size": size, "large": True, "omitted": {}, "checksum": 1, "complete": runs(
            vela_gpu=[20] * 6, rust_1=[90] * 6, rust_14=[many] * 6, metal=[5] * 6)} for size, many in ((8, 10), (16, 50), (32, 60))]
        text = report.render(self.report(*rows))
        self.assertRegex(text, r"\| workload +\| every CPU program \| +rust-1 \| +rust-14 \| +metal \|")
        self.assertRegex(text, r"\| matrix/fill \| +16 \| +8 \| +16 \| +never \|")
        self.assertNotIn("one thread only", text)
        for run_ in list(rows[1]["complete"]):
            if run_["program"] == "rust-14":
                rows[1]["complete"].remove(run_)
        self.assertIn("- matrix/fill at 16: rust-1 ran on one thread only", report.render(self.report(*rows)))

    def test_a_busy_machine_is_reported(self):
        quiet = report.render(self.report(self.rows[0]))
        self.assertNotIn("load average was above", quiet)
        self.rows[0]["complete"][4]["load"] = 9.5
        busy = self.report(*self.rows)
        self.assertIn("- matrix/fill at 8: load average 1.0 to 9.5", report.render(busy))
        self.assertEqual(report.highest_load(busy), 9.5)


def sided(old, new, clocks=True):
    """Runs of two revisions from the warm (device ms, clock) of each round."""
    found = []
    for name, rounds in (("old a", old), ("new b", new)):
        for number, warm in enumerate(rounds):
            samples = [{"gpu_ns": 1, "wall_ns": 1, "places": {}, **({"mhz": 338, "steady": True} if clocks else {})}]
            for gpu, mhz in warm:
                samples.append({"gpu_ns": round(gpu * 1e6), "wall_ns": round(gpu * 1e6) + 5000000, "places": {}})
                if clocks:
                    samples[-1].update(mhz=mhz or 700, steady=bool(mhz))
            found.append({"program": name, "round": number, "load": 1.0, "samples": samples})
    return found


class Clocks(Workers):
    """One kernel needs 6.4 ms at the low clock and 2.4 ms at the high one."""

    LOW, HIGH, BETWEEN = (6.4, 338), (2.4, 900), (4, None)

    def lines(self, old, new, clocks=True):
        return compare.summary("matrix/fill at 8", sided(old, new, clocks), "old a", "new b")

    def test_a_real_gain_at_one_clock(self):
        lines = self.lines([[self.HIGH] * 2] * 6, [[(1.2, 900)] * 2] * 6)
        self.assertEqual(lines[1:], [
            "  old a: GPU clock 900 MHz in 100%", "  new b: GPU clock 900 MHz in 100%",
            "  at 900 MHz: device time old 2.4 ms, new 1.2 ms; elapsed time old 7.4 ms, new 6.2 ms (12 and 12 repetitions)",
            "  device time: 2.00 times as fast, FASTER (6 of 6 rounds faster)",
            "  elapsed time: 1.19 times as fast, FASTER (6 of 6 rounds faster)"])

    def test_a_clock_is_not_a_gain(self):
        # The case that was reported as 6.5 to 2.9 ms.
        slow, fast = [[self.LOW] * 2] * 12, [[self.HIGH] * 2] * 12
        for line in self.lines(slow, fast)[-2:]:
            self.assertIn("NO VERDICT, both sides had the same GPU clock in only 0 of 12 rounds", line)
        for line in self.lines(slow, fast, clocks=False)[-2:]:
            self.assertIn("NO VERDICT, the sides did not meet the two groups equally often", line)

    def test_only_repetitions_at_the_same_clock_count(self):
        # The new side climbs earlier, so its plain median is 2.4 instead of 6.4.
        old, new = [self.LOW] * 3 + [self.BETWEEN, self.HIGH], [self.LOW, self.BETWEEN] + [self.HIGH] * 3
        lines = self.lines([old] * 8, [new] * 8)
        self.assertIn("old a: GPU clock 338 MHz in 60%, 900 MHz in 20%, changing in 20%; two groups of device times, "
                      "8 around 2.4 ms and 32 around 6.4 ms", lines[1])
        self.assertIn("at 338 MHz: device time old 6.4 ms, new 6.4 ms", lines[3])
        self.assertIn("1.00 times as fast, no clear change (0 of 8 rounds", lines[-2])
        self.assertIn("in only 5 of 8", self.lines([old] * 5 + [[self.LOW] * 2] * 3, [new] * 5 + [[self.HIGH] * 2] * 3)[-2])
        self.assertIn("in only 0 of 8", self.lines([[self.BETWEEN] * 2] * 8, [[self.BETWEEN] * 2] * 8)[-2])

    def test_a_few_missing_readings(self):
        runs = sided([[self.LOW, self.HIGH, self.HIGH]] * 6, [[self.LOW, self.LOW, self.HIGH]] * 6)
        for run_ in runs[::5]:
            del run_["samples"][2]["mhz"], run_["samples"][2]["steady"]
        lines = compare.summary("matrix/fill at 8", runs, "old a", "new b")
        self.assertNotIn("unknown", "".join(lines))
        self.assertIn("1.00 times as fast, no clear change (0 of 6 rounds", lines[-2])

    def test_a_gain_at_both_clocks(self):
        old = [[self.LOW] * 2, [self.HIGH] * 2] * 4
        better = lambda factor: [[(time * factor, mhz) for time, mhz in run_] for run_ in old]
        self.assertIn("2.00 times as fast, FASTER (8 of 8 rounds", self.lines(old, better(0.5))[-2])
        # Without readings both sides have to meet both groups equally often.
        self.assertIn("1.11 times as fast, FASTER (8 of 8 rounds", self.lines(old, better(0.9), clocks=False)[-2])

    def test_groups(self):
        self.assertEqual(clock.groups([2.4, 6.4, 2.5, 6.3]), ([2.4, 2.5], [6.3, 6.4]))
        self.assertIsNone(clock.groups([2.4, 2.5, 2.6, 2.7]))
        # A few disturbed times are not a state of the clock.
        self.assertIsNone(clock.groups([2.4] * 20 + [9, 14]))
        self.assertIsNone(clock.groups([2.4]))

    def test_the_clock_of_a_repetition(self):
        table = {"P1": 338, "P2": 618, "P3": 796}
        self.assertEqual(clock.described({"OFF": 600, "P1": 300, "P2": 100, "P3": 0}, table), {"mhz": 408, "steady": False})
        self.assertEqual(clock.described({"OFF": 600, "P1": 4, "P2": 96}, table), {"mhz": 618, "steady": True})
        self.assertEqual(clock.described({"OFF": 600, "P1": 0}, table), {})
        self.assertFalse(clock.changed([1056, 924] * 5 + [338, 338]))
        self.assertTrue(clock.changed([1056] * 6 + [338] * 3))

    def test_readings_belong_to_their_repetition(self):
        found = protocol.launch(self.fake("vela-gpu", "device", 800, "vela-gpu"), "fill", 8, 3, readings=Readings([338, 924, 1056]))
        self.assertEqual([(s["mhz"], s["steady"]) for s in found["samples"]], [(338, True), (924, True), (1056, True)])

    def test_missing_readings_do_not_stop_a_run(self):
        with mock.patch.object(clock, "Reader", side_effect=OSError):
            readings = clock.Clock()
        found = protocol.launch(self.fake("vela-gpu", "device", 800, "vela-gpu"), "fill", 8, 3, readings=readings)
        self.assertEqual([s.get("mhz") for s in found["samples"]], [None] * 3)

    def test_tables_mark_times_from_different_clocks(self):
        def table(mine, theirs, subject="vela-gpu", clocks=True):
            names = {"old a": "vela-gpu", "new b": "metal"}
            warm = [{**run_, "program": names[run_["program"]]} for run_ in sided(mine, theirs, clocks)]
            return report.render(self.report({"size": 8, "large": False, "omitted": {}, "checksum": 1, "warm": warm}), [subject])
        text = table([[self.LOW] * 2, [self.HIGH] * 2] * 3, [[(1.2, 900)] * 2] * 6)
        self.assertRegex(text, r"\| matrix/fill \|    8 \| +9.4~ \| +\? \|")
        self.assertIn("| 6.4 at 338, 2.4 at 900 MHz~ |", text)
        self.assertIn("| 1.2 at 900 MHz |", text)
        self.assertIn("2.4 to 6.4~", table([[self.LOW] * 2, [self.HIGH] * 2] * 3, [[(1.2, 900)] * 2] * 6, clocks=False))
        text = table([[self.LOW, self.HIGH]] * 6, [[(3.2, 338), (1.2, 900)]] * 6, "metal")
        self.assertRegex(text, r"\| matrix/fill \|    8 \| +7.2~ \|")
        self.assertNotIn("~", table([[self.HIGH] * 2] * 6, [[(1.2, 900)] * 2] * 6).replace(report.RULE, ""))

    def started(self, every):
        """Run two device programs and a CPU program after 0.15 s of rest.
        Return (program, seconds since the end of the last process) and how
        often the work before a start was done."""
        programs = [self.fake("vela-gpu", "device", 800, "vela-gpu"), self.fake("metal", "foreign", 800, "metal"),
                    self.fake("vela", "cpu", 10)]
        turn = self.turn(readings=Readings(range(100, 200)))
        turn.ready = mock.Mock(return_value=4.0)
        with mock.patch.object(measure.Turn, "REST", 0.15 + protocol.Ready.WARM), mock.patch.object(measure.Turn, "EVERY", every):
            runs = measure.rounds(programs, "fill", 8, 1, range(4), measure.Agreement(), turn)
        self.assertEqual([r["samples"][0]["mhz"] for r in runs if r["program"] != "vela"], list(range(100, 108)))
        self.assertFalse(any("mhz" in r["samples"][0] for r in runs if r["program"] == "vela"))
        self.assertEqual({r["ready_ghz"] for r in runs}, {4.0})
        # The log has the start and the end of each process in order.
        spans = [[int(n) for n in line.split()[-2:]] for line in self.log.read_text().splitlines()]
        self.assertEqual(turn.ready.call_count, len(runs))
        return [(run_["program"], (begun - end) / 1e9, run_["program"] != "vela" and before["program"] != "vela")
                for run_, before, (begun, _), (_, end) in zip(runs[1:], runs, spans[1:], spans)]

    def test_every_program_starts_in_the_same_way(self):
        for name, pause, _ in self.started(True):
            self.assertGreater(pause, 0.15, name)

    def test_a_program_without_the_gpu_can_skip_the_rest(self):
        found = self.started(False)
        for name, pause, both_use_it in found:
            if both_use_it:
                self.assertGreater(pause, 0.15, name)
        self.assertLess(min(pause for name, pause, _ in found if name == "vela"), 0.15)


def counted(ready=4.0, rounds=6, **programs):
    """Runs with (clock, clock on fast cores, loop in ms, refusals) for each program."""
    return [{"program": name.replace("_", "-"), "round": number, "load": 1.0, "process_ns": 10 ** 7,
             "ready_ghz": ready if name != "blood" else ready * 0.98, "refused": refused,
             "cpu": {"ghz": ghz, "fast_ghz": fast, "fast_share": 1 if ghz == fast else 0.5},
             "samples": [{"wall_ns": ms * 10 ** 6, "gpu_ns": 0, "places": {}}] * 2}
            for name, (ghz, fast, ms, *refused) in programs.items() for number in range(rounds)]


class EqualStarts(Workers):
    def reason(self, *more, kind="complete", **programs):
        return report.unequal(counted(**programs) + list(more), kind)

    def test_equal_clocks(self):
        self.assertIsNone(self.reason(vela=(4.0, 4.0, 2), blood=(4.05, 4.05, 2), vela_gpu=(3.2, 3.9, 1)))
        # Threads on the slow cores and a lower clock of all cores are normal there.
        self.assertIsNone(self.reason(vela=(4.0, 4.0, 2), rust_14=(2.1, 3.0, 1)))

    def test_unequal_clocks(self):
        self.assertRegex(self.reason(vela=(4.0, 4.0, 2), rust_1=(3.7, 3.7, 2)),
                         "^unequal clock of the CPU, 3.70 GHz in rust-1 and 4.00 GHz in vela")
        # A CPU program on a slow core has a normal clock on its fast ones.
        self.assertIn("2.60 GHz in rust-1", self.reason(vela=(4.0, 4.0, 2), rust_1=(2.6, 4.0, 2)))
        self.assertIn("3.20 GHz in metal", self.reason(vela=(4.0, 4.0, 2), metal=(2.9, 3.2, 1), kind="warm"))
        late = counted(ready=3.0, rust_14=(3.0, 3.0, 2))
        self.assertIn("3.00 GHz before the start of rust-14", self.reason(*late, vela=(4.0, 4.0, 2)))

    def test_too_few_rounds_say_nothing(self):
        few = counted(rounds=5, vela=(4.0, 4.0, 2), metal=(2.0, 2.0, 2))
        self.assertEqual([bool(report.unequal(few, kind)) for kind in report.KINDS], [True, False, False])
        self.assertIsNone(report.unequal(runs(vela=[1] * 6, rust_1=[2] * 6), "complete"))

    def test_both_builds_run_the_same_code_on_the_cpu(self):
        self.assertIsNone(self.reason(vela=(4.0, 4.0, 2), vela_auto=(4.0, 4.0, 2.1, "cost")))
        self.assertIn("the loops of vela-auto took 2.50 times as long as those of vela",
                      self.reason(vela=(4.0, 4.0, 2), vela_auto=(4.0, 4.0, 5, "cost")))
        # The time spent waiting for a shader belongs to the default mode.
        self.assertIsNone(self.reason(vela=(4.0, 4.0, 2), vela_auto=(4.0, 4.0, 5, "compiling")))
        self.assertIsNone(self.reason(vela=(4.0, 4.0, 0.02), vela_auto=(4.0, 4.0, 0.05, "cost")))

    SLOW, FAIR = {"rust_1": (2, 2, 9)}, {"rust_1": (4, 4, 9)}

    def case(self, rust, keep=lambda run: True, **changes):
        """A report with one unequal case if rust-1 ran at a lower clock."""
        ran = lambda clock: [r for r in counted(vela_gpu=(4, 4, 1), vela=(4, 4, 9), **clock) if keep(r)]
        return self.report({"size": 8, "large": False, "small": False, "omitted": {}, "checksum": 1,
                            "complete": ran(rust), "warm": ran(self.FAIR), **changes})

    def again(self, rust, kinds=("complete",), **changes):
        found = self.case(rust, **changes)
        row = found["domains"]["matrix"]["workloads"][0]["rows"][0]
        for kind in {"complete", "warm"} - set(kinds):
            row.pop(kind, None)
        return {**found, "again": [["matrix", "fill", 8, kind] for kind in kinds]}

    def test_an_unequal_case_keeps_its_samples_but_has_no_verdict(self):
        halves = [self.case(self.SLOW, lambda run: (run["round"] < 3) == first) for first in (True, False)]
        self.assertEqual([report.beyond(report.combine([half])) for half in halves], [[], []])
        joined = report.combine(halves)
        reason = "unequal clock of the CPU, 2.00 GHz in rust-1 and 4.00 GHz in vela"
        self.assertEqual(report.beyond(joined), [("matrix", "fill", 8, "complete", reason)])
        self.assertEqual(len(joined["domains"]["matrix"]["workloads"][0]["rows"][0]["complete"]), 18)
        text = report.render(joined)
        self.assertIn(f"- matrix/fill at 8, complete, NOT USABLE: {reason}. It was not repeated yet", text)
        # The other kind of measurement at the same size is not affected.
        self.assertNotIn("## Complete process", text)
        self.assertIn("## One warm repetition, vela-gpu", text)
        self.assertRegex(text, r"\| matrix/fill \| +8 \| complete \| +4.00 to 4.00 \|")
        self.assertIn("matrix/metal 2.0.", text)

    def test_a_repeat_takes_the_place_of_an_unequal_case(self):
        joined = report.combine([self.case(self.SLOW), self.again(self.FAIR)])
        self.assertEqual(report.beyond(joined), [])
        row = joined["domains"]["matrix"]["workloads"][0]["rows"][0]
        self.assertEqual({r["cpu"]["ghz"] for r in row["repeated"]["complete"]["runs"] if r["program"] == "rust-1"}, {2})
        text = report.render(joined)
        self.assertIn("- matrix/fill at 8, complete: unequal clock of the CPU, 2.00 GHz in rust-1", text)
        self.assertIn("## Complete process with one repetition, vela-gpu", text)
        # The joined report can be written and read again.
        self.assertEqual(report.render(report.combine([json.loads(json.dumps(joined))])), text)

    def test_a_case_beyond_a_limit_twice_is_not_usable(self):
        text = report.render(report.combine([self.case(self.SLOW), self.again({"rust_1": (3, 3, 9)})]))
        self.assertRegex(text, "fill at 8, complete, NOT USABLE: .*3.00 GHz in rust-1.*The first measurement: .*2.00 GHz in rust-1")
        self.assertNotIn("## Complete process", text)
        failed = self.again(self.FAIR)
        failed["domains"]["matrix"]["workloads"][0]["rows"] = [{"size": 8, "rejected": "crashed"}]
        self.assertRegex(report.render(report.combine([self.case(self.SLOW), failed])), "NOT USABLE: .*The repeat failed: crashed")

    def test_a_program_that_waits_for_the_gpu_is_left_out_alone(self):
        waits = {"metal": (3.0, 3.0, 2), "rust_1": (4, 4, 9)}
        old = report.combine([self.case(waits), self.again(waits)])
        self.assertFalse(report.usable(old["domains"]["matrix"]["workloads"][0]["rows"][0], "complete"), "format 6 keeps its rule")
        first, second = ({**part, "format": 7} for part in (self.case(waits), self.again(waits)))
        self.assertEqual([found[:4] for found in report.beyond(report.combine([first]))], [("matrix", "fill", 8, "complete")])
        joined = report.combine([first, second])
        row = joined["domains"]["matrix"]["workloads"][0]["rows"][0]
        self.assertEqual((report.usable(row, "complete"), list(report.left_out(row, "complete"))), (True, ["metal"]))
        text = report.render(joined)
        self.assertRegex(text, "fill at 8, complete, only metal LEFT OUT: unequal clock of the CPU, 3.00 GHz in metal and 4.00 GHz "
                               "in .*The first measurement: ")
        self.assertRegex(text, r"## Complete process with one repetition, vela-gpu\n\n.*\n.*\n\| matrix/fill .* left out \|")
        # Without this size a series of wins against Metal ends, and that against the others goes on.
        self.assertEqual(set(report.fair(row, "complete")[0]), set(row["complete"][0]))
        self.assertEqual({r["program"] for r in report.fair(row, "complete")}, {"vela-gpu", "vela", "rust-1"})
        self.assertEqual(report.first_wins({"rows": [row]}, "complete", "metal"), {})
        # A slow CPU program would flatter the GPU, so it still spoils the whole case.
        slow = {**self.case(self.SLOW), "format": 7}
        self.assertFalse(report.usable(report.combine([slow])["domains"]["matrix"]["workloads"][0]["rows"][0], "complete"))

    def test_only_an_unequal_case_is_repeated_and_only_once(self):
        for reports, reason in (([self.case(self.FAIR), self.again(self.FAIR)], "complete was repeated without a reason"),
                                ([self.case(self.SLOW), self.again(self.FAIR, ("warm",))], "warm was repeated without a reason"),
                                ([self.case(self.SLOW)] + [self.again(self.SLOW)] * 2, "was repeated more than once"),
                                ([self.case(self.SLOW), self.again(self.FAIR, checksum=2)], "different checksum in its repeat"),
                                ([self.again(self.FAIR)], "without the parts before it")):
            with self.subTest(reason), self.assertRaisesRegex(ValueError, reason):
                report.combine(reports)

    def test_an_unequal_size_ends_a_series_of_wins(self):
        rows = [{"size": size, "large": True, "omitted": {}, "checksum": 1, "complete":
                 counted(vela_gpu=(4, 4, 1), rust_1=(clock, clock, 9), vela=(4, 4, 9))} for size, clock in ((8, 4), (16, 2))]
        for run_ in rows[0]["complete"] + rows[1]["complete"]:
            run_["process_ns"] //= 1 + 4 * (run_["program"] == "vela-gpu")
        wins = lambda *found: report.first_wins(report.combine([self.report(*found)])["domains"]["matrix"]["workloads"][0],
                                                "complete", "vela-gpu")
        self.assertEqual((wins(rows[0])["rust-1"][0], wins(*rows)["rust-1"][0]), (8, None))

    def test_the_first_loop_that_came_before_its_shader(self):
        row = {"size": 8, "large": True, "omitted": {}, "checksum": 1}
        shown = lambda auto, kind="complete": report.early_loops(self.report({**row, kind: counted(vela=(4, 4, 2), vela_auto=auto)}))
        for kind in ("complete", "warm"):
            self.assertRegex(shown((4, 4, 5, "compiling"), kind)[2], r"\| matrix/fill \| +8 \| +6 of 6 \| +5 \| +2 \| +2.5 \|")
        self.assertEqual(shown((4, 4, 5, "cost")), [])
        self.assertEqual(shown((4, 4, 5)), [])
        text = report.render(self.report({**row, "complete": counted(vela=(4, 4, 2), vela_auto=(4, 4, 5, "compiling"))}))
        self.assertIn("## First loop of a process in the default mode", text)

    def test_every_refusal_of_a_process_is_kept(self):
        fallback = "vela-gpu: fallback kernel=k place=fill reason={} code=0"
        found = parse(text(fallback.format("compiling"), "begin", fallback.format("cost"), "sample 200", "checksum 1"), 1, "auto")
        self.assertEqual((found["refused"], found["samples"][0]["fallbacks"]), (["compiling", "cost"], ["cost"]))


class WorkBefore(Workers):
    """The step that chooses how long to work before every start."""

    def found(self, needed):
        """Run it on a machine that needs so many milliseconds of work."""
        vela, target = self.fake("vela"), self.tmp / "clock.json"
        vela.workload = "fill"  # the only one that the worker knows
        target.unlink(missing_ok=True)
        slept = []
        def ready(_):
            rested = bool(slept) and slept.pop()
            return 3.0 if rested and protocol.Ready.WARM * 1000 < needed else 4.0
        options = self.options(json=target)
        with mock.patch.object(protocol.Ready, "__call__", ready), mock.patch.object(protocol.Ready, "WARM", 0), \
                mock.patch.object(measure.time, "sleep", lambda _: slept.append(True)), \
                mock.patch.object(run, "listing", lambda _: {"mandelbrot": {}}), \
                mock.patch.object(build, "programs", lambda *_: [vela]), \
                mock.patch.object(report, "cpu_clock", lambda _: 4.0), contextlib.redirect_stdout(io.StringIO()) as out:
            code = run.find_work(options, {"revision": {}, "domains": {"image": {"sha256": {}}}}, self.tmp)
        return code, json.loads(target.read_text()), out.getvalue()

    def test_the_first_length_that_is_enough(self):
        for needed, chosen, tried in ((0, 50, 1), (80, 100, 2), (200, 200, 3)):
            code, kept, out = self.found(needed)
            self.assertEqual((code, kept["work_before_ms"], len(kept["tried"])), (0, chosen, tried))
            self.assertEqual([len(t["runs"]) for t in kept["tried"]], [18] * tried)
            self.assertEqual([t["unequal"] is None for t in kept["tried"]], [False] * (tried - 1) + [True])

    def test_no_length_is_enough(self):
        code, kept, out = self.found(1000)
        self.assertEqual((code, kept["work_before_ms"], len(kept["tried"])), (1, None, 3))
        self.assertIn("3.00 and 4.00 GHz before the start", out)
        self.assertIn("no length is enough", out)

    def test_the_shortest_rest_that_cools_the_gpu(self):
        program = self.fake("vela-gpu", "device", 800, "vela-gpu")
        for high, expected in (((338, 338, 338), 500), ((338, 338, 900), 600), ((338, 900, 900), None), ((None,) * 3, None)):
            turn = self.turn(readings=Readings([]))
            def launched(_, program, workload, size, reps, readings=None, timeout=0):
                if size == 1000:
                    return {}
                rest = {0: 1500, 1: 600, 2: 500}[[1.5, 0.6, 0.5].index(round(self.slept + protocol.Ready.WARM, 3))]
                return {"samples": [{"mhz": dict(zip((1500, 600, 500), high))[rest]}] * 2}
            turn.ready = lambda: 4.0
            with mock.patch.object(measure.Agreement, "run", launched), mock.patch.object(protocol.Ready, "WARM", 0.1), \
                    mock.patch.object(measure, "time", types.SimpleNamespace(
                        sleep=lambda seconds: setattr(self, "slept", seconds), time=time.time, monotonic=time.monotonic)):
                found, rest = measure.cooled(program, "fill", 1000, 64, turn)
            turn.close()
            self.assertEqual((rest, [len(clocks) for clocks in found.values()]), (expected, [6, 6, 6]))

    def test_without_counters_nothing_is_chosen(self):
        with self.assertRaisesRegex(Rejected, "the clock of the CPU cannot be read"):
            measure.rested(self.fake("vela"), "fill", 8, self.turn(), 1)


@unittest.skipUnless(sys.platform == "darwin", "the counters need macOS")
class Counters(unittest.TestCase):
    def test_a_process_has_a_clock(self):
        protocol.library.cache_clear()
        busy = Program("vela", [sys.executable, "-I", "-c", "sum(i * i for i in range(2000000))\n"
                                "print('begin\\nsample 5\\nchecksum 1')"])
        found = protocol.launch(busy, "fill", 8, 1)["cpu"]
        self.assertGreater(found["instructions"], 10 ** 7)
        for name in ("ghz", "fast_ghz"):
            self.assertTrue(0.5 < found[name] < 8, found)
        self.assertTrue(0 < found["fast_share"] <= 1)

    def test_the_work_before_a_start(self):
        begun = time.perf_counter()
        reached = protocol.Ready()()
        self.assertGreaterEqual(time.perf_counter() - begun, protocol.Ready.WARM)
        self.assertTrue(0.5 < reached < 8, reached)


class Caches(Workers):
    """Programs in folders like those of apps. No real cache is touched."""

    def program(self, name="metal", fault=""):
        path = build.bundle(self.tmp / "bin", name)
        path.write_text(COMPILING.format(cache=build.cache(path), log=self.log, fault=fault))
        path.chmod(0o755)
        return Program(name, [path], name)

    def test_cold_starts_have_an_empty_cache(self):
        metal, mine = self.program(), self.turn()
        other = self.caches / "com.apple.metal/functions.data"
        library_ = build.cache(metal.command[0]) / "com.apple.metalfe/library.pcm"
        for kept in (other, library_):
            kept.parent.mkdir(parents=True)
            kept.write_text("kept")
        agreement = measure.Agreement()
        measure.fill([metal, self.fake("vela")], "fill", 8, agreement, mine)
        runs_ = measure.cold_starts([metal, self.fake("vela")], "fill", 8, range(2), agreement, mine)
        self.assertEqual([(r["program"], r["cache"], r["trace_summary"]) for r in runs_],
                         [("metal", "cleared", "device=compiled"), ("metal", "filled", "device=cached")] * 2)
        self.assertEqual((other.read_text(), library_.read_text()), ("kept", "kept"))

    def test_a_program_that_uses_another_cache(self):
        metal = self.program(fault="forgets")
        with self.assertRaisesRegex(Rejected, "left no shader in its own cache"):
            measure.cold_starts([metal], "fill", 8, range(1), measure.Agreement(), self.turn())

    def test_only_folders_of_this_runner_are_deleted(self):
        path = build.bundle(self.tmp / "bin", "metal")
        facts = path.parents[1] / "Info.plist"
        own = build.cache(path)
        self.assertRegex(own.name, r"^vela-gpu-bench\.metal\.[0-9a-f]{12}$")
        for name in ("com.apple.Safari", "vela-gpu-bench.metal.0123456789ab/../other", "*", ""):
            facts.write_bytes(plistlib.dumps({"CFBundleIdentifier": name}))
            for remove in (build.forget, build.forget_shaders):
                with self.subTest(name), self.assertRaisesRegex(Rejected, "not from this runner"):
                    remove(path)
        facts.write_bytes(plistlib.dumps({"CFBundleIdentifier": own.name}))
        (self.tmp / "elsewhere").mkdir()
        self.caches.mkdir()
        own.symlink_to(self.tmp / "elsewhere")
        with self.assertRaisesRegex(Rejected, "is a link"):
            build.forget(path)
        # An ordinary program has no cache of its own, so there is nothing to delete.
        self.assertIsNone(build.cache(self.tmp / "fake.py"))
        build.forget(self.tmp / "fake.py")

    def test_two_folders_never_share_a_cache(self):
        found = {build.cache(build.bundle(self.tmp / folder, name)).name for folder in "ab" for name in ("old", "new")}
        self.assertEqual(len(found), 4)

    def test_caches_of_a_temporary_folder_go_with_it(self):
        with self.assertRaises(KeyError), build.workspace("run-", self.tmp) as folder:
            path = build.bundle(folder / "image", "metal")
            path.write_text("")
            own = build.cache(path)
            (own / "com.apple.metal").mkdir(parents=True)
            self.assertEqual(build.cache_bytes(path), 0)
            raise KeyError
        self.assertFalse(own.exists() or folder.exists())


class Revisions(Workers):
    """compare.py with scripts in place of the compiled workers."""

    def setUp(self):
        super().setUp()
        self.kept = self.tmp / "kept"
        self.both = threading.Barrier(2, timeout=30)
        for patch in (mock.patch.object(compare, "KEPT", self.kept),
                      mock.patch.object(compare, "compiler", lambda revision: (revision, revision)),
                      mock.patch.object(compare, "compile_worker", self.compile)):
            patch.start()
            self.addCleanup(patch.stop)

    def compile(self, root, domain, target):
        """The revision is the elapsed time that its program will claim."""
        command = f'{sys.executable} -I {self.tmp / "fake.py"} device {root} {self.log} "$@"'
        target.write_text("#!/bin/sh\nexec " + command + "\n")
        target.chmod(0o755)

    def compared(self, old, new, folder=None):
        options = types.SimpleNamespace(old=old, new=new, size=8, rounds=6)
        if folder:
            return compare.compared(options, "matrix", "fill", 3, folder)
        with tempfile.TemporaryDirectory(prefix="run-", dir=self.kept) as own:
            return compare.compared(options, "matrix", "fill", 3, Path(own))

    def test_two_overlapping_runs(self):
        # Neither may measure before both have built, and the first one to
        # finish cleans up while the other still runs.
        self.kept.mkdir()
        found, rounds = {}, measure.rounds
        def together(*arguments):
            # The other run needs the lock for its first start.
            arguments[-1].close()
            self.both.wait()
            return rounds(*arguments)
        def job(old, new):
            try:
                with mock.patch.dict(os.environ, {"FAKE_SLEEP": "0.02"}):
                    found[old] = self.compared(old, new)
            except Exception as error:
                found[old] = error
        with mock.patch.object(measure, "rounds", together):
            jobs = [threading.Thread(target=job, args=pair) for pair in (("100", "200"), ("300", "400"))]
            for thread in jobs:
                thread.start()
            for thread in jobs:
                thread.join(60)
        for old, new in (("100", "200"), ("300", "400")):
            self.assertIsInstance(found[old], tuple, found[old])
            programs, _, runs, _ = found[old]
            self.assertEqual([p.name for p in programs], [f"old {old}", f"new {new}"])
            self.assertEqual(len(runs), 12)
            # Every sample comes from the program that this run built.
            for run_ in runs:
                side, claimed = run_["program"].split()
                self.assertEqual({s["wall_ns"] for s in run_["samples"]}, {int(claimed)}, side)
        self.assertEqual([p.name for p in self.kept.iterdir()], ["build.lock"])

    def test_a_program_that_changes_while_it_is_measured(self):
        self.kept.mkdir()
        rounds = measure.rounds
        def replaced(*arguments):
            runs = rounds(*arguments)
            self.compile("999", "matrix", self.tmp / "own/new.app/Contents/MacOS/new")
            return runs
        (self.tmp / "own").mkdir()
        with mock.patch.object(measure, "rounds", replaced), self.assertRaisesRegex(Rejected, "changed while"):
            self.compared("100", "200", self.tmp / "own")


class FirstRuns(Workers):
    def compiled(self, name, count=1, flags=1):
        (self.tmp / "kernels.c").write_text(KERNELS)
        subprocess.run(["clang", "-O1", f"-DCOUNT={count}", f"-DFLAGS={flags}", self.tmp / "kernels.c", "-o",
                        self.tmp / name], check=True, capture_output=True)
        return self.tmp / name

    def test_only_the_flag_differs(self):
        source = self.compiled("source")
        before = source.read_bytes()
        first_run.whole(source, self.tmp / "copy")
        says = lambda name: subprocess.run([self.tmp / name], capture_output=True, text=True).stdout
        self.assertEqual((says("source"), says("copy")), ("vela_k0 fractal 1 2 1\n", "vela_k0 fractal 1 2 17\n"))
        self.assertEqual(source.read_bytes(), before)

    def test_an_unexpected_program(self):
        for name, facts in (("two", {"count": 2}), ("bounded", {"flags": 16}), ("unknown", {"flags": 64})):
            with self.subTest(name=name), self.assertRaisesRegex(Rejected, "expected one unbounded loop"):
                first_run.whole(self.compiled(name, **facts), self.tmp / "copy")

    def test_both_programs_have_to_run_as_their_name_says(self):
        # The workers report one piece. That is right for one side only.
        for name in ("pieces", "whole"):
            agreement = mock.patch.object(measure.Agreement, "run", lambda *_, **__: {
                "samples": [{"pieces": 1 if name == "pieces" else 4}]})
            turn = self.turn()
            with agreement, self.assertRaisesRegex(Rejected, f"{name} ran in"):
                first_run.measured([self.fake(name, "device", 800, "vela-gpu")], "fill", 8, 6, turn)
            turn.close()

    def test_summary(self):
        sample = lambda ms, mhz, pieces: [{"loop_ns": ms * 1000000, "gpu_ns": ms * 900000, "mhz": mhz, "pieces": pieces}]
        found = [{"program": name, "round": n, "load": 2.0, "samples": sample(*facts)} for n in range(8)
                 for name, facts in (("pieces", (30, 400, 5)), ("whole", (20, 500, 1)))]
        lines = first_run.summary("deep 2000", found)
        self.assertEqual(lines[0], "deep 2000 turns, 8 rounds, load average 2.0 to 2.0, 5 to 5 pieces")
        self.assertIn("elapsed: whole 20 ms, in pieces 30 ms, ratio 1.500, higher in 8 of 8 rounds, p = 0.0078", lines[1])
        self.assertIn("device time x clock: whole 9 Mcycles, in pieces 10.8 Mcycles, ratio 1.200", lines[4])
        for run_ in found[:1]:
            del run_["samples"][0]["mhz"]
        self.assertEqual(len(first_run.summary("deep 2000", found)), 4)


class ClockTables(Workers):
    def test_every_program_of_the_benchmark_has_a_place_in_the_clock_table(self):
        # Blood has a second version as well, and this table had no column for it.
        found = counted(**{"vela": (4, 4, 2), "rust_1:by": (4, 4, 2), "blood": (4, 4, 2), "blood:by": (4, 4, 2), "metal_batch": (4, 4, 2)})
        text = report.clock_table(self.report({"size": 8, "large": True, "omitted": {}, "checksum": 1, "complete": found}))
        self.assertRegex(text[0], r"vela \| rust-1 alt \| blood \| blood alt \| metal-batch")


class ShortTables(Workers):
    """The tables for readers who want the outcome."""

    def made(self, **programs):
        runs = [{"program": name.replace("_", "-"), "round": number, "position": 0, "load": 1, "process_ns": ms * 1000000 + number,
                 "samples": [{"wall_ns": ms * 1000, "gpu_ns": 900 * (name == "vela_auto"), "mhz": 338, "steady": True}]}
                for number in range(9) for name, ms in programs.items()]
        rows = [{"size": size, "large": False, "omitted": {}, "checksum": 1, "complete": runs} for size in (8, 16)]
        return {"domains": {"matrix": {"workloads": [{"workload": "multiply", "rows": rows}]}}}

    def test_each_group_is_judged_by_its_fastest_program(self):
        made = self.made(vela_auto=40, vela=80, rust_1=60, blood=50, rust_14=20, **{"rust_14:byRows": 10})
        self.assertEqual(report.tally(made, "complete", "vela-auto"),
                         {"ordinary Vela": (2, 0, 0), "best on one thread": (2, 0, 0), "Rust on all cores": (0, 2, 0)})
        line = report.short_table(made, "complete", "vela-auto")[-1]
        self.assertEqual([cell.strip() for cell in line.strip("|").split("|")],
                         ["matrix/multiply", "16", "40", "2 W", "1.25 W", "0.25 L", "338 MHz"])

    def test_a_loop_that_stayed_on_the_cpu_has_no_gpu_clock(self):
        made = self.made(vela_auto=40, vela=40)
        for run_ in made["domains"]["matrix"]["workloads"][0]["rows"][1]["complete"]:
            run_["samples"][0]["gpu_ns"] = 0
        self.assertIn(" CPU |", report.short_table(made, "complete", "vela-auto")[-1])

    def test_an_unusable_size_counts_nowhere(self):
        made = self.made(vela_auto=40, vela=80)
        made["domains"]["matrix"]["workloads"][0]["rows"][1]["unequal"] = {"complete": "clock"}
        self.assertEqual(report.tally(made, "complete", "vela-auto")["ordinary Vela"], (1, 0, 0))
        self.assertIn("|    8 |", report.short_table(made, "complete", "vela-auto")[-1])

    def test_published_samples_are_a_compressed_list_of_parts(self):
        path = self.tmp / "samples.json.gz"
        path.write_bytes(gzip.compress(b'[{"kind": 1}, {"kind": 2}]'))
        self.assertEqual(report.read(path), [{"kind": 1}, {"kind": 2}])
        path.write_text('{"kind": 1}')
        self.assertEqual(report.read(path), [{"kind": 1}])


class FirstLoops(Workers):
    """first_loop.py with scripts in place of the compiled workers."""

    SIDES = ["vela-auto a", "vela-auto b", "vela"]

    def made(self):
        made = [Program(name, [build.bundle(self.tmp / "bin", side)], "auto") for name, side in zip(self.SIDES, ("old", "new"))]
        for program in made:
            # The cache is filled only if the program has to use the device.
            cache = build.cache(program.command[0]) / "com.apple.metal/32024"
            Path(program.command[0]).write_text(
                f'#!/bin/sh\n[ "$VELA_GPU" = require ] && mkdir -p "{cache}" && echo shader > "{cache}/libraries.data"\n'
                f'exec {sys.executable} -I {self.tmp / "fake.py"} $([ "$VELA_GPU" = require ] && echo device 800 || echo cpu 100) '
                f'{self.log} "$@"\n')
            Path(program.command[0]).chmod(0o755)
        return [*made, self.fake("vela")]

    def test_the_cache_is_full_before_the_first_sample(self):
        made, turn = self.made(), self.turn()
        attempts = first_loop.measured(made, "fill", 8, 6, turn)
        self.assertEqual([(a["unequal"], len(a["runs"])) for a in attempts], [(None, 18)])
        self.assertFalse(any(s["gpu_ns"] for run_ in attempts[0]["runs"] for s in run_["samples"]))
        with mock.patch.object(build, "has_shaders", lambda _: False), self.assertRaisesRegex(Rejected, "vela-auto a left no shader"):
            first_loop.fill(made, "fill", 8, turn)

    def test_an_unequal_case_is_measured_twice(self):
        turn = self.turn()
        for reasons, kept in ((["slow", None], 2), (["slow", "slow"], 2), ([None], 1)):
            with mock.patch.object(report, "unequal", mock.Mock(side_effect=reasons)):
                attempts = first_loop.measured([self.fake("vela")], "fill", 8, 6, turn)
            self.assertEqual([a["unequal"] for a in attempts], reasons)
            self.assertEqual(len(attempts), kept)

    def test_table(self):
        runs_ = lambda *ms: [{"program": name, "round": n, "process_ns": (t + 10) * 10 ** 6, "samples": [{"wall_ns": t * 10 ** 6, "gpu_ns": 5 * (t == 9)}]}
                             for n in range(6) for name, t in zip(self.SIDES, ms)]
        lines = first_loop.table({"mandelbrot 64": [{"unequal": None, "runs": runs_(6, 2, 2)}],
                                  "mandelbrot 512": [{"unequal": "slow", "runs": runs_(1, 1, 1)}, {"unequal": None, "runs": runs_(9, 9, 90)}],
                                  "premultiply 256": [{"unequal": "slow", "runs": []}, {"unequal": "slower", "runs": []}]}, self.SIDES)
        cells = [[cell.strip() for cell in line.strip("|").split("|")] for line in lines[2:5] + lines[8:9]]
        self.assertEqual(cells[0], ["mandelbrot", "64", "6", "2", "2", "3 W", "0 and 0 of 6"])
        self.assertEqual(cells[1], ["mandelbrot", "512", "9", "9", "90", "1 =", "6 and 6 of 6"])
        self.assertEqual(cells[2][2], "not usable, see below")
        self.assertEqual(cells[3], ["mandelbrot", "64", "16", "12", "12", "1.33 W", "0 and 0 of 6"])
        self.assertEqual(lines[12:], ["- mandelbrot 512, measured once more: slow", "- premultiply 256, measured once more: slow",
                                      "- premultiply 256, NOT USABLE: slower"])


class FirstChanges(Workers):
    def runs(self, old, new, mhz=(400, 400)):
        return [{"program": name, "round": n, "load": 2.0 + n, "samples": [
                    {"loop_ns": ms * 1e6, "gpu_ns": ms * 9e5, "mhz": clock_, "pieces": pieces}]}
                for n, pair in enumerate(zip(old, new))
                for name, ms, clock_, pieces in (("old a", pair[0], mhz[0], 1), ("new b", pair[1], mhz[1], 7))]

    def test_the_verdict_is_about_the_limit(self):
        old = [20] * 10
        for factor, verdict in ((1.0, "LESS"), (1.05, "LESS"), (1.15, "MORE"), (0.5, "LESS")):
            with self.subTest(factor=factor):
                self.assertEqual(first_change.judged(old, [20 * factor] * 10, 0.1)["verdict"], verdict)
        # Seven of ten rounds over the limit could be chance.
        found = first_change.judged(old, [24] * 7 + [20] * 3, 0.1)
        self.assertEqual((found["verdict"], found["over"], found["rounds"]), ("UNDECIDED", 7, 10))

    def test_summary(self):
        found, lines = first_change.summary("card 8", self.runs([20] * 8, [30] * 8, (500, 400)), "old a", "new b", 0.1)
        self.assertEqual((found["verdict"], lines[0]), ("MORE", "card 8: MORE than 10% longer"))
        self.assertIn("elapsed 20 to 30 ms, 1.50 times as long, middle half of the rounds 1.50 to 1.50, over the limit "
                      "in 8 of 8 (p = 0.0078)", lines[1])
        self.assertEqual(lines[2], "  1 pieces before and 7 after, load average 2.0 to 9.0")
        self.assertEqual(lines[3], "  clock 500 to 400 MHz, device time x clock 1.20 times as much")
        runs = self.runs([20, 20] * 4, [24, 20] * 4)
        del runs[0]["samples"][0]["mhz"]
        _, lines = first_change.summary("card 8", runs, "old a", "new b", 0.1)
        self.assertEqual(lines[0], "card 8: UNDECIDED")
        self.assertIn("middle half of the rounds 1.00 to 1.20", lines[1])
        self.assertIn("was not read", lines[3])

    def test_an_interrupted_run_does_not_look_complete(self):
        program = lambda side: self.fake(side, "device", 800, "vela-gpu")
        for patch in (mock.patch.object(compare, "KEPT", self.tmp / "kept"),
                      mock.patch.object(compare, "worker", lambda revision, worker, side, folder: program(side)),
                      mock.patch.object(first_change, "CASES", [("image/first", "card", (8, 16))]),
                      mock.patch.object(first_change, "summary", lambda *_: ({"verdict": "LESS"}, ["a case"])),
                      mock.patch.object(build, "machine", lambda: {})):
            patch.start()
            self.addCleanup(patch.stop)
        def run_main(name, cases):
            done = [[{"load": 1.0}]] * cases + [measure.Busy("the time is over")]
            with mock.patch.object(first_change, "measured", side_effect=done), \
                    contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                code = first_change.main(["a", "b", "--json", str(self.tmp / name)])
            return code, sorted(p.name for p in self.tmp.glob("*.json"))
        self.assertEqual(run_main("one.json", 1), (1, ["one.partial.json"]))
        self.assertEqual(run_main("two.json", 2), (0, ["one.partial.json", "two.json"]))

    def test_every_case_has_a_worker(self):
        cases = first_change.CASES + list(first_change.ordinary())
        self.assertEqual(len({(worker, name) for worker, name, _ in cases}), len(cases))
        for worker, name, _ in cases:
            domain, file = worker.split("/")
            source = (Path(first_change.__file__).parent / domain / "vela" / f"{file}.vel").read_text()
            self.assertIn('"' + name.split(":")[0], source, name)


class Runs(Workers):
    def test_each_program_runs_once_per_round(self):
        row = self.measure([self.fake("vela-gpu", "device", 800, "vela-gpu"), self.fake("vela", "cpu", 10)])
        for kind, reps in (("complete", 1), ("warm", 3)):
            self.assertEqual({(r["round"], r["program"]) for r in row[kind]},
                             {(n, p) for n in range(6) for p in ("vela-gpu", "vela")})
            self.assertEqual([r["position"] for r in row[kind] if r["program"] == "vela"].count(0), 3)
            self.assertTrue(all(len(r["samples"]) == reps and r["process_ns"] > 0 and "load" in r and abs(time.time() - r["started"]) < 600 for r in row[kind]))
        self.assertEqual(report.verdicts(row, "warm", "vela-gpu")["versus"]["vela"]["verdict"], "loss")
        self.assertEqual(report.device_times(row["warm"]),
                         {"vela-gpu": {"median_ns": 40, "on_device": 12, "repetitions": 12}})

    def test_large_sizes_are_whole_processes_only(self):
        row = self.measure([self.fake("vela")], 64, {"large": [64]}, large_rounds=7)
        self.assertEqual((len(row["complete"]), "warm" in row), (7, False))

    def test_small_sizes_are_warm_only(self):
        row = self.measure([self.fake("vela")], 2, {"small": [2]})
        self.assertEqual((len(row["warm"]), "complete" in row), (6, False))
        self.assertEqual(report.gaps(self.report({**row, "warm": row["warm"][:3]})), ["- matrix/fill at 2: 3 of 6 warm rounds"])
        # The cold start belongs to the smallest size of all.
        self.assertEqual([measure.pieces({"small": [2], "sizes": [8]}, size, self.options(cold=5))[0][0] for size in (2, 8)],
                         ["cold", "complete"])

    def test_pieces_keep_the_order_of_the_whole(self):
        programs = [self.fake(name) for name in ("vela", "blood", "rust-1", "rust-14")]
        turn = self.turn()
        ran = lambda *wanted: [(r["round"], r["program"]) for r in measure.measure(
            programs, "fill", 8, {"sizes": [8], "reps": 3}, self.options(), turn, wanted)["warm"]]
        whole = ran(("warm", 0, 6))
        self.assertEqual(ran(("warm", 0, 3), ("warm", 3, 3)), whole)
        self.assertEqual(ran(("warm", 3, 2)), whole[12:20])
        names = [[p for n, p in whole if n == number] for number in range(6)]
        self.assertEqual(names[0], names[1][::-1])
        self.assertGreater(len({tuple(n) for n in names[::2]}), 1)

    def test_wrong_checksum(self):
        row = self.measure([self.fake("vela"), self.fake("rust-1", "wrong")])
        self.assertEqual(set(row), {"size", "rejected"})
        self.assertRegex(row["rejected"], "checksums differ: .*(vela 11.*rust-1 12|rust-1 12.*vela 11)")

    def test_wrong_checksum_in_a_late_run(self):
        self.assertRegex(self.measure([self.fake("vela"), self.fake("rust-1", "late")])["rejected"], "rust-1 12")

    def test_bad_evidence_rejects_the_size(self):
        for fault, reason in (("silent", "no trace line"), ("fallback", "ran again on the CPU"), ("zero", "without device time"),
                              ("foreign", "expected vela-gpu"), ("crash", "exited with 70")):
            with self.subTest(fault):
                row = self.measure([self.fake("vela-gpu", fault, 100, "vela-gpu"), self.fake("vela")], rounds=1)
                self.assertRegex(row["rejected"], reason)

    def test_a_check_does_not_take_the_lock(self):
        with open(self.lock, "a") as other:
            fcntl.flock(other, fcntl.LOCK_EX)
            row = measure.check([self.fake("vela"), self.fake("blood")], "fill", 8, {})
        self.assertEqual((row["checksum"], [r["program"] for r in row["complete"]]), (11, ["vela", "blood"]))

    def test_every_use_of_the_device_takes_the_lock(self):
        program = self.fake("vela-gpu", "device", 800, "vela-gpu")
        def launch(started, *_, **__):
            self.assertIsNone(started.evidence, "started without the lock")
            return {"checksum": 11, "samples": []}
        for name, work in (("check", lambda: measure.check([self.fake("vela"), program], "fill", 8, {})),
                           ("fill", lambda: measure.fill([program], "fill", 8, measure.Agreement(), self.turn())),
                           ("first run", lambda: first_run.measured([program], "fill", 8, 6, self.turn())),
                           ("first change", lambda: first_change.measured([program], "fill", 8, 6, self.turn()))):
            with self.subTest(name), mock.patch.object(measure, "launch", launch), \
                    mock.patch.object(measure.Turn, "__enter__", side_effect=measure.Busy("waits")), \
                    self.assertRaisesRegex(measure.Busy, "waits"):
                work()


class Commands(Workers):
    """run.py with fake programs in place of the builds."""

    def setUp(self):
        super().setUp()
        for domain in run.DOMAINS:
            (self.tmp / domain).mkdir()
            (self.tmp / domain / "workloads.json").write_text("{}")
        (self.tmp / "matrix/workloads.json").write_text(json.dumps(
            {"fill": {"about": "a fake", "sizes": [64, 8], "large": [4096], "reps": 2}}))
        fakes = [self.fake("vela-gpu", "device", 800, "vela-gpu"), self.fake("vela", "cpu", 1)]
        built = {"missing": {"metal": "no source yet"}, "sha256": {"vela": "ab"}}
        self.build = mock.Mock(side_effect=lambda *_: dict(built))
        for patch in (mock.patch.object(build, "HERE", self.tmp),
                      mock.patch.object(build, "programs", lambda *_: fakes), mock.patch.object(build, "digest", lambda _: "ab"),
                      mock.patch.object(build, "build_domain", self.build)):
            patch.start()
            self.addCleanup(patch.stop)

    def run_main(self, *arguments):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = run.main([str(a) for a in arguments])
        return code, out.getvalue()

    def test_report(self):
        target = self.tmp / "out/report.json"
        # A missing implementation is not a complete success.
        code, out = self.run_main("--rounds", 6, "--cold", 0, "--json", target)
        self.assertEqual(code, 1)
        found = json.loads(target.read_text())
        for key in ("machine", "toolchains", "revision", "load_before", "load_after"):
            self.assertIn(key, found)
        self.assertEqual([r["size"] for r in found["domains"]["matrix"]["workloads"][0]["rows"]], [8, 64, 4096])
        # All five measurements together were short enough for one turn.
        self.assertEqual(found["lock_periods"], 1)
        self.assertIn("matrix: metal is missing, no source yet", out)
        self.assertNotIn(str(Path.home()), target.read_text())
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            self.run_main("--json", target)

    def test_plan_and_parts(self):
        binaries, plan, parts = self.tmp / "bin", self.tmp / "plan.json", self.tmp / "parts"
        code, out = self.run_main("--binaries", binaries, "--plan", plan, "--part-seconds", 1, "--rounds", 6, "--cold", 0)
        written = json.loads(plan.read_text())["parts"]
        covered = {}
        for part in written:
            for domain, name, size, kind, first, count in part["pieces"]:
                covered.setdefault((size, kind), []).extend(range(first, first + count))
        self.assertEqual(covered, {(size, kind): list(range(6)) for size, kind in (
            (8, "complete"), (8, "warm"), (64, "complete"), (64, "warm"), (4096, "complete"))})
        # A part that cannot end in time does not begin.
        with mock.patch.object(measure.Turn, "left", lambda: 0):
            code, out = self.run_main("--binaries", binaries, "--parts", plan, "--json", parts, "--until", "07:00")
        self.assertEqual((code, list(parts.glob("*.json"))), (1, []))
        self.assertIn("no time left for part 1. Repeat the command", out)
        self.run_main("--binaries", binaries, "--parts", plan, "--part", 1, "--json", parts)
        self.assertEqual([p.name for p in parts.glob("*.json")], ["part-01.json"])
        kept = (parts / "part-01.json").read_bytes()
        self.run_main("--binaries", binaries, "--parts", plan, "--json", parts)
        self.assertEqual(len(list(parts.glob("*.json"))), len(written))
        self.assertEqual((parts / "part-01.json").read_bytes(), kept)
        self.assertEqual(self.build.call_count, 3)  # once for each domain
        joined = report.combine([json.loads(p.read_text()) for p in sorted(parts.glob("*.json"))])
        self.assertEqual([r["size"] for r in joined["domains"]["matrix"]["workloads"][0]["rows"]], [8, 64, 4096])
        self.assertEqual(report.gaps(joined), [])
        # A part that was disturbed is measured again. Its samples are kept.
        disturbed = json.loads(kept)
        disturbed["domains"]["matrix"]["workloads"][0]["rows"][0]["complete"][0]["load"] = 1e6
        (parts / "part-01.json").write_text(json.dumps(disturbed))
        self.run_main("--binaries", binaries, "--parts", plan, "--json", parts, "--repeat-above", 1e5)
        self.assertEqual(json.loads((parts / "part-01.disturbed-1").read_text()), disturbed)
        self.assertLess(report.highest_load(json.loads((parts / "part-01.json").read_text())), 1e5)
        # Two runs must not write the same parts or build in the same folder.
        with contextlib.redirect_stderr(io.StringIO()) as problem:
            for folder in (parts, binaries):
                with open(folder / "lock", "a") as other:
                    fcntl.flock(other, fcntl.LOCK_EX)
                    self.assertEqual(self.run_main("--binaries", binaries, "--parts", plan, "--json", parts)[0], 1)
        self.assertRegex(problem.getvalue(), "another run is writing its parts(.|\n)*another run is building")
        # Programs that changed after the plan must not be measured with it.
        with mock.patch.object(build, "digest", lambda _: "cd"), contextlib.redirect_stderr(io.StringIO()) as problem:
            self.assertEqual(self.run_main("--binaries", binaries, "--parts", plan, "--json", self.tmp / "new")[0], 1)
        self.assertIn("changed since it was built", problem.getvalue())

    def test_cases_beyond_a_limit_are_repeated_once(self):
        binaries, plan, parts = self.tmp / "bin", self.tmp / "plan.json", self.tmp / "parts"
        self.run_main("--binaries", binaries, "--plan", plan, "--rounds", 6, "--cold", 0)
        again = lambda: self.run_main("--binaries", binaries, "--parts", plan, "--json", parts, "--again")
        with contextlib.redirect_stderr(io.StringIO()) as problem:
            self.assertEqual(again()[0], 1)
        self.assertIn("part-01.json is missing", problem.getvalue())
        self.run_main("--binaries", binaries, "--parts", plan, "--json", parts)
        self.assertIn("0 cases were beyond a limit, 0 of them twice", again()[1])
        self.assertFalse((parts / "again.json").exists())
        # The clock of one program was low in all rounds of two cases.
        changed = json.loads((parts / "part-01.json").read_text())
        for row in changed["domains"]["matrix"]["workloads"][0]["rows"][:2]:
            for run_ in row["warm"]:
                run_["ready_ghz"] = 2 if run_["program"] == "vela" else 4
        (parts / "part-01.json").write_text(json.dumps(changed))
        code, out = again()
        self.assertIn("matrix/fill at 8, warm, once more: unequal clock of the CPU, 2.00 GHz before the start of vela", out)
        self.assertIn("2 cases were beyond a limit, 0 of them twice", out)
        second = json.loads((parts / "again.json").read_text())
        self.assertEqual(second["again"], [["matrix", "fill", size, "warm"] for size in (8, 64)])
        rows = second["domains"]["matrix"]["workloads"][0]["rows"]
        self.assertEqual([({r["round"] for r in row["warm"]}, "complete" in row) for row in rows], [(set(range(6)), False)] * 2)
        # The same command measures nothing more, whatever came out.
        for run_ in rows[0]["warm"]:
            run_["ready_ghz"] = 3 if run_["program"] == "vela" else 4
        (parts / "again.json").write_text(json.dumps(second))
        kept = self.log.read_text()
        self.assertRegex(again()[1], "2 cases were beyond a limit, 1 of them twice\nmatrix/fill at 8, warm, NOT USABLE: .*3.00 GHz")
        self.assertEqual(self.log.read_text(), kept)

    def test_slow_cpu_programs_do_less(self):
        # 20 repetitions of 100 ms: four are enough for 0.3 s, and the first one does not count.
        self.assertEqual(measure.fewer(20, 0.1, 0.2, 9, "warm"), {"reps": 5, "rounds": 6})
        self.assertEqual(measure.fewer(20, 0.02, 0.1, 9, "warm"), {"reps": 17})
        self.assertEqual(measure.fewer(20, 0.01, 0.1, 9, "warm"), {})
        self.assertEqual(measure.fewer(3, 2, 3, 9, "warm"), {"rounds": 6})
        self.assertEqual(measure.fewer(20, 2, 3, 9, "complete"), {"rounds": 6})
        self.assertEqual(measure.fewer(20, 2, 3, 6, "complete"), {})
        programs = [self.fake("vela", "cpu", 1), self.fake("rust-1", "cpu", 1)]
        row = self.measure(programs, plan={"fewer": {"8 warm": {"vela": {"reps": 2, "rounds": 6}}}}, rounds=8)
        found = {(r["program"], len(r["samples"])) for r in row["warm"]}
        self.assertEqual(found, {("vela", 2), ("rust-1", 3)})
        self.assertEqual([sorted({r["round"] for r in row["warm"] if r["program"] == name}) for name in ("vela", "rust-1")],
                         [list(range(6)), list(range(8))])
        self.assertEqual((len(row["complete"]), row["fewer"]), (16, {"warm": {"vela": {"reps": 2, "rounds": 6}}}))

    def test_what_a_short_run_leaves_out(self):
        takes = lambda kind, forced: [name for name in ("vela", "vela-auto", "vela-gpu", "metal", "metal-batch", "rust-14")
                                      if measure.takes_part(name, kind, self.options(forced_process=forced))]
        self.assertEqual(takes("complete", False), ["vela", "vela-auto", "rust-14"])
        self.assertEqual(len(takes("complete", True)), 6)
        self.assertEqual(len(takes("warm", False)), 6)
        with mock.patch.object(run, "listing", lambda _: {"a": {"sizes": [8]}, "b": {"sizes": [8]}}):
            kinds = lambda name, only: [kind for kind, *_ in measure.pieces(
                run.described(self.options(cold_workload=only), "matrix", name), 8, self.options(cold=5))]
            self.assertEqual([kinds("a", None), kinds("a", ["b"]), kinds("b", ["b"])],
                             [["cold", "complete", "warm"], ["complete", "warm"], ["cold", "complete", "warm"]])

    def test_the_plan_decides_what_slow_programs_leave_out(self):
        binaries, plan, parts = self.tmp / "bin", self.tmp / "plan.json", self.tmp / "parts"
        with mock.patch.object(measure, "fewer", lambda reps, sample, process, count, kind: {"rounds": 6}):
            self.run_main("--binaries", binaries, "--plan", plan, "--rounds", 7, "--cold", 0, "--spare", "--no-forced-process")
        written = json.loads(plan.read_text())
        self.assertEqual(written["fewer"]["matrix/fill"]["8 warm"], {"vela": {"rounds": 6}})
        self.run_main("--binaries", binaries, "--parts", plan, "--json", parts)
        rows = report.combine([json.loads(p.read_text()) for p in sorted(parts.glob("*.json"))])["domains"]["matrix"]["workloads"][0]["rows"]
        count = lambda kind: sorted((r["program"], r["round"]) for r in rows[0][kind])
        self.assertEqual(count("complete"), [("vela", n) for n in range(6)])
        self.assertEqual(count("warm"), [("vela", n) for n in range(6)] + [("vela-gpu", n) for n in range(7)])
        for wrong in (("--spare",), ("--rest", 300)):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                self.run_main(*wrong)

    def test_the_estimate_ignores_waiting(self):
        ran = lambda name, cpu, gpu: {"program": name, "process_ns": 80 * 10 ** 9, "process_cpu_ns": cpu * 10 ** 9,
                                      "samples": [{"wall_ns": 40 * 10 ** 9, "gpu_ns": gpu * 10 ** 9}]}
        self.assertEqual([run.unloaded(r) for r in (ran("vela", 2, 0), ran("rust-4:byRows", 8, 0), ran("rust-1", 8, 0),
                                                    ran("metal", 1, 3))], [2, 2, 8, 4 + run.START])
        options = self.options(rounds=10, large_rounds=6, cold=0)
        row = {"complete": [ran("vela", 2, 0)]}
        # Ten processes of 2 s, and ten with two more repetitions of 1 s.
        self.assertEqual(run.estimate(row, {"sizes": [8], "reps": 3}, 8, options),
                         ([("complete", 10, 2), ("warm", 10, 2 + 2 * 1)], {}))
        self.assertEqual(run.estimate(row, {"sizes": [8], "large": [64], "reps": 3}, 64, options), ([("complete", 6, 2)], {}))

    def test_split(self):
        split = lambda costs: [(p["seconds"], [piece[1:] for piece in p["pieces"]]) for p in run.split(
            [(("m",), kind, count, each) for kind, count, each in costs], 90)]
        # What fits stays whole, even if that leaves a part half empty.
        self.assertEqual(split([("a", 6, 10), ("b", 9, 5), ("c", 9, 5)]),
                         [(60, [["a", 0, 6]]), (90, [["b", 0, 9], ["c", 0, 9]])])
        # Only what exceeds a part is spread, and the last piece shares its part.
        self.assertEqual(split([("a", 6, 40), ("b", 2, 5)]),
                         [(80, [["a", 0, 2]]), (80, [["a", 2, 2]]), (90, [["a", 4, 2], ["b", 0, 2]])])
        self.assertEqual(split([("a", 2, 200)]), [(200, [["a", 0, 1]]), (200, [["a", 1, 1]])])


class Locks(Workers):
    def test_no_timed_run_while_another_benchmark_holds_the_lock(self):
        done = []
        job = threading.Thread(target=lambda: done.append(measure.rounds(
            [self.fake("vela")], "fill", 8, 2, range(2), measure.Agreement(), self.turn())))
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
            with self.assertRaisesRegex(measure.Busy, "held by another benchmark"):
                with measure.Turn(self.lock, timeout=0.1):
                    self.fail("entered")
            fcntl.flock(other, fcntl.LOCK_UN)
        # The abandoned wait must not keep the lock for itself.
        turn = measure.Turn(self.lock, timeout=10)
        with turn:
            pass
        turn.close()

    def test_nothing_starts_after_the_last_moment(self):
        now = time.mktime((2027, 1, 1, 23, 50, 0, 0, 0, -1))
        self.assertEqual([measure.moment(text, now) - now for text in ("23:55", "00:55", "23:50")], [300, 3900, 86400])
        turn = measure.Turn(self.lock)
        with mock.patch.object(measure.Turn, "UNTIL", time.time() + 60), turn:
            pass
        # Also in the middle of a series, and the lock is free afterwards.
        with mock.patch.object(measure.Turn, "UNTIL", time.time() - 1), self.assertRaisesRegex(measure.Busy, "is over"):
            with turn:
                self.fail("entered")
        with open(self.lock, "a") as other:
            fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            # Waiting for the lock ends then too.
            with mock.patch.object(measure.Turn, "UNTIL", time.time() + 0.2), self.assertRaises(measure.Busy):
                with measure.Turn(self.lock):
                    self.fail("entered")

    def test_a_stuck_program_gives_the_lock_back(self):
        with mock.patch.object(measure, "LONGEST", 0.3), mock.patch.dict(os.environ, {"FAKE_SLEEP": "20"}):
            row = self.measure([self.fake("vela")], rounds=6)
        self.assertIn("vela took longer than 0.3 s", row["rejected"])

    def test_a_turn_ends_after_its_budget(self):
        held = []
        turn = measure.Turn(self.lock, held=held)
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
        script = ("import sys; sys.path.insert(0, sys.argv[1]); import measure; from protocol import Program; "
                  "measure.rounds([Program('vela', [sys.executable, '-I', *sys.argv[3:]])], 'fill', 8, 1, range(5), "
                  "measure.Agreement(), measure.Turn(sys.argv[2]))")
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


if __name__ == "__main__":
    unittest.main()
