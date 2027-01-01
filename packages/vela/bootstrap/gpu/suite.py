"""Run the GPU test files side by side and sum up what was really tested.

    python3 -B packages/vela/bootstrap/gpu/suite.py [--jobs N] [FILE ...]

The output of each file is printed in one piece when it ends. The last line
names the case of metal.py, the device and the number of tests that ran. A file
that fails, crashes or reports no result makes the command fail. Without FILE,
run everything that needs more than the planner and the launcher.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

import metal

ROOT = Path(__file__).resolve().parents[4]
GPU = "packages/vela/bootstrap/gpu/"
# The slowest come first, so that none of them is left to run alone.
FILES = [
    GPU + "failure_test.py", GPU + "batch_test.py", GPU + "differential_test.py", GPU + "legality_test.py",
    GPU + "numeric_test.py", GPU + "shader_test.py", GPU + "fallback_test.py",
    "tools/darwin/gpu/bridge_test.py", "tools/darwin/gpu/memory_test.py",
    "examples/gpu/image/image_test.py", "examples/gpu/matrix/matrix_test.py", "examples/gpu/particles/particles_test.py",
]
LIMIT = 900  # seconds for one file


def run_one(file, report):
    """Run one file in this process and write how many of its tests ran."""
    path = ROOT / file
    sys.path.insert(0, str(path.parent))
    sys.argv = [str(path)]
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[path.stem] = module
    spec.loader.exec_module(module)
    tests = unittest.defaultTestLoader.loadTestsFromModule(module)
    count = tests.countTestCases()
    result = unittest.TextTestRunner(verbosity=2).run(tests)
    # A class that skips itself as a whole does not name its tests.
    unnamed = [test.id() for test, _ in result.skipped if not isinstance(test, unittest.TestCase)]
    if unnamed:
        print("skipped without naming the tests:", *unnamed)
        return 1
    skipped = {getattr(test, "test_case", test).id() for test, _ in result.skipped}
    Path(report).write_text(json.dumps({"ran": count - len(skipped), "skipped": len(skipped)}))
    return 0 if result.wasSuccessful() and count else 1


def launch(file, work):
    # Apple's python3 adds an SDK to the environment, which would select
    # another build of the compiler than a shell does.
    env = {k: v for k, v in os.environ.items()
           if k not in ("SDKROOT", "CPATH", "LIBRARY_PATH") and not k.startswith("VELA_GPU")}
    report = Path(work) / file.replace("/", "_")
    log = report.with_suffix(".log")
    began = time.monotonic()
    with log.open("wb") as out:
        try:
            status = subprocess.run([sys.executable, "-B", __file__, "--one", file, report], cwd=ROOT, env=env,
                                    stdin=subprocess.DEVNULL, stdout=out, stderr=out, timeout=LIMIT).returncode
        except subprocess.TimeoutExpired:
            status = f"no end after {LIMIT} s"
    counts = json.loads(report.read_text()) if report.exists() else None
    return status, log.read_text(errors="replace"), counts, time.monotonic() - began


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--jobs", type=int, default=3)
    parser.add_argument("files", nargs="*", metavar="FILE")
    options = parser.parse_args()
    files = [str(Path(file).resolve().relative_to(ROOT)) for file in options.files] or FILES
    mac = metal.mac()
    failed, ran, skipped = [], 0, 0
    with tempfile.TemporaryDirectory() as work, ThreadPoolExecutor(options.jobs) as pool:
        running = {pool.submit(launch, file, work): file for file in files}
        for done in as_completed(running):
            file = running[done]
            status, output, counts, seconds = done.result()
            if status or not counts:
                failed.append(file)
            counts = counts or {"ran": 0, "skipped": 0}
            ran += counts["ran"]
            skipped += counts["skipped"]
            print(f"===== {file}: {'FAILED, status ' + str(status) if file in failed else 'ok'}, "
                  f"{counts['ran']} tests ran, {counts['skipped']} skipped, {seconds:.0f} s\n{output}", flush=True)
    for file in failed:
        print(f"FAILED {file}")
    detail = f" ({mac.reason})" if mac.reason else ""
    print(f"GPU tests: case {mac.case}, device {mac.device}{detail}. {ran} tests ran, {skipped} skipped, "
          f"{len(failed)} of {len(files)} files failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(run_one(*sys.argv[2:]) if sys.argv[1:2] == ["--one"] else main())
