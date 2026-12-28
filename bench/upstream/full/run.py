#!/usr/bin/env python3
"""Run the pinned Blood suite and independently compiled Vela and Rust ports."""
import argparse
import datetime
from itertools import permutations
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
from build import ROOT, REV, build, setup

LANGS = ("vela", "blood", "rust")
ORDERS = list(permutations(LANGS))


def run_one(work, lang, row, expected):
    commands = {"vela": [work / "vx"], "rust": [work / "rs"], "blood": [work / "bvr", "--only"]}
    p = subprocess.run([*commands[lang], row], text=True, capture_output=True, timeout=90)
    fields = p.stdout.split()
    if (p.returncode or len(fields) != (8 if lang == "blood" else 4) or
            fields[:3] != ["ROW", row, expected] or int(fields[3]) <= 0):
        raise ValueError(f"{row} {lang} failed (exit {p.returncode}): {p.stdout} {p.stderr}")
    return int(fields[3])


def measure(work, golden, rounds):
    cases = {}
    for i, (name, value) in enumerate(golden.items()):
        samples = []
        for j in range(rounds):
            order = ORDERS[(i + j) % len(ORDERS)]
            times = {lang: run_one(work, lang, name, value) for lang in order}
            samples.append({"order": order, "wall_ns": times})
        medians = {k: statistics.median(s["wall_ns"][k] for s in samples) for k in LANGS}
        print(f"{i+1:>2} {name:23}" + "".join(f"{n / 1e6:11.4f}" for n in medians.values()), flush=True)
        cases[name] = {"checksum": value, "samples": samples, "median_ns": medians}
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="write a new report")
    parser.add_argument("--quick", action="store_true", help="one set of five samples per worker instead of six")
    args = parser.parse_args()
    if args.json and args.json.exists():
        parser.error("Use a fresh output path")
    golden = setup()
    scratch = ROOT / ".build"
    scratch.mkdir(exist_ok=True)
    rounds = 1 if args.quick else len(ORDERS)
    with tempfile.TemporaryDirectory(prefix="bvr41-", dir=scratch) as name:
        work = Path(name)
        env = build(work)
        print("Row medians in wall ms, excluding fixture generation and startup", flush=True)
        print(f"   {'Workload':23}      Vela      Blood       Rust", flush=True)
        cases = measure(work, golden, rounds)
    print(f"All {len(cases)} rows passed for all three languages. Wall times are descriptive.")
    if args.json:
        report = {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  "upstream_commit": REV, "environment": env, "orders_per_row": rounds,
                  "samples_per_process": 5, "metric": "median of per-process median elapsed ns",
                  "strict_pass": None, "cases": cases}
        with args.json.open("x") as f:
            json.dump(report, f, indent=2)
            f.write("\n")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"BVR failed: {error}")
