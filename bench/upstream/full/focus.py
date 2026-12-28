"""Balanced elapsed-time comparison against a second local Vela checkout."""
import argparse
from datetime import datetime, timezone
from itertools import permutations
import json
from pathlib import Path
import random
from statistics import median
import subprocess
import sys
import tempfile

import build
from run import run_one

NAMES = ("vela", "blood", "rust", "previous")
SEED = 617


def orders(rng):
    result = list(permutations(NAMES))
    rng.shuffle(result)
    return result


def compare(work, old, selected):
    cases = {}
    rng = random.Random(SEED)
    for row, expected in selected.items():
        samples = []
        for order in orders(rng):
            times = {}
            for name in order:
                path, lang = (old, "vela") if name == "previous" else (work, name)
                times[name] = run_one(path, lang, row, expected)
            samples.append(dict(order=order, wall_ns=times))
        medians = {k: median(s["wall_ns"][k] for s in samples) for k in NAMES}
        cases[row] = dict(checksum=expected, samples=samples, median_ns=medians)
        print(row, medians, flush=True)
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--previous", type=Path, required=True,
                        help="trusted checkout whose build.py and Vela driver will run")
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("rows", nargs="+")
    args = parser.parse_args()
    if args.json.exists():
        parser.error("choose a new report path")
    path = (args.previous / "bench/upstream/full").resolve(strict=True)
    if path == build.HERE:
        parser.error("the baseline must be a separate checkout")
    golden = build.setup()
    if len(set(args.rows)) != len(args.rows) or set(args.rows) - golden.keys():
        parser.error("select unique rows from the pinned suite")
    # Require identical upstream sources, expected answers and fixtures.
    if any(build.sha(path / p) != digest for p, digest in build.PINS.items()):
        parser.error("the upstream revisions differ")
    with tempfile.TemporaryDirectory() as name:
        work = Path(name)
        old = work / "previous"
        old.mkdir()
        code = ("from build import build_vela, setup; from pathlib import Path; import sys, json; "
                "setup(); print(json.dumps(build_vela(Path(sys.argv[1]))))")
        baseline = json.loads(subprocess.check_output([sys.executable, "-B", "-c", code, old], cwd=path))
        environment = build.build(work)
        binaries = {k: build.sha(p) for k, p in zip(NAMES, (work/"vx", work/"bvr", work/"rs", old/"vx"))}
        cases = compare(work, old, {row: golden[row] for row in args.rows})
    data = dict(time_utc=datetime.now(timezone.utc).isoformat(), order_seed=SEED,
                upstream_commit=build.REV, samples_per_process=5, previous=baseline,
                environment=environment, binary_sha256=binaries, cases=cases)
    with args.json.open("x") as f:
        json.dump(data, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
