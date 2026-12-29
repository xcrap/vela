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
if __package__:
    from .build import ROOT, REV, build, build_vela, setup
else:
    from build import ROOT, REV, build, build_vela, setup

LANGS = ("vela", "blood", "rust")
ORDERS = list(permutations(LANGS))


def run_one(work, lang, row, expected, *, check=False):
    commands = {"vela": [work / "vx"], "rust": [work / "rs"], "blood": [work / "bvr", "--only"]}
    # The unmodified Blood worker always takes five samples. In check mode
    # discard its clock and require the other workers to use no clocks.
    untimed = check and lang != "blood"
    env = dict(os.environ, BVR_CHECK="1") if untimed else None
    p = subprocess.run([*commands[lang], row], text=True, capture_output=True, timeout=90, env=env)
    fields = p.stdout.split()
    if (p.returncode or len(fields) != (8 if lang == "blood" else 4) or
            fields[:3] != ["ROW", row, expected] or
            (fields[3] != "0" if untimed else int(fields[3]) <= 0)):
        raise ValueError(f"{row} {lang} failed (exit {p.returncode}): {p.stdout} {p.stderr}")
    return None if check else int(fields[3])


def verify(work, golden, langs):
    failed = []
    for row, expected in golden.items():
        for lang in langs:
            try:
                run_one(work, lang, row, expected, check=True)
            except (ValueError, subprocess.TimeoutExpired) as error:
                failed.append(f"{row}/{lang}")
                print(error, file=sys.stderr, flush=True)
    if failed:
        raise ValueError("checksum checks failed for " + ", ".join(failed))
    print(f"All {len(golden)} pinned checksums matched for {', '.join(langs)}.")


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
    parser.add_argument("--check", action="store_true", help="validate all checksums without a timing report")
    parser.add_argument("--vela-only", action="store_true", help="check the Vela worker alone")
    args = parser.parse_args()
    if args.check and (args.quick or args.json):
        parser.error("--check cannot be combined with --quick or --json")
    if args.vela_only and not args.check:
        parser.error("--vela-only requires --check")
    if args.json and args.json.exists():
        parser.error("Use a fresh output path")
    golden = setup()
    scratch = ROOT / ".build"
    scratch.mkdir(exist_ok=True)
    rounds = 1 if args.quick else len(ORDERS)
    with tempfile.TemporaryDirectory(prefix="bvr41-", dir=scratch) as name:
        work = Path(name)
        if args.vela_only:
            build_vela(work)
            return verify(work, golden, ("vela",))
        env = build(work)
        if args.check:
            return verify(work, golden, LANGS)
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
