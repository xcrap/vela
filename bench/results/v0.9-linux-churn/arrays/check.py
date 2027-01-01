"""Replay both one-CPU comparisons or collect them from exact suite workers."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "runtime"))
import compare
import repeat


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", nargs=2, type=Path, metavar=("BEFORE", "AFTER"))
    parser.add_argument("--output", type=Path, default=HERE)
    args = parser.parse_args()
    compare.ROWS = repeat.ROWS = ("alloc_churn_mixed", "nbody", "json_parse")
    compare.REPORTS = {"before": HERE.parent / "speed/full.json", "after": HERE / "full.json"}
    raw = compare.REPORTS["after"].read_bytes()
    full = json.loads(raw)
    digest = hashlib.sha256(raw).hexdigest()
    paths = [args.output / name for name in ("paired.json", "repeat.json")]
    if args.run:
        before, after = [path.resolve() for path in args.run]
        compare.require(not any(path.exists() for path in paths), "choose a fresh output directory")
        args.output.mkdir(exist_ok=True)
        os.sched_setaffinity(0, {min(os.sched_getaffinity(0))})
        paired = compare.collect(before, after, False)
        trial = repeat.collect(after, full)
        trial["full_sha256"] = digest
    else:
        paired, trial = [json.loads(path.read_bytes()) for path in paths]
    compare.replay(paired)
    print("workload,process_before_ms,process_after_ms,change,lower_cpu_pairs")
    for name, case in paired["cases"].items():
        times = case["process_us"]
        a, b = [median(t[key] for t in times) / 1000 for key in ("before", "after")]
        lower = sum(t["after"] < t["before"] for t in times)
        print(f"{name},{a:.3f},{b:.3f},{b/a-1:+.1%},{lower}/{len(times)}")
    repeat.replay(trial, full, digest)
    compare.require(paired["cpus"] == [trial["cpu"]], "both comparisons must use one CPU")
    if args.run:
        for path, data in zip(paths, (paired, trial)):
            with path.open("x") as f:
                json.dump(data, f, indent=2)
                f.write("\n")


if __name__ == "__main__":
    main()
