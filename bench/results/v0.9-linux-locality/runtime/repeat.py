"""Repeat four full-suite workloads with all workers on one logical CPU."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))
from bench.upstream.full.run import LANGS, ORDERS, measure, setup

ROWS = ("bitset_and", "arena_alloc_20k", "alloc_churn_mixed", "nbody")
WORKERS = ("vx", "rs", "bvr")
ROUNDS = 2 * len(ORDERS)


def require(ok, label):
    if not ok:
        raise ValueError(label)


def collect(directory, full):
    checksums = setup()
    for name in WORKERS:
        image = (directory / name).read_bytes()
        digest = hashlib.sha256(image).hexdigest()
        require(digest == full["environment"]["binary_sha256"][name], name)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    golden = {name: full["cases"][name]["checksum"] for name in ROWS}
    require(all(checksums[k] == golden[k] for k in ROWS), "pinned checksums")
    return {"cpu": cpu, "cases": measure(directory, golden, ROUNDS)}


def replay(data, full, digest):
    require(data["full_sha256"] == digest, "full report")
    require(full["samples_per_process"] == 5, "samples per process")
    require(type(data["cpu"]) is int and data["cpu"] >= 0, "CPU")
    require(tuple(data["cases"]) == ROWS, "workloads")
    print("workload,vela_ms,blood_ms,rust_ms")
    for i, name in enumerate(ROWS):
        case = data["cases"][name]
        require(case["checksum"] == full["cases"][name]["checksum"], "checksum")
        samples = case["samples"]
        require(len(samples) == ROUNDS, "sample count")
        for j, entry in enumerate(samples):
            order = ORDERS[(i + j) % len(ORDERS)]
            times = entry["wall_ns"]
            require(tuple(entry["order"]) == order and tuple(times) == order, "order")
            require(all(type(t) is int and t > 0 for t in times.values()), "time")
        medians = {k: median(s["wall_ns"][k] for s in samples) for k in LANGS}
        require(case["median_ns"] == medians, "medians")
        print(name + "".join(f",{n / 1e6:.4f}" for n in medians.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--full", type=Path, default=HERE.parent / "full.json")
    parser.add_argument("--run", type=Path, help="directory with the matching vx, rs and bvr workers")
    parser.add_argument("--report", type=Path, default=HERE / "repeat.json")
    args = parser.parse_args()
    source = args.full.read_bytes()
    full = json.loads(source)
    digest = hashlib.sha256(source).hexdigest()
    if args.run:
        require(not args.report.exists(), "use a fresh report path")
        data = collect(args.run.resolve(), full)
        data["full_sha256"] = digest
        replay(data, full, digest)
        with args.report.open("x") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    else:
        replay(json.loads(args.report.read_bytes()), full, digest)


if __name__ == "__main__":
    main()
