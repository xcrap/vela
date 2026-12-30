"""Compare four native-object builds of the same kernel on Linux x86-64.
Run from the root with four pair.py build directories as arguments.
"""
from pathlib import Path
import hashlib
import itertools
import json
import os
import random
import statistics
import subprocess
import sys

sys.path.insert(0, str(Path("bench").resolve()))
import run as kernel


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def measure(paths):
    if len(paths) != 4:
        raise ValueError("expected baseline, bytes, stack and combined")
    builds = []
    for path in paths:
        meta = json.loads((path / "inputs.json").read_text())
        if digest(path / "vela.s") != meta["assembly"]:
            raise ValueError("assembly changed")
        builds.append(dict(compiler=meta["compiler"], assembly=meta["assembly"],
                           executable=digest(path / "pair"), harness=digest(path / "pair.c")))
    if len({(b["assembly"], b["harness"]) for b in builds}) != 1:
        raise ValueError("inputs differ")
    cpus = sorted(os.sched_getaffinity(0))
    rng = random.Random(4209)
    rows = []
    try:
        for repeat in range(2):
            for cpu in cpus:
                os.sched_setaffinity(0, [cpu])
                orders = list(itertools.permutations(range(4)))
                rng.shuffle(orders)
                for order in orders:
                    times = [0] * 4
                    for i in order:
                        times[i] = int(subprocess.check_output(
                            [paths[i] / "pair", "packets", str(len(rows))])) / 4
                    rows.append(dict(cpu=cpu, order=order, cpu_ns=times))
    finally:
        os.sched_setaffinity(0, cpus)
    cols = list(zip(*(r["cpu_ns"] for r in rows)))
    for i, col in enumerate(cols):
        print(i, "median ms", statistics.median(col)/1e6,
              kernel.compare(col, cols[0], .05/3) if i else "", file=sys.stderr)
    print(json.dumps(dict(builds=builds, samples=rows), indent=2))


if __name__ == "__main__":
    measure([Path(p) for p in sys.argv[1:]])
