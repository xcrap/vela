#!/usr/bin/env python3
"""Compare Vela with and without --with-gpu against Rust, Blood and Metal.

Three measurements, each from its own processes and never combined:

cold      a whole process with one repetition, once with no compiled shader in
          the macOS cache and once directly after that with the cache filled
warm      repetitions in one process after the first one, as elapsed time and
          separately as the device time of the command buffers
complete  a whole process with one repetition: start, inputs, copies, work and
          output, with the shader cache filled

This report is separate from bench/run.py and its strict CPU gate.
"""
import argparse
import datetime
import fcntl
import json
import math
import os
from pathlib import Path
import random
import statistics
import sys
import tempfile
import threading
import time

import build
from protocol import Rejected, launch

LOCK = "/tmp/vela-benchmark.lock"
DOMAINS = ("matrix", "image", "particles")
# Hand-written Metal shows what any device version of the workload can gain.
SUBJECTS = ("vela-gpu", "vela-auto", "metal")
MARGIN = 0.03
ALPHA = 0.05
SEED = 27


class Busy(RuntimeError):
    """Another benchmark kept the lock for too long."""


class Turn:
    """The machine-wide benchmark lock, entered once per round.

    Waiting for a turn can take minutes on a shared Mac, so consecutive rounds
    share one. After BUDGET seconds the next benchmark gets its chance. Never
    build or test while holding it. `close` ends the turn early.
    """

    BUDGET = 20

    def __init__(self, path=LOCK, timeout=1800, held=None):
        self.path, self.timeout, self.held = path, timeout, held
        self.lock = None

    def wait(self, lock, result):
        # Waiting in the kernel keeps our place in the queue. Polling would
        # lose every time against programs that do.
        fcntl.flock(lock, fcntl.LOCK_EX)
        with result["guard"]:
            if result["abandoned"]:
                lock.close()
            else:
                result["mine"] = True

    def __enter__(self):
        if self.lock:
            return self
        lock = open(self.path, "a")
        result = {"guard": threading.Lock(), "abandoned": False, "mine": False}
        waiter = threading.Thread(target=self.wait, args=(lock, result), daemon=True)
        waiter.start()
        waiter.join(self.timeout)
        with result["guard"]:
            if not result["mine"]:
                result["abandoned"] = True
                raise Busy(f"{self.path} is held by another benchmark")
        self.lock, self.begun = lock, time.monotonic()
        return self

    def __exit__(self, kind, *_):
        if kind or time.monotonic() - self.begun > self.BUDGET:
            self.close()

    def close(self):
        if self.lock:
            self.lock.close()
            self.lock = None
            if self.held is not None:
                self.held.append(time.monotonic() - self.begun)


def compare(ours, theirs):
    """Pair the rounds. A verdict needs a 3% median gap and a sign test."""
    faster = sum(a < b for a, b in zip(ours, theirs))
    slower = sum(a > b for a, b in zip(ours, theirs))
    n = faster + slower
    tail = sum(math.comb(n, k) for k in range(min(faster, slower) + 1))
    p = min(1.0, 2 * tail / 2 ** n)
    ratio = statistics.median(ours) / statistics.median(theirs)
    verdict = "inconclusive"
    if p <= ALPHA and faster > slower and ratio <= 1 - MARGIN:
        verdict = "win"
    elif p <= ALPHA and slower > faster and ratio >= 1 + MARGIN:
        verdict = "loss"
    return {"verdict": verdict, "time_over_rival": ratio, "faster": faster, "slower": slower, "p": p}


def crossover(verdicts):
    """The first size that wins together with every larger measured size."""
    first = None
    for size, verdict in sorted(verdicts.items(), reverse=True):
        if verdict != "win":
            break
        first = size
    return first


def checked(program, workload, size, reps, expected):
    result = launch(program, workload, size, reps)
    if result["checksum"] != expected:
        raise Rejected(f"{program.name} returned checksum {result['checksum']}, expected {expected}")
    return result


def reference(programs, workload, size):
    """Run every program once, untimed. All of them must agree.

    Return the checksum and what each device program ran on the device.
    """
    runs = {p.name: launch(p, workload, size, 1) for p in programs}
    sums = {name: result["checksum"] for name, result in runs.items()}
    if len(set(sums.values())) != 1:
        raise Rejected("checksums differ: " + ", ".join(f"{k} {v}" for k, v in sums.items()))
    places = {p.name: runs[p.name]["samples"][0]["places"] for p in programs if p.evidence in build.KERNELS}
    return next(iter(sums.values())), places


def rounds(programs, workload, size, reps, count, expected, turn, rng):
    """Run every program once per round in a random order. Return raw runs."""
    runs = []
    for number in range(count):
        order = rng.sample(programs, len(programs))
        with turn:
            for position, program in enumerate(order):
                load = os.getloadavg()[0]
                result = checked(program, workload, size, reps, expected)
                runs.append({"program": program.name, "round": number, "position": position,
                             "load": load, **result})
    turn.close()
    return runs


def cold_starts(programs, workload, size, count, expected, turn, rng, work):
    """Start fresh copies of each device program with unseen kernel names."""
    runs = []
    devices = [p for p in programs if p.evidence in build.KERNELS]
    for number in range(count):
        copies = []
        for program in rng.sample(devices, len(devices)):
            path = build.salted(program.command[0], work / f"cold-{program.name}-{number}",
                                build.KERNELS[program.evidence])
            fresh = type(program)(program.name, [path, *program.command[1:]], program.evidence,
                                  program.env, program.extra)
            # The system inspects a new executable on its first launch. Do that
            # with an unknown workload, which has to fail before any dispatch.
            try:
                launch(fresh, "no-such-workload", size, 1)
            except Rejected:
                copies.append(fresh)
            else:
                raise Rejected(f"{program.name} accepted an unknown workload")
        with turn:
            for position, fresh in enumerate(copies):
                for cache in ("cleared", "filled"):
                    load = os.getloadavg()[0]
                    result = checked(fresh, workload, size, 1, expected)
                    runs.append({"program": fresh.name, "round": number, "position": position,
                                 "cache": cache, "load": load, **result})
        # Preparing the next copies is not a measurement.
        turn.close()
        for fresh in copies:
            Path(fresh.command[0]).unlink()
    return runs


def by_program(runs, value):
    found = {}
    for run in sorted(runs, key=lambda r: r["round"]):
        found.setdefault(run["program"], []).append(value(run))
    return found


def rivals(ours, names):
    """The programs to compare with. The automatic mode is a choice between
    the CPU and the device, so only the CPU programs are of interest there."""
    skipped = ("vela-gpu", "vela-auto") + (("metal",) if ours == "vela-auto" else ())
    return [name for name in names if name != ours and not name.startswith(skipped)]


def process_time(run):
    return run["process_ns"]


def warm_time(run):
    return statistics.median(s["wall_ns"] for s in run["samples"][1:])


def device_times(runs):
    """Device time of the warm repetitions that ran there, and how many did."""
    found = {}
    for run in runs:
        for sample in run["samples"][1:]:
            found.setdefault(run["program"], []).append(sample["gpu_ns"])
    return {name: {"median_ns": statistics.median(t for t in times if t),
                   "on_device": sum(t > 0 for t in times), "repetitions": len(times)}
            for name, times in found.items() if any(times)}


def summarize(runs, value):
    times = by_program(runs, value)
    versus = {ours: {name: compare(times[ours], times[name]) for name in rivals(ours, times)}
              for ours in SUBJECTS if ours in times}
    return {"median_ns": {name: statistics.median(v) for name, v in times.items()},
            "range_ns": {name: [min(v), max(v)] for name, v in times.items()}, "versus": versus}


def measure(programs, workload, sizes, options, work, turn):
    """Measure one workload. A rejected size never reaches a comparison."""
    rng = random.Random(f"{SEED} {workload}")
    rows, rejected, cold = [], [], None
    for size in sizes:
        row = {"size": size}
        try:
            expected, row["places"] = reference(programs, workload, size)
            row["checksum"] = expected
            if not options.check:
                if cold is None and options.cold:
                    starts = cold_starts(programs, workload, size, options.cold, expected, turn, rng, work)
                    cold = {"size": size, "runs": starts, "median_ns": {
                        cache: {name: statistics.median(v) for name, v in by_program(
                            [r for r in starts if r["cache"] == cache], process_time).items()}
                        for cache in ("cleared", "filled")}}
                row["complete_runs"] = rounds(programs, workload, size, 1, options.rounds,
                                              expected, turn, rng)
                row["warm_runs"] = rounds(programs, workload, size, options.reps, options.rounds,
                                          expected, turn, rng)
                row["complete"] = summarize(row["complete_runs"], process_time)
                row["warm"] = summarize(row["warm_runs"], warm_time)
                row["device"] = device_times(row["warm_runs"])
        except Rejected as error:
            rejected.append({"size": size, "reason": str(error)})
            continue
        rows.append(row)
    crossings = {}
    if not options.check:
        # A rejected size leaves a gap, so nothing above it may count alone.
        gaps = {r["size"]: "rejected" for r in rejected}
        for kind in ("warm", "complete"):
            for ours in SUBJECTS:
                names = {n for row in rows for n in row[kind]["versus"].get(ours, {})}
                crossings.setdefault(kind, {})[ours] = {
                    name: crossover({**gaps, **{row["size"]: row[kind]["versus"][ours][name]["verdict"]
                                                for row in rows}}) for name in sorted(names)}
    return {"workload": workload, "rows": rows, "rejected": rejected, "cold": cold, "first_win": crossings}


def milliseconds(value):
    return f"{value / 1e6:.3f}"


MARKS = {"win": "W", "loss": "L", "inconclusive": "="}


def table(result, kind, ours, out):
    rows = [row for row in result["rows"] if ours in row[kind]["versus"]]
    if not rows:
        return
    names = rivals(ours, rows[0][kind]["median_ns"])
    width = max(12, *(len(n) + 3 for n in names)) if names else 12
    print("      size" + f"{ours:>{width}}" + "".join(f"{n:>{width}}" for n in names), file=out)
    for row in rows:
        median, versus = row[kind]["median_ns"], row[kind]["versus"][ours]
        cells = [milliseconds(median[n]) + " " + MARKS[versus[n]["verdict"]] for n in names]
        print(f"{row['size']:>10}" + f"{milliseconds(median[ours]):>{width}}" +
              "".join(f"{c:>{width}}" for c in cells), file=out)
    largest = rows[-1]["size"]
    words = []
    for name in names:
        first = result["first_win"][kind][ours][name]
        # One size at the end of the list is not yet a trend.
        words.append(f"{name} " + ("never" if first is None else f"only at {first}" if first == largest
                                   else f"from {first} on"))
    print(f"  {ours} consistently beats: " + ", ".join(words), file=out)


def show(domain, result, out=None):
    title = f"{domain}/{result['workload']}"
    for entry in result["rejected"]:
        print(f"{title} size {entry['size']} REJECTED: {entry['reason']}", file=out)
    if result["rows"]:
        last = result["rows"][-1]
        for name, places in last["places"].items():
            print(f"{title} size {last['size']}, {name} ran on the device: " +
                  ", ".join(f"{place} ({count}x)" for place, count in places.items()), file=out)
    if not any("warm" in row for row in result["rows"]):
        print(f"{title}: {len(result['rows'])} sizes give the same checksum in every program", file=out)
        return
    if result["cold"]:
        cold = result["cold"]
        print(f"{title} cold start, whole process at size {cold['size']}, ms", file=out)
        for name, cleared in cold["median_ns"]["cleared"].items():
            filled = cold["median_ns"]["filled"][name]
            print(f"  {name}: {milliseconds(cleared)} without and {milliseconds(filled)} "
                  "with a cached shader", file=out)
    for kind, text in (("complete", "whole process with one repetition, ms"),
                       ("warm", "one warm repetition in a running process, ms")):
        for ours in SUBJECTS:
            if any(ours in row[kind]["versus"] for row in result["rows"]):
                print(f"{title} {text} (W and L: {ours} wins or loses, =: inconclusive)", file=out)
                table(result, kind, ours, out)
    print(f"{title} device time per warm repetition, ms", file=out)
    for row in result["rows"]:
        print(f"{row['size']:>10}  " + "  ".join(
            f"{name} {milliseconds(v['median_ns'])}" +
            ("" if v["on_device"] == v["repetitions"] else f" ({v['on_device']} of {v['repetitions']} on the device)")
            for name, v in row["device"].items()), file=out)


def options_from(arguments):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--domain", action="append", choices=DOMAINS)
    parser.add_argument("--workload", action="append", help="measure only this workload")
    parser.add_argument("--size", action="append", type=int, help="replace the listed sizes")
    parser.add_argument("--rounds", type=int, default=9)
    parser.add_argument("--reps", type=int, help="replace the listed repetitions of a warm process")
    parser.add_argument("--cold", type=int, default=5, help="cold starts per device program")
    parser.add_argument("--check", action="store_true", help="build and compare checksums without timing")
    parser.add_argument("--json", type=Path, help="a new file for the report with every sample")
    options = parser.parse_args(arguments)
    # Six wins in six rounds is the smallest run that can pass the sign test.
    # Nine rounds allow one exception.
    if options.rounds < 6 or options.cold < 0 or (options.reps is not None and options.reps < 2):
        parser.error("use at least 6 rounds, 2 repetitions and no negative cold count")
    if options.json and options.json.exists():
        parser.error(f"{options.json} exists, use a fresh path")
    return options


def main(arguments=None):
    options = options_from(arguments)
    report = {"kind": "vela-gpu-comparison", "format": 1,
              "started": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
              "machine": build.machine(), "toolchains": build.toolchains(), "revision": build.revision(),
              "rounds": options.rounds, "cold_starts": options.cold, "margin": MARGIN, "alpha": ALPHA,
              "load_before": os.getloadavg(), "domains": {}}
    failed, held, listed = False, [], options.reps
    with tempfile.TemporaryDirectory(prefix="vela-gpu-bench-") as folder:
        for domain in options.domain or DOMAINS:
            work = Path(folder) / domain
            work.mkdir()
            listing = build.HERE / domain / "workloads.json"
            if not listing.exists():
                print(f"{domain}: no workloads.json yet, skipped")
                report["domains"][domain] = {"skipped": "no workloads.json"}
                continue
            programs, missing, hashes = build.programs(domain, work, os.cpu_count())
            for name, reason in missing.items():
                print(f"{domain}: {name} is missing, {reason}")
            entry = report["domains"][domain] = {"missing": missing, "sha256": hashes, "workloads": []}
            failed = failed or any(reason != "no source yet" for reason in missing.values())
            for name, plan in json.loads(listing.read_text()).items():
                if options.workload and name not in options.workload or not programs:
                    continue
                options.reps = listed or plan["reps"]
                result = measure([*programs, *build.variants(programs, plan)], name, sorted(options.size or plan["sizes"]),
                                 options, work, Turn(LOCK, held=held))
                result.update(about=plan["about"], reps=options.reps)
                entry["workloads"].append(result)
                failed = failed or bool(result["rejected"])
                show(domain, result)
    report.update(load_after=os.getloadavg(), lock_periods=len(held), longest_lock_s=max(held, default=0))
    if options.json:
        options.json.parent.mkdir(parents=True, exist_ok=True)
        options.json.write_text(json.dumps(report, indent=1) + "\n")
    if held:
        print(f"load average {report['load_before'][0]:.1f} before and {report['load_after'][0]:.1f} after, "
              f"lock held {len(held)} times for at most {max(held):.1f} s")
    return 1 if failed else 0


if __name__ == "__main__":
    # A run takes minutes. Show each result as soon as it exists.
    sys.stdout.reconfigure(line_buffering=True)
    sys.exit(main())
