#!/usr/bin/env python3
"""Compare Vela with and without --with-gpu against Rust, Blood and Metal.

Three measurements, each from its own processes and never combined:

cold      a whole process with one repetition, once with no compiled shader in
          the macOS cache and once directly after that with the cache filled
warm      repetitions in one process after the first one, as elapsed time and
          separately as the device time of the command buffers
complete  a whole process with one repetition: start, inputs, copies, work and
          output, with the shader cache filled

A full comparison takes long and other work shares the machine. --plan runs
every program once without the lock, estimates the time and splits the work
into parts. Each part is measured on its own with the same binaries and
report.py joins them.

    python3 -B bench/gpu/run.py --binaries .build/gpu --plan .build/plan.json
    python3 -B bench/gpu/run.py --binaries .build/gpu --parts .build/plan.json --json .build/parts
    python3 -B bench/gpu/report.py .build/parts/*.json

This report is separate from bench/run.py and its strict CPU gate.
"""
import argparse
import datetime
import json
import os
from pathlib import Path
import re
import sys
import tempfile

import build
import measure
import report
from protocol import Rejected

DOMAINS = ("matrix", "image", "particles")
START = 0.015  # seconds to find the device, which use no CPU time of the process


def listing(domain):
    return json.loads((build.HERE / domain / "workloads.json").read_text())


def units(options):
    """Everything to measure as (domain, workload, size)."""
    for domain in options.domain or DOMAINS:
        for name, plan in listing(domain).items():
            if not options.workload or name in options.workload:
                for size in options.size or sorted(plan["sizes"] + plan.get("large", [])):
                    yield domain, name, size


def blank(options, built):
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    return {"kind": "vela-gpu-comparison", "format": 2, "started": now, "machine": build.machine(),
            "toolchains": built["toolchains"], "revision": built["revision"], "rounds": options.rounds,
            "large_rounds": options.large_rounds, "cold_starts": options.cold, "load_before": os.getloadavg(),
            "domains": {}}


def collect(options, built, folder, chosen, work, turn=None):
    """Measure the chosen units. Without a turn run each program only once."""
    result = blank(options, built)
    for domain, name, size in chosen:
        plan = listing(domain)[name]
        kept = built["domains"][domain]
        programs = build.programs(folder / domain, kept["sha256"], os.cpu_count(), plan)
        entry = result["domains"].setdefault(domain, {**kept, "workloads": []})
        if not entry["workloads"] or entry["workloads"][-1]["workload"] != name:
            entry["workloads"].append({"workload": name, "about": plan["about"],
                                       "reps": options.reps or plan["reps"], "rows": []})
        if turn:
            row = measure.measure(programs, name, size, plan, options, turn, work)
        else:
            row = measure.check(programs, name, size, plan)
        entry["workloads"][-1]["rows"].append(row)
        print(f"{domain}/{name} at {size}: " + (f"REJECTED, {row['rejected']}" if "rejected" in row else
              "same checksum in " + ", ".join(sorted({r["program"] for r in row["complete"]}))))
    if turn:
        turn.close()
    held = turn.held if turn else []
    result.update(load_after=os.getloadavg(), lock_periods=len(held), lock_s=sum(held),
                  longest_lock_s=max(held, default=0))
    return result


def failed(result):
    return any(entry.get("missing") for entry in result["domains"].values()) or \
        any("rejected" in row for _, found in report.workloads(result) for row in found["rows"])


def unloaded(run):
    """Roughly the seconds this process takes on a free machine.

    The dry run does not hold the lock, so its elapsed time means nothing.
    CPU time and device time hardly depend on what else is running.
    """
    threads = int(re.match(r"(?:rust-)?(\d*)", run["program"])[1] or 1)
    device = sum(s["gpu_ns"] for s in run["samples"])
    return run["process_cpu_ns"] / threads / 1e9 + device / 1e9 + (START if device else 0)


def estimate(row, plan, size, options):
    """Seconds under the lock that measuring this size will take."""
    large = size in plan.get("large", [])
    count = options.large_rounds if large else options.rounds
    total = 0
    for run in row["complete"]:
        process = unloaded(run)
        sample = process * min(1, run["samples"][0]["wall_ns"] / run["process_ns"])
        total += count * process
        if not large:
            total += count * (process + ((options.reps or plan["reps"]) - 1) * sample)
        if options.cold and size == min(plan["sizes"]) and run["program"] in build.KERNELS:
            total += 2 * options.cold * process
    return total


def split(costs, limit):
    """Group units in order into parts below the limit. A long one is alone."""
    parts, total = [], limit
    for unit, seconds in costs:
        if total + seconds > limit:
            parts.append({"seconds": 0, "units": []})
            total = 0
        parts[-1]["units"].append(list(unit))
        parts[-1]["seconds"] = round(parts[-1]["seconds"] + seconds, 1)
        total += seconds
    return parts


def options_from(arguments):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--domain", action="append", choices=DOMAINS)
    parser.add_argument("--workload", action="append", help="measure only this workload")
    parser.add_argument("--size", action="append", type=int, help="replace the listed sizes")
    parser.add_argument("--rounds", type=int, default=9)
    parser.add_argument("--large-rounds", type=int, default=6, help="rounds of the sizes listed as large")
    parser.add_argument("--reps", type=int, help="replace the listed repetitions of a warm process")
    parser.add_argument("--cold", type=int, default=5, help="cold starts per device program")
    parser.add_argument("--binaries", type=Path, help="build here once and reuse the programs afterwards")
    parser.add_argument("--check", action="store_true", help="build and compare checksums without timing")
    parser.add_argument("--plan", type=Path, metavar="FILE", help="estimate the time and write the parts")
    parser.add_argument("--part-seconds", type=int, default=180, help="longest planned time under the lock")
    parser.add_argument("--parts", type=Path, metavar="FILE", help="measure the parts that have no report yet")
    parser.add_argument("--part", action="append", type=int, help="measure only this part, counted from 1")
    parser.add_argument("--json", type=Path, help="a new report file, or a folder with --parts")
    options = parser.parse_args(arguments)
    # Six wins in six rounds is the smallest run that can pass the sign test.
    # Nine rounds allow one exception.
    if min(options.rounds, options.large_rounds) < 6 or options.cold < 0 or \
            (options.reps is not None and options.reps < 2):
        parser.error("use at least 6 rounds, 2 repetitions and no negative cold count")
    if options.parts and not (options.binaries and options.json):
        parser.error("--parts needs --binaries and --json FOLDER")
    for target in (options.plan, None if options.parts else options.json):
        if target and target.exists():
            parser.error(f"{target} exists, use a fresh path")
    return options


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    # An interrupted run must not leave half a report that looks complete.
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(value, indent=1) + "\n")
    partial.rename(path)


def plan_parts(options, built, folder, work):
    found = collect(options, built, folder, units(options), work)
    costs = []
    for domain, entry in found["domains"].items():
        for result in entry["workloads"]:
            plan = listing(domain)[result["workload"]]
            costs += [((domain, result["workload"], row["size"]), estimate(row, plan, row["size"], options))
                      for row in result["rows"] if "rejected" not in row]
    parts = split(costs, options.part_seconds)
    write(options.plan, {"revision": built["revision"], "rounds": options.rounds, "cold": options.cold,
                         "large_rounds": options.large_rounds, "reps": options.reps, "parts": parts})
    for number, part in enumerate(parts, 1):
        print(f"part {number}: {part['seconds']:.0f} s, " + ", ".join(f"{d}/{w} at {s}" for d, w, s in part["units"]))
    total = sum(part["seconds"] for part in parts)
    print(f"{len(parts)} parts, about {total / 60:.0f} minutes under the lock, "
          f"longest {max((p['seconds'] for p in parts), default=0):.0f} s")
    return 1 if failed(found) else 0


def run_parts(options, built, folder, work):
    plan = json.loads(options.parts.read_text())
    if plan["revision"] != built["revision"]:
        raise Rejected("the plan belongs to other binaries")
    for name in ("rounds", "cold", "large_rounds", "reps"):
        setattr(options, name, plan[name])
    bad = False
    for number, part in enumerate(plan["parts"], 1):
        target = options.json / f"part-{number:02}.json"
        if target.exists() or (options.part and number not in options.part):
            continue
        turn = measure.Turn(measure.LOCK, held=[])
        found = collect(options, built, folder, [tuple(unit) for unit in part["units"]], work, turn)
        write(target, found)
        print(f"{target}: {found['lock_s']:.0f} s under the lock in {found['lock_periods']} periods, "
              f"planned {part['seconds']:.0f} s")
        bad = bad or failed(found)
    return 1 if bad else 0


def main(arguments=None):
    options = options_from(arguments)
    with tempfile.TemporaryDirectory(prefix="vela-gpu-bench-") as temporary:
        work = Path(temporary)
        folder = (options.binaries or work / "binaries").resolve()
        folder.mkdir(parents=True, exist_ok=True)
        try:
            built = build.prepare(folder, options.domain or DOMAINS)
            if options.parts:
                return run_parts(options, built, folder, work)
            if options.plan:
                return plan_parts(options, built, folder, work)
            turn = None if options.check else measure.Turn(measure.LOCK, held=[])
            found = collect(options, built, folder, units(options), work, turn)
        except Rejected as error:
            print(error, file=sys.stderr)
            return 1
    if options.json:
        write(options.json, found)
    if options.check:
        lines = [*report.rejections(found), *report.places(found)]
        print("\n".join(lines))
    else:
        print("\n" + report.render(found))
        print(f"lock held for {found['lock_s']:.0f} s in {found['lock_periods']} periods, "
              f"at most {found['longest_lock_s']:.1f} s at once")
    return 1 if failed(found) else 0


if __name__ == "__main__":
    # A run takes minutes. Show each result as soon as it exists.
    sys.stdout.reconfigure(line_buffering=True)
    sys.exit(main())
