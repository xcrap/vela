"""Measure checked process-per-job and pooled reactor runs in one Vela binary."""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import platform
import random
import statistics
import subprocess
import tempfile
import time

SOURCE = Path(__file__).with_name("pilot.vel").resolve()
VELA = SOURCE.parents[2] / "vela"
MODES = ("once", "pool")
PAIRS = 25
SEED = 44


def measure(binary, mode):
    start = time.monotonic_ns()
    run = subprocess.run([binary, mode], capture_output=True, check=True, timeout=15)
    wall_ns = time.monotonic_ns() - start
    if run.stderr or sorted(map(int, run.stdout.splitlines())) != list(range(128)):
        raise ValueError(f"{mode} did not complete each job exactly once")
    return wall_ns


def compare(binary):
    rng = random.Random(SEED)
    samples = []
    for _ in range(PAIRS):
        order = rng.sample(MODES, len(MODES))
        times = {mode: measure(binary, mode) for mode in order}
        samples.append({"order": order, "wall_ns": times})
    medians = {mode: statistics.median(s["wall_ns"][mode] for s in samples) for mode in MODES}
    faster = sum(s["wall_ns"]["pool"] < s["wall_ns"]["once"] for s in samples)
    return {
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "platform": platform.platform(),
        "vela": subprocess.check_output([VELA, "--version"], text=True).strip(),
        "source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "binary_sha256": hashlib.sha256(binary.read_bytes()).hexdigest(),
        "jobs": 128, "worker_limit": 4, "pairs": PAIRS, "seed": SEED,
        "clock": "monotonic_ns", "median_wall_ns": medians,
        "pool_faster_pairs": faster, "samples": samples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, required=True, help="new report file")
    args = parser.parse_args()
    if args.json.exists() or not args.json.parent.is_dir():
        parser.error("choose a new report file in an existing directory")
    with tempfile.TemporaryDirectory(prefix="vela-jobs-") as work:
        binary = Path(work) / "pilot"
        subprocess.run([VELA, "build", SOURCE, "-o", binary], check=True)
        report = compare(binary)
    with args.json.open("x") as output:
        json.dump(report, output, indent=2)
        output.write("\n")
    for mode, ns in report["median_wall_ns"].items():
        print(f"{mode} median {ns / 1e6:.3f} ms")
    print(f"Pool faster in {report['pool_faster_pairs']}/{PAIRS} pairs")


if __name__ == "__main__":
    main()
