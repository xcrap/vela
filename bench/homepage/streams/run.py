"""Verify all full stream traversals. Enable serial wall measurements explicitly.

On Apple Silicon a measured run also records CPU time, cycles and instructions
of every process. It holds the machine-wide benchmark lock for batches of
complete turns of about eight seconds. Linux reports keep elapsed times only.
"""
import argparse
import json
import math
import os
from pathlib import Path
import platform
import shlex
import shutil
import statistics
import struct
import subprocess
import sys
import time

from build import (APPLE, BENCH, DATA, FLAGS, HERE, PINS, ROOT, SIMD, compiler, dependencies, digest, search_path,
                   vela_program)
import corpora

sys.path.append(str(ROOT / "bench"))
import counters
import lock

ROWS = {"gsoc-2018.json": 20, "canada.json": 20, "citm_catalog.json": 30}
DRIVERS = {
    "vela": ["vela-json"],
    "blood": ["blood-json", "pull"],
    "rust": ["rust-json"],
    "simdjson": ["simdjson-bench", "ondemand-reuse"],
}
NAMES = "objs arrs keys strs nums trues falses nulls key_bytes str_bytes key_hash str_hash num_bits_sum".split()
MASK = (1 << 64) - 1
# Files above the input limit of Vela's readFile on Linux. A program may refuse
# these for their size, and the report says so. Every other refusal fails the run.
LARGE = {name for name, (limit, _, _) in corpora.MIXED.items() if limit is None}


class Object(list):
    """Preserve duplicate JSON keys in the oracle."""


def expected(raw, passes, hashing=True):
    counts = [0] * len(NAMES)

    def string(value, index):
        h = 14695981039346656037
        data = value.encode("utf-8")
        for byte in data if hashing else ():
            h = ((h ^ byte) * 1099511628211) & MASK
        counts[index] += 1
        counts[index + 6] += len(data)
        counts[index + 8] += h if hashing else 0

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
    # first once and follows every other implementation exactly once. An odd
    # number of labels needs the mirrored square as well.
    n = len(labels)
    row = [(i + 1) // 2 if i % 2 else (n - i // 2) % n for i in range(n)]
    cycle = [[labels[(i + r) % n] for i in row] for r in range(n)]
    if n % 2:
        cycle += [turn[::-1] for turn in cycle]
    if n < 2 or rounds <= 0 or rounds % len(cycle):
        raise ValueError("use complete order cycles")
    return [list(turn) for _ in range(rounds // len(cycle)) for turn in cycle]


def schedule(labels, turns):
    """Return one order of the programs for each turn.

    Take the rows of a Latin square in turn, evenly spaced if there are more
    rows than turns. With as many turns as rows, every program runs equally
    often in every place.
    """
    square = orders(labels, len(labels) * (1 + len(labels) % 2))
    step = max(1, len(square) / turns)
    return [square[int(turn * step) % len(square)] for turn in range(turns)]


def execute(command, expected_output, timed):
    if timed and APPLE:
        status, stdout, stderr, elapsed = counters.measure(command)
    else:
        if timed:
            start = time.perf_counter_ns()
        run = subprocess.run(command, capture_output=True, timeout=120)
        elapsed = time.perf_counter_ns() - start if timed else None
        status, stdout, stderr = run.returncode, run.stdout, run.stderr
    if status or stdout != expected_output:
        raise ValueError(f"{command[0]} failed with {status}, stdout {stdout[:400]!r}, "
                         f"stderr {stderr[-400:]!r}, expected {expected_output!r}")
    return elapsed


def refusal(command):
    """Return the message of a program that cannot load a file of this size."""
    run = subprocess.run(command, capture_output=True, timeout=120)
    message = run.stderr.decode("utf-8", "replace").strip()
    # Keep only the reason, the message starts with a local path.
    return message.rpartition(": ")[2] if run.returncode and "File too large" in message else None


def version(*cmd):
    if APPLE:
        cmd = (shutil.which(str(cmd[0]), path=search_path()) or cmd[0], *cmd[1:])
    return subprocess.check_output(cmd, text=True, cwd=ROOT).splitlines()[0]


def machine():
    """Describe a Mac. None of these values identify the computer or its owner."""
    def value(name):
        return version("sysctl", "-n", name)

    return {"cpu": value("machdep.cpu.brand_string"), "memory_bytes": int(value("hw.memsize")),
            "performance_cores": int(value("hw.perflevel0.physicalcpu")),
            "efficiency_cores": int(value("hw.perflevel1.physicalcpu")),
            "macos": version("sw_vers", "-productVersion"), "build": version("sw_vers", "-buildVersion"),
            "flags": FLAGS, "cxx": compiler(),
            "linker": version("ld.lld", "--version"), "cargo": version("cargo", "-V")}


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def measure(commands, want, turns, keep):
    """Run complete turns under the lock and hand over all samples after each."""
    samples = {name: {key: [] for key in counters.KEYS} for name in commands}
    loads, starts = [], []
    for turn in lock.turns(turns):
        loads.append(os.getloadavg()[0])
        starts.append(now())
        for name in turn:
            if name in commands:
                for key, value in execute(commands[name], want, True).items():
                    samples[name][key].append(value)
        keep(samples, loads, starts)


def summary(samples, loads, starts):
    """Report medians for every counter and minima for the two that matter."""
    return {
        "ns": {k: v["wall_ns"] for k, v in samples.items()},
        "median_ns": {k: statistics.median(v["wall_ns"]) for k, v in samples.items()},
        "counters": samples,
        "median": {k: {key: statistics.median(n) for key, n in v.items()} for k, v in samples.items()},
        "minimum": {k: {key: min(v[key]) for key in ("cpu_ns", "cycles")} for k, v in samples.items()},
        "load_1m": loads,
        "started": starts,
    }


def sweep(report, cells, turns, save, whole=None):
    """Measure {file: {program: (command, expected output)}} into a report.

    All programs of one file run back to back under one lock, in an order that
    changes from turn to turn, so a busy machine slows them alike. The report,
    or the whole that it is a part of, is saved after every step from the
    second turn on and keeps each sample.
    """
    labels = list(next(iter(cells.values())))
    report["order"] = schedule(labels, turns)
    rows = report["rows"]
    samples = {file: {name: {key: [] for key in counters.KEYS} for name in labels} for file in cells}
    loads, starts = {file: [] for file in cells}, {file: [] for file in cells}
    for turn, file in lock.turns([(turn, file) for turn in range(turns) for file in cells]):
        loads[file].append(os.getloadavg()[0])
        starts[file].append(now())
        for name in report["order"][turn]:
            for key, value in execute(*cells[file][name], True).items():
                samples[file][name][key].append(value)
        if turn:
            # An interrupted run keeps its complete turns.
            for f in cells:
                rows[f].update(summary(samples[f], loads[f], starts[f]))
            if save:
                save.write_text(json.dumps(whole or report, indent=1) + "\n")
    for file in cells:
        show(file, rows[file])


def show(filename, row):
    print(f"{filename}, {row['passes']} passes, load {min(row['load_1m']):.0f} to {max(row['load_1m']):.0f}")
    for name, m in row["median"].items():
        low = row["minimum"][name]
        print(f"  {name:20} median {m['cpu_ns'] / 1e6:8.2f} ms CPU {m['wall_ns'] / 1e6:8.2f} ms wall "
              f"{m['cycles'] / 1e6:8.1f}M cycles {m['instructions'] / m['cycles']:5.2f} IPC   "
              f"lowest {low['cpu_ns'] / 1e6:8.2f} ms {low['cycles'] / 1e6:8.1f}M   "
              f"peak {m['peak_rss'] / 1e6:6.1f} MB", flush=True)


def describe(out, drivers, rounds, rows):
    """Record the sources, tools, binaries and machine of a report."""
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
            "cxx": version(*compiler(), "--version"),
            "simdjson": version(out / "simdjson-bench", "info"),
        },
        "inputs_sha256": {name: pin for name, (_, pin) in PINS.items()},
        "source_sha256": {f: digest(HERE / f) for f in ("stream.vel", "stream.rs", "Cargo.toml", "Cargo.lock")},
        "binaries_sha256": {key: digest(out / cmd[0]) for key, cmd in drivers.items()},
        "commands": drivers, "rounds": rounds, "priority": lock.priority(), "rows": {},
    }
    if APPLE:
        info["machine"] = machine()
        info["tools"]["assembler"] = version("/usr/bin/as", "--version")
        info["tools"]["rust_llvm"] = version("sh", "-c", "rustc -vV | grep LLVM")
        info["source_sha256"][vela_program()] = digest(HERE / vela_program())
    info["inputs_sha256"].update({name: digest(out / name) for name in rows})
    return info


def check(out, drivers, rounds=0, rows=None, hashing=True, save=None):
    """Check every program, then time them. Parse-only programs leave the hashes at zero.

    On a Mac the report is also saved after every turn, so an interrupted run
    keeps what it has measured.
    """
    dependencies(out)
    rows = rows or ROWS
    info = describe(out, drivers, rounds, rows)
    prepared = {}
    for filename, passes in rows.items():
        data = out / filename
        want = expected(data.read_bytes(), passes, hashing)
        cmds = {lang: [out / cmd[0], *cmd[1:], data, str(passes)] for lang, cmd in drivers.items()}
        refused = {lang: reason for lang in cmds if (reason := refusal(cmds[lang]))} if filename in LARGE else {}
        for lang in refused:
            del cmds[lang]
        for command in cmds.values():
            execute(command, want, False)
        print(filename, "checked", *cmds, flush=True)
        prepared[filename] = (cmds, want)
        info["rows"][filename] = {"passes": passes, "bytes": data.stat().st_size,
                                  "stdout": want.decode("ascii")}
        if refused:
            print(filename, "not supported by", *refused, flush=True)
            info["rows"][filename]["unsupported"] = refused

    if rounds:
        info["clock"] = "elapsed nanoseconds, process start through exit including file read and stdout"
        info["order"] = orders(list(drivers), rounds)
        if APPLE:
            info["counters"] = ("user and system CPU nanoseconds, cycles and instructions of the whole process from "
                                "proc_pid_rusage, p_ for the share on performance cores, and peak resident bytes")
            info["load_at_start"] = os.getloadavg()
            for filename, (cmds, want) in prepared.items():
                def keep(*measured, row=info["rows"][filename]):
                    row.update(summary(*measured))
                    info["load_at_end"] = os.getloadavg()
                    if save:
                        save.write_text(json.dumps(info, indent=2) + "\n")

                measure(cmds, want, info["order"], keep)
                show(filename, info["rows"][filename])
            info["load_at_end"] = os.getloadavg()
            return info
        for filename, (cmds, want) in prepared.items():
            samples = {lang: [] for lang in cmds}
            for order in info["order"]:
                for lang in order:
                    # A size refusal is already recorded as unsupported.
                    # Retain the scheduled order of all other readers.
                    if lang in cmds:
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
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--numbers", action="store_true", help="use the four generated number documents")
    group.add_argument("--extended", action="store_true", help="use the additional documents and the large mixed stream")
    ap.add_argument("--fetch", action="store_true", help="download missing extended documents")
    args = ap.parse_args()
    if args.wall and (args.wall.exists() or args.repeat <= 0):
        ap.error("use a fresh report path and positive trial count")
    if args.wall:
        lock.refuse_held_back()
    commands = {"before": ["baseline"], "after": DRIVERS["vela"]} if args.compare else DRIVERS
    if args.wall and args.repeat % len(commands):
        ap.error(f"--repeat needs a multiple of {len(commands)}, so that every program runs equally often in every place")
    directory = args.out.resolve()
    files = {**corpora.extended(directory, args.fetch), **corpora.mixed(directory)} if args.extended else ROWS
    if args.numbers:
        files = corpora.numbers(directory)
    result = check(directory, commands, args.repeat if args.wall else 0, files, save=args.wall)
    if args.wall and not APPLE:
        with args.wall.open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
