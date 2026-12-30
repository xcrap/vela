"""Measure prebuilt Vela compiler processes independently of generated programs."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import resource
from statistics import median
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
SEED = "vela-linux" if sys.platform == "linux" else "vela"
DRIVERS = {"seed": ROOT / ".build" / SEED, "stage1": ROOT / ".build/vela-bootstrap"}
SOURCES = ("examples/islands/main.vel", "packages/vela-web/example/main.vel",
           "bench/upstream/full/vela/main.vel")
ROUNDS = 40
ORDER_SEED = 616


def sha(data):
    return hashlib.sha256(data).hexdigest()


def child_cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round(1e9 * (usage.ru_utime + usage.ru_stime))


def invoke(driver, mode, source, output):
    args = [driver, mode, source]
    args.extend(["--json"] if mode == "check" else ["-o", output])
    if output.exists():
        output.unlink()
    cpu = child_cpu()
    start = time.perf_counter_ns()
    run = subprocess.run(args, cwd=ROOT, capture_output=True, check=True, timeout=30)
    elapsed = time.perf_counter_ns() - start
    cpu = child_cpu() - cpu
    data = output.read_bytes() if mode == "asm" else run.stdout
    if not data or run.stderr or cpu <= 0 or elapsed <= 0:
        raise ValueError(f"invalid {mode} result for {source}")
    return data, {"cpu_ns": cpu, "wall_ns": elapsed}


def measure(mode, source, output, rng):
    # Warm up both executables and establish the exact expected bytes.
    keys = list(DRIVERS)
    expected, _ = invoke(DRIVERS[keys[0]], mode, source, output)
    other, _ = invoke(DRIVERS[keys[1]], mode, source, output)
    if other != expected:
        raise ValueError(f"warmup disagreement on {source}")
    orders = [keys, keys[::-1]] * (ROUNDS // 2)
    rng.shuffle(orders)
    samples = []
    for order in orders:
        results = {}
        for name in order:
            data, results[name] = invoke(DRIVERS[name], mode, source, output)
            if data != expected:
                raise ValueError(f"{name} changed its output for {source}")
        samples.append({"order": order, "results": results})
    return {"mode": mode, "source": source, "output_sha256": sha(expected), "samples": samples}


def drivers():
    return {name: sha(path.read_bytes()) for name, path in DRIVERS.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--stage", choices=("1", "2"), default="1",
                        help="select the rebuilt driver (default 1)")
    parser.add_argument("--previous-stage", type=Path,
                        help="compare two prebuilt executables on these same sources")
    args = parser.parse_args()
    if args.json.exists() or not args.json.parent.is_dir():
        parser.error("choose a new report file in an existing directory")
    name = "stage" + args.stage
    if args.stage == "2":
        del DRIVERS["stage1"]
        DRIVERS[name] = ROOT / ".build/vela-stage2"
    if args.previous_stage:
        previous = args.previous_stage.resolve(strict=True)
        if previous.samefile(DRIVERS[name]):
            parser.error("choose a separate previous compiler executable")
        current = DRIVERS[name]
        DRIVERS.clear()
        DRIVERS.update({"previous": previous, name: current})
    else:
        subprocess.run([ROOT / "vela", "bootstrap"], cwd=ROOT, check=True,
                       env=dict(os.environ, VELA_DRIVER="reference"))
    hashes = drivers()
    rng = random.Random(ORDER_SEED)
    with tempfile.TemporaryDirectory() as work:
        cases = [measure(mode, source, Path(work) / "output.s", rng)
                 for source in SOURCES for mode in ("check", "asm")]
    if hashes != drivers():
        raise ValueError("compiler changed during the comparison")
    report = {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "platform": platform.platform(), "driver_sha256": hashes, "rounds": ROUNDS,
              "order_seed": ORDER_SEED, "cases": cases}
    with args.json.open("x") as f:
        json.dump(report, f, indent=2)
        f.write("\n")
    for case in cases:
        us = [median(row["results"][name]["cpu_ns"] for row in case["samples"]) / 1000
              for name in DRIVERS]
        print(f"{case['mode']} {case['source']} CPU {us[0]:.1f} to {us[1]:.1f} µs")


if __name__ == "__main__":
    main()
