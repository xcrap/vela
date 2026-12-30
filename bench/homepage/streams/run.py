"""Verify all full stream traversals. Enable serial wall measurements explicitly."""
import argparse
import json
import math
import os
from pathlib import Path
import platform
import shlex
import statistics
import struct
import subprocess
import time

from build import BENCH, DATA, HERE, PINS, ROOT, SIMD, dependencies, digest

ROWS = {"gsoc-2018.json": 20, "canada.json": 20, "citm_catalog.json": 30}
DRIVERS = {
    "vela": ["vela-json"],
    "blood": ["blood-json", "pull"],
    "rust": ["rust-json"],
    "simdjson": ["simdjson-bench", "ondemand-reuse"],
}
NAMES = "objs arrs keys strs nums trues falses nulls key_bytes str_bytes key_hash str_hash num_bits_sum".split()
MASK = (1 << 64) - 1


class Object(list):
    """Preserve duplicate JSON keys in the oracle."""


def expected(raw, passes):
    counts = [0] * len(NAMES)

    def string(value, index):
        h = 14695981039346656037
        data = value.encode("utf-8")
        for byte in data:
            h = ((h ^ byte) * 1099511628211) & MASK
        counts[index] += 1
        counts[index + 6] += len(data)
        counts[index + 8] += h

    def visit(value):
        if isinstance(value, Object):
            counts[0] += 1
            for key, val in value:
                string(key, 2)
                visit(val)
        elif isinstance(value, list):
            counts[1] += 1
            for val in value:
                visit(val)
        elif isinstance(value, str):
            string(value, 3)
        elif value is True:
            counts[5] += 1
        elif value is False:
            counts[6] += 1
        elif value is None:
            counts[7] += 1
        else:
            if not math.isfinite(value):
                raise ValueError("nonfinite JSON number")
            counts[4] += 1
            counts[12] += int.from_bytes(struct.pack(">d", value), "big")

    visit(json.loads(raw.decode("utf-8"), object_pairs_hook=Object, parse_int=float))
    parts = [f"iters={passes}"]
    for i, (name, count) in enumerate(zip(NAMES, counts)):
        n = count * passes & MASK
        parts.append(f"{name}={n}" if i < 10 else f"{name}={n:016x}")
    return (" ".join(parts) + "\n").encode()


def orders(labels, rounds):
    # A balanced Latin square. Over four trials each implementation comes
    # first once and follows every other implementation exactly once.
    row = (0, 1, 3, 2) if len(labels) == 4 else (0, 1)
    if len(labels) != len(row) or rounds <= 0 or rounds % len(row):
        raise ValueError("use complete order cycles")
    return [[labels[(i + r) % len(row)] for i in row] for r in range(rounds)]


def execute(command, expected_output, timed):
    if timed:
        start = time.perf_counter_ns()
    run = subprocess.run(command, capture_output=True, timeout=120)
    elapsed = time.perf_counter_ns() - start if timed else None
    if run.returncode or run.stdout != expected_output:
        raise ValueError(f"{command[0]} failed with {run.returncode}, stdout {run.stdout[:400]!r}, "
                         f"stderr {run.stderr[-400:]!r}, expected {expected_output!r}")
    return elapsed


def version(*cmd):
    return subprocess.check_output(cmd, text=True, cwd=ROOT).splitlines()[0]


def check(out, drivers, rounds=0):
    dependencies(out)
    info = {
        "platform": platform.platform(),
        "revision": version("git", "rev-parse", "HEAD"),
        "benchmark": BENCH,
        "simdjson_data": DATA,
        "simdjson": SIMD,
        "tools": {
            "vela": version("./vela", "--version"),
            "rust": version("rustc", "-V"),
            "blood": version("blood", "--version"),
            "cxx": version(*shlex.split(os.environ.get("CXX", "clang++")), "--version"),
            "simdjson": version(out / "simdjson-bench", "info"),
        },
        "inputs_sha256": {name: pin for name, (_, pin) in PINS.items()},
        "source_sha256": {f: digest(HERE / f) for f in ("stream.vel", "stream.rs", "Cargo.toml", "Cargo.lock")},
        "binaries_sha256": {key: digest(out / cmd[0]) for key, cmd in drivers.items()},
        "commands": drivers, "rounds": rounds, "rows": {},
    }
    prepared = {}
    for filename, passes in ROWS.items():
        data = out / filename
        want = expected(data.read_bytes(), passes)
        cmds = {lang: [out / cmd[0], *cmd[1:], data, str(passes)] for lang, cmd in drivers.items()}
        for command in cmds.values():
            execute(command, want, False)
        print(filename, "checked", *cmds, flush=True)
        prepared[filename] = (cmds, want)
        info["rows"][filename] = {"passes": passes, "bytes": data.stat().st_size,
                                  "stdout": want.decode("ascii")}

    if rounds:
        info["clock"] = "elapsed nanoseconds, process start through exit including file read and stdout"
        info["order"] = orders(list(drivers), rounds)
        for filename, (cmds, want) in prepared.items():
            samples = {lang: [] for lang in cmds}
            for order in info["order"]:
                for lang in order:
                    samples[lang].append(execute(cmds[lang], want, True))
            medians = {k: statistics.median(v) for k, v in samples.items()}
            info["rows"][filename].update(ns=samples, median_ns=medians)
            print(filename, "median ms", {k: ns / 1e6 for k, ns in medians.items()}, flush=True)
    return info


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    ap.add_argument("--wall", type=Path)
    ap.add_argument("--repeat", type=int, default=12)
    ap.add_argument("--compare", action="store_true", help="compare baseline and current Vela builds only")
    args = ap.parse_args()
    if args.wall and (args.wall.exists() or args.repeat <= 0):
        ap.error("use a fresh report path and positive trial count")
    commands = {"before": ["baseline"], "after": DRIVERS["vela"]} if args.compare else DRIVERS
    result = check(args.out.resolve(), commands, args.repeat if args.wall else 0)
    if args.wall:
        with args.wall.open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
