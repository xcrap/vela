"""Diagnostic only. Existing native BVR executables and identical C provider objects."""
import argparse
import datetime
from hashlib import sha256
import json
import os
from pathlib import Path
import random
import re
from statistics import median
import subprocess as sp
import sys
import tempfile
import time

NAME = "blake3_16mb"
OFFSETS = [0, 8, 16, 64, 128]
SEED = 13061
HERE = Path(__file__).resolve().parent


def read(*cmd):
    return sp.check_output(cmd, text=True).strip()


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def compile_control(pilot, out, build):
    crates = json.loads(read("cargo", "metadata", "--locked", "--offline",
                             "--format-version", "1", "--manifest-path", build.MANIFEST))
    crate = next(p for p in crates["packages"] if p["name"] == "blake3")
    headers = Path(crate["manifest_path"]).parent / "c"
    objects = sorted(pilot.glob("blake3*.o"))
    expected = {"blake3" + suffix + ".o" for suffix in ("", "_dispatch", "_neon", "_portable")}
    if {p.name for p in objects} != expected:
        raise ValueError("Expected the four BLAKE3 objects used in the full Vela build")
    src = HERE / "blake3_control.c"
    sp.run(["clang", *build.CPU, "-Wall", "-Wextra", "-Werror", "-I", headers,
            src, *objects, "-o", out], check=True)
    return dict(provider=crate["version"], flags=build.CPU,
                source_sha256={f.name: fingerprint(f) for f in (src, Path(__file__), headers / "blake3.h")},
                object_sha256={path.name: fingerprint(path) for path in objects})


def one(cmd, expected, offset, counters):
    # Independent launches avoid charging the Darwin time utility to the CPU measurement.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        argv = ["/usr/bin/time", "-lp", *cmd] if counters else cmd
        start = time.perf_counter_ns()
        with sp.Popen(argv, stdout=out, stderr=err) as child:
            _, status, usage = os.wait4(child.pid, 0)
            wall_ns = time.perf_counter_ns() - start
            child.returncode = os.waitstatus_to_exitcode(status)
        out.seek(0)
        err.seek(0)
        row = out.read().decode().split()
        trace = err.read().decode()
        if child.returncode:
            raise ValueError((row, trace))
    if offset is not None:
        if len(row) != 8 or row[:3] != ["CONTROL", str(offset), expected]:
            raise ValueError(row)
        values = [int(x) for x in row[3:]]
        sample = dict(wall_ns=values, median_ns=median(values))
        if min(values) <= 0:
            raise ValueError(row)
    else:
        if len(row) != (8 if "--only" in cmd else 4) or row[:3] != ["ROW", NAME, expected] or int(row[3]) <= 0:
            raise ValueError(row)
        sample = dict(median_ns=int(row[3]))
    if counters:
        for field, key in [("instructions retired", "instructions"), ("cycles elapsed", "cycles")]:
            match = re.search(r"^\s*(\d+)\s+" + field + r"\s*$", trace, re.M)
            sample[key] = int(match.group(1)) if match else None
    else:
        sample.update(process_user_ns=round(usage.ru_utime * 1e9), process_system_ns=round(usage.ru_stime * 1e9),
                      process_cpu_ns=round((usage.ru_utime + usage.ru_stime) * 1e9), process_wall_ns=wall_ns)
    return sample


def run(pilot, exe, expected):
    commands = {"vela": [pilot / "vx", NAME], "rust": [pilot / "rs", NAME],
                "blood": [pilot / "bvr", "--only", NAME]}
    offsets = {f"c{offset}": offset for offset in OFFSETS}
    commands.update({key: [exe, str(offset)] for key, offset in offsets.items()})
    rng = random.Random(SEED)
    groups = []
    # Two independent shuffled Latin squares. Each condition occupies each slot twice.
    for _ in range(2):
        names = rng.sample(list(commands), len(commands))
        for i in rng.sample(range(len(commands)), len(commands)):
            order = names[i:] + names[:i]
            phase_order = rng.sample(["clock", "counters"], 2)
            result = {}
            for phase in phase_order:
                result[phase] = {k: one(commands[k], expected, offsets.get(k), phase == "counters") for k in order}
            groups.append(dict(order=order, phases=phase_order, samples=result))
    summary = {}
    for key in commands:
        data = {}
        for field in ("median_ns", "process_cpu_ns", "process_wall_ns", "instructions", "cycles"):
            phase = "counters" if field in ("instructions", "cycles") else "clock"
            items = [g["samples"][phase][key][field] for g in groups]
            data[field] = median(items) if None not in items else None
        print(key, data, flush=True)
        summary[key] = data
    return dict(row=NAME, checksum=expected, seed=SEED, offsets=offsets,
                rounds_per_phase=len(groups), calls_per_process=5, medians=summary, rounds=groups)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", type=Path, default=Path("bench/upstream/full"))
    parser.add_argument("--pilot", type=Path, required=True)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    if args.json.exists():
        parser.error("Choose a fresh output file")
    sys.path.insert(0, str(args.suite.resolve()))
    import build
    expected = build.setup()[NAME]
    pilot = args.pilot.resolve()
    with tempfile.TemporaryDirectory() as work:
        exe = Path(work) / "control"
        env = compile_control(pilot, exe, build)
        files = [exe, *[pilot / k for k in ("vx", "rs", "bvr", "program.s")], *pilot.glob("blake3*.o")]
        hashes = {p.name: fingerprint(p) for p in files}
        env.update(pilot_sha256=hashes, os=read("sw_vers", "-productVersion"), page_size=os.sysconf("SC_PAGE_SIZE"),
                   cpu=read("sysctl", "-n", "machdep.cpu.brand_string"), clang=read("clang", "--version").splitlines()[0],
                   blood=read("blood", "--version"), rust=read("rustc", "--version"), upstream_commit=build.REV)
        result = run(pilot, exe, expected)
        if hashes != {p.name: fingerprint(p) for p in files}:
            raise RuntimeError("Pilot binaries changed during the experiment")
    result.update(environment=env, time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat())
    with args.json.open("x") as f:
        json.dump(result, f, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
