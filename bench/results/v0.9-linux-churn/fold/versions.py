"""Run one N-body workload with three Vela builds in all six orders."""
import argparse
import hashlib
from itertools import permutations
import json
import os
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))
from bench.upstream.full.run import run_one, setup

REPORTS = {"previous": HERE.parent.with_name("v0.9-linux-lifetimes") / "full.json",
           "counted": HERE.parent / "full.json", "folded": HERE / "full.json"}
ORDERS = list(permutations(REPORTS)) * 3


def require(ok, label):
    if not ok:
        raise ValueError(label)


def inputs():
    hashes = {}
    checksum = None
    for name, file in REPORTS.items():
        full = json.loads(file.read_bytes())
        require(full["samples_per_process"] == 5, "samples per process")
        actual = full["cases"]["nbody"]["checksum"]
        require(checksum is None or checksum == actual, "different answers")
        checksum = actual
        hashes[name] = full["environment"]["binary_sha256"]["vx"]
    return hashes, checksum


def collect(folders):
    hashes, expected = inputs()
    require(expected == setup()["nbody"], "reference")
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    builds = dict(zip(REPORTS, folders, strict=True))
    for name, folder in builds.items():
        require(hashlib.sha256((folder / "vx").read_bytes()).hexdigest() == hashes[name], name)
        run_one(folder, "vela", "nbody", expected, check=True)
    samples = [{key: run_one(builds[key], "vela", "nbody", expected) for key in order} for order in ORDERS]
    return {"cpu": cpu, "checksum": expected, "sha256": hashes, "wall_ns": samples}


def replay(data):
    hashes, expected = inputs()
    require(data["sha256"] == hashes and data["checksum"] == expected, "workers and answers")
    require(type(data["cpu"]) is int and data["cpu"] >= 0, "CPU")
    rows = data["wall_ns"]
    require([tuple(s) for s in rows] == ORDERS, "trial order")
    require(all(type(t) is int and t > 0 for s in rows for t in s.values()), "elapsed clocks")
    for name in REPORTS:
        value = median(s[name] for s in rows) / 1e6
        print(f"{name} {value:.4f} ms")
    for name in ("previous", "counted"):
        wins = sum(s["folded"] < s[name] for s in rows)
        print(f"folded lower than {name} in {wins}/{len(rows)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", nargs=3, type=Path, metavar=("PREVIOUS", "COUNTED", "FOLDED"))
    parser.add_argument("--report", type=Path, default=HERE / "versions.json")
    args = parser.parse_args()
    if args.run:
        require(not args.report.exists(), "choose a fresh report")
        data = collect([f.resolve() for f in args.run])
        replay(data)
        with args.report.open("x") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    else:
        replay(json.loads(args.report.read_bytes()))


if __name__ == "__main__":
    main()
