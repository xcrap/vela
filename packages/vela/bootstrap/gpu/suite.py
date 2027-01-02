"""Run the GPU test files side by side and sum up what was really tested.

    python3 -B packages/vela/bootstrap/gpu/suite.py [--jobs N] [FILE ...]
    python3 -B packages/vela/bootstrap/gpu/suite.py --trial SECONDS [FILE ...]

The output of each file is printed in one piece when it ends. The last line
names the case of metal.py, the device and the number of tests that ran. A file
that fails, crashes or reports no result makes the command fail. Without FILE,
run all files except the four that test the planner and the launcher.

--trial describes the first Metal device and then runs only the tests that use
it, even if it lacks Apple7. Ordinary builds refuse such a device, so these
are test builds. The slowest tests are left out. What has not ended after
SECONDS is stopped and counted.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import importlib.util
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
import unittest

import metal

ROOT = Path(__file__).resolve().parents[4]
# An earlier step of the Mac job names these.
LAUNCHER = {"flag_test.py", "plan_test.py", "library_test.py", "worker_test.py"}
# These take longest and start first, so that none of them is left to run alone.
SLOW = ["edge_test.py", "failure_test.py", "batch_test.py", "differential_test.py", "numeric_test.py", "shader_test.py", "particles_test.py"]
# The same for a trial. Starting a GPU program takes several times as long on
# GitHub's virtual Mac, so the files with the most starts come first there.
SLOW_IN_TRIAL = ["batch_test.py", "legality_test.py", "quick_test.py", "trap_test.py", "failure_test.py", "memory_test.py",
                 "constant_test.py", "bridge_test.py", "shader_test.py", "divide_test.py", "updates_test.py", "combine_test.py",
                 "operand_test.py", "particles_test.py", "worker_test.py", "numeric_test.py", "differential_test.py",
                 "helpers_test.py", "plan_test.py"]
# A trial has no time for these. They mostly keep the CPU busy, wait for the
# default mode or repeat what a shorter test shows.
LEFT_OUT = {
    "batch_test.py": {"test_default_mode"},
    "budget_test.py": {"test_long_loops_end_on_the_cpu"},
    "constant_test.py": {"test_zero_divisors_in_the_default_mode"},
    "differential_test.py": {"test_fixed_programs", "test_bytes_of_strings", "test_inner_loops_of_unknown_length", "test_constants_near_powers_of_two"},
    "edge_test.py": {"test_both_sides_of_the_budget"},
    "failure_test.py": {"test_batches_without_a_failure", "test_lost_copies_in_batches"},
    "legality_test.py": {"test_lost_trap_in_the_default_mode"},
}
LIMIT = 600  # seconds for one file, so that the Mac job still prints the summary within its 20 minutes


def every_file():
    """Find the files instead of listing them, so that a new one cannot be forgotten."""
    found = [*ROOT.glob("packages/vela/bootstrap/gpu/*_test.py"), *ROOT.glob("tools/darwin/gpu/*_test.py"),
             *ROOT.glob("examples/gpu/*/*_test.py")]
    first = SLOW_IN_TRIAL if metal.trial() else SLOW
    rank = {name: at for at, name in enumerate(first)}
    return [str(path.relative_to(ROOT)) for path in sorted(found, key=lambda path: (rank.get(path.name, len(first)), path))
            if (re.search("needs_device|uses_device", path.read_text()) if metal.trial() else path.name not in LAUNCHER)]


EMPTY = {"all": 0, "ran": 0, "skipped": 0, "passed": 0, "failed": [], "seconds": {}, "running": None}


class Result(unittest.TextTestResult):
    """Keep the counts on disk, because a device that hangs ends the process."""
    report, count, seconds, running = None, 0, {}, None

    def startTest(self, test):
        super().startTest(test)
        self.running = test.id(), time.time()
        self.write()

    def stopTest(self, test):
        super().stopTest(test)
        self.seconds[test.id()] = round(time.time() - self.running[1], 1)
        self.running = None
        self.write()

    def write(self):
        # A class that could not start is not a test, but it is listed.
        names = lambda found: {getattr(test, "test_case", test).id() for test in found}
        skipped = names(test for test, _ in self.skipped)
        failed = names([test for test, _ in self.failures + self.errors] + self.unexpectedSuccesses)
        ran = self.seconds.keys() - skipped
        Path(self.report).write_text(json.dumps({"all": self.count, "ran": len(ran), "skipped": len(skipped),
                                                 "passed": len(ran - failed), "failed": sorted(failed),
                                                 "seconds": self.seconds, "running": self.running}))


def marked(tests):
    """The tests that use the device."""
    for test in tests:
        if isinstance(test, unittest.TestSuite):
            yield from marked(test)
        elif getattr(getattr(test, test._testMethodName), "uses_device", getattr(test, "uses_device", False)):
            yield test


def watch_vela():
    """Fail a test that starts ./vela without metal.environment(). Started
    directly, it would rebuild the compiler's tools and hide a failed planner."""
    start = subprocess.Popen.__init__

    def checked(self, args, *rest, **options):
        # A command for the shell is one string.
        program = args.split()[0] if isinstance(args, str) else args[0] if isinstance(args, (list, tuple)) else args
        if Path(program).name == "vela" and "VELA_GPU_PLANNER" not in (options.get("env") or {}):
            raise AssertionError(f"start ./vela with env=environment() from metal.py: {args}")
        start(self, args, *rest, **options)
    subprocess.Popen.__init__ = checked


def run_one(file, report):
    """Run one file in this process and write how many of its tests ran."""
    path = ROOT / file
    watch_vela()
    sys.path.insert(0, str(path.parent))
    sys.argv = [str(path)]
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[path.stem] = module
    spec.loader.exec_module(module)
    tests = unittest.defaultTestLoader.loadTestsFromModule(module)
    device, left_out = list(marked(tests)), LEFT_OUT.get(path.name, set())
    if not left_out <= {test._testMethodName for test in device}:
        raise AssertionError(f"LEFT_OUT names a test that {file} does not have: {left_out}")
    if metal.trial():
        tests = unittest.TestSuite(test for test in device if test._testMethodName not in left_out)
    Result.report, Result.count = report, tests.countTestCases()
    if not Result.count:
        Path(report).write_text(json.dumps(EMPTY))
        return 0 if metal.trial() else 1
    runner = unittest.TextTestRunner(verbosity=2, resultclass=Result)
    # Also write before the first and after the last test. A class that takes
    # long to start or fails to do so has no test that ends.
    runner._makeResult().write()
    result = runner.run(tests)
    result.write()
    # A class that skips itself as a whole does not name its tests.
    unnamed = [test.id() for test, _ in result.skipped if not isinstance(test, unittest.TestCase)]
    if unnamed:
        print("skipped without naming the tests:", *unnamed)
        return 1
    return 0 if result.wasSuccessful() else 1


def programs(group):
    """What a file was running when it was stopped. A program that hangs is the one with the longest time."""
    listed = subprocess.run(["ps", "-axo", "pgid=,etime=,command="], capture_output=True, text=True).stdout
    found = [line.split(None, 1) for line in listed.splitlines()]
    return "".join(f"was running: {text[:200]}\n" for owner, text in found if owner == str(group) and " --one " not in text)


def launch(file, work, deadline):
    report = Path(work) / file.replace("/", "_")
    log = report.with_suffix(".log")
    began = time.monotonic()
    limit = min(LIMIT, deadline - began)
    status, left = "not started", ""
    if limit > 0:
        with log.open("wb") as out:
            # Stop the programs of a test as well, since they would keep the device.
            running = subprocess.Popen([sys.executable, "-B", __file__, "--one", file, report], cwd=ROOT, env=metal.environment(),
                                       stdin=subprocess.DEVNULL, stdout=out, stderr=out, start_new_session=metal.trial())
            try:
                status = running.wait(limit)
            except subprocess.TimeoutExpired:
                status = f"no end after {limit:.0f} s"
                left = "\n" + programs(running.pid)
                os.killpg(running.pid, signal.SIGKILL) if metal.trial() else running.kill()
    counts = json.loads(report.read_text()) if report.exists() else None
    return status, (log.read_text(errors="replace") if log.exists() else "") + left, counts, time.monotonic() - began


def print_times(counts):
    """Tell a slow test from one that hangs."""
    slowest = sorted(counts["seconds"].items(), key=lambda test: -test[1])[:5]
    print("slowest:", ", ".join(f"{name.split('.')[-1]} {seconds:.0f} s" for name, seconds in slowest) or "no test ended")
    if counts["running"]:
        name, began = counts["running"]
        print(f"stopped in {name.split('.')[-1]} after {time.time() - began:.0f} s")
    print(flush=True)


def describe():
    """Print what the device can do, apart from what the tests make of it."""
    with tempfile.TemporaryDirectory() as work:
        report, program, source = (Path(work) / name for name in ("report", "program", "program.metal"))
        subprocess.run(["/usr/bin/clang", "-fobjc-arc", "-Wall", "-Wextra", "-Werror", Path(__file__).with_name("device_report.m"),
                        "-framework", "Metal", "-framework", "Foundation", "-o", report], check=True, timeout=120)
        subprocess.run([ROOT / "vela", "build", ROOT / "examples/gpu/matrix/main.vel", "--with-gpu", "-o", program], check=True,
                       cwd=ROOT, env=metal.environment(), stderr=subprocess.DEVNULL, timeout=240)
        found = program.read_bytes()
        source.write_bytes(found[found.index(b"#include <metal_stdlib>"):].split(b"\0")[0])
        try:
            subprocess.run([report, source], timeout=60)
        except subprocess.TimeoutExpired:
            print("  no end after 60 s")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("--trial", type=int, metavar="SECONDS")
    parser.add_argument("files", nargs="*", metavar="FILE")
    options = parser.parse_args()
    began = time.monotonic()
    if options.trial:
        os.environ["GPU_TRIAL"] = "1"
    files = [str(Path(file).resolve().relative_to(ROOT)) for file in options.files] or every_file()
    mac = metal.mac()
    if options.trial:
        if mac.reason:
            print(f"GPU trial: nothing to try, {mac.reason}.")
            return 0
        describe()
    failed, stopped, bad, itself, ran, skipped, passed, unfinished = [], [], [], [], 0, 0, 0, 0
    deadline = began + (options.trial or len(files) * LIMIT)
    with tempfile.TemporaryDirectory() as work, ThreadPoolExecutor(options.jobs) as pool:
        running = {pool.submit(launch, file, work, deadline): file for file in files}
        for done in as_completed(running):
            file = running[done]
            status, output, counts, seconds = done.result()
            if options.trial and isinstance(status, str):
                stopped.append(file)
            elif status or not counts:
                failed.append(file)
            counts = counts or EMPTY
            if options.trial and not status and not counts["all"]:
                continue
            ran += counts["ran"]
            skipped += counts["skipped"]
            passed += counts["passed"]
            bad += counts["failed"]
            unfinished += counts["all"] - counts["ran"] - counts["skipped"]
            verdict = f"FAILED, status {status}" if file in failed else status if file in stopped else "ok"
            print(f"===== {file}: {verdict}, "
                  f"{counts['ran']} tests ran, {counts['skipped']} skipped, {seconds:.0f} s\n{output}", flush=True)
            if options.trial:
                print_times(counts)
                itself += [f"{file}: {line}" for line in output.splitlines() if metal.ITSELF in line]
    if options.trial:
        print("left out:", *(name for file in files for name in sorted(LEFT_OUT.get(Path(file).name, ()))))
        print(*itself, *(f"failed {name}" for name in bad), sep="\n")
    for file in failed:
        print(f"FAILED {file}")
    if options.trial:
        print(f"GPU trial: device {mac.device}. {passed} of {ran} tests passed, {skipped} skipped, "
              f"{unfinished} did not end. {len(failed)} files failed, {len(stopped)} of {len(files)} were stopped or not started.")
        return 1 if failed or stopped else 0
    detail = f" ({mac.reason})" if mac.reason else ""
    print(f"GPU tests: case {mac.case}, device {mac.device}{detail}. {ran} tests ran, {skipped} skipped, "
          f"{len(failed)} of {len(files)} files failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(run_one(*sys.argv[2:]) if sys.argv[1:2] == ["--one"] else main())
