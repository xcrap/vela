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
every program once, device programs under the lock, estimates the time and
splits the work into parts. Each part is measured on its own with the same
binaries and report.py joins them. Repeating the second command continues
after the last finished part.

    python3 -B bench/gpu/run.py --binaries .build/gpu --plan .build/plan.json
    python3 -B bench/gpu/run.py --binaries .build/gpu --parts .build/plan.json --json .build/parts
    python3 -B bench/gpu/report.py .build/parts/*.json

This report is separate from bench/run.py and its strict CPU gate.
"""
import argparse
import datetime
import fcntl
import json
import os
from pathlib import Path
import re
import sys

import build
import measure
import report
from protocol import Ready, Rejected

DOMAINS = ("matrix", "image", "particles")
START = 0.015  # seconds to find the device, which use no CPU time of the process


def listing(domain):
    return json.loads((build.HERE / domain / "workloads.json").read_text())


def described(options, domain, name):
    """A listing with what this run leaves out of it."""
    plan = dict(listing(domain)[name])
    if options.cold_workload and name not in options.cold_workload:
        plan["cold"] = False
    return {**plan, "fewer": (options.fewer or {}).get(f"{domain}/{name}", {})}


def units(options):
    """Everything to measure as (domain, workload, size)."""
    for domain in options.domain or DOMAINS:
        for name, plan in listing(domain).items():
            if not options.workload or name in options.workload:
                for size in options.size or sorted(plan["sizes"] + plan.get("large", []) + plan.get("small", [])):
                    yield domain, name, size


def blank(options, built):
    now = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
    return {"kind": "vela-gpu-comparison", "format": 7, "started": now, "machine": build.machine(),
            "toolchains": built["toolchains"], "revision": built["revision"], "rounds": options.rounds,
            "large_rounds": options.large_rounds, "cold_starts": options.cold, "rest_for_all": measure.Turn.EVERY,
            "work_before_ms": round(Ready.WARM * 1000), "rest_ms": round(measure.Turn.REST * 1000), "load_before": os.getloadavg(), "domains": {}}


def collect(options, built, folder, chosen, turn=None):
    """Measure (domain, workload, size, pieces). Without a turn only compare
    the checksums of one run per program."""
    result = blank(options, built)
    for domain, name, size, wanted in chosen:
        plan = described(options, domain, name)
        kept = built["domains"][domain]
        programs = build.programs(folder / domain, kept["sha256"], os.cpu_count(), plan)
        entry = result["domains"].setdefault(domain, {**kept, "workloads": []})
        if not entry["workloads"] or entry["workloads"][-1]["workload"] != name:
            entry["workloads"].append({"workload": name, "about": plan["about"],
                                       "reps": options.reps or plan["reps"], "rows": []})
        if turn:
            row = measure.measure(programs, name, size, plan, options, turn, wanted)
        else:
            row = measure.check(programs, name, size, plan)
        entry["workloads"][-1]["rows"].append(row)
        print(f"{domain}/{name} at {size}: " + (f"REJECTED, {row['rejected']}" if "rejected" in row else
              "same checksum in " + ", ".join(sorted({r["program"] for r in report.runs_of(row)}))) +
              "".join(f". {kind} is beyond a limit, {reason}" for kind, reason in report.reasons(row).items()))
    if turn:
        turn.close()
    held = turn.held if turn else []
    result["shader_caches"] = {f"{domain}/{name}": build.cache_bytes(build.executable(folder / domain, name))
                               for domain, entry in result["domains"].items() for name in build.BUNDLED if name in entry["sha256"]}
    result.update(load_after=os.getloadavg(), lock_periods=len(held), lock_s=sum(held),
                  longest_lock_s=max(held, default=0))
    return result


def failed(result):
    return any(entry.get("missing") for entry in result["domains"].values()) or \
        any("rejected" in row for _, found in report.workloads(result) for row in found["rows"])


def unloaded(run):
    """Roughly the seconds this process takes on a free machine.

    The dry run shares the machine with others, so its elapsed time means nothing.
    CPU time and device time hardly depend on what else is running.
    """
    threads = int(re.match(r"(?:rust-)?(\d*)", run["program"])[1] or 1)
    device = sum(s["gpu_ns"] for s in run["samples"])
    return run["process_cpu_ns"] / threads / 1e9 + device / 1e9 + (START if device else 0)


def estimate(row, plan, size, options):
    """(kind, rounds, seconds per round) for the pieces of this size, and what
    its slow CPU programs leave out."""
    found, less = [], {}
    for kind, _, count in measure.pieces(plan, size, options):
        seconds = 0
        for run in row["complete"]:
            if not measure.takes_part(run["program"], kind, options):
                continue
            process, device = unloaded(run), run["program"].startswith(report.DEVICE)
            rest = max(Ready.WARM, measure.Turn.REST * (device or measure.Turn.EVERY))
            if kind == "cold":
                seconds += 2 * (process + rest) * run["program"].startswith(build.BUNDLED)
                continue
            sample = process * min(1, run["samples"][0]["wall_ns"] / run["process_ns"])
            reps, own = options.reps or plan["reps"], {}
            if options.spare and not device and (own := measure.fewer(reps, sample, process, count, kind)):
                less.setdefault(f"{size} {kind}", {})[run["program"]] = own
            took = rest + process + (own.get("reps", reps) - 1) * sample * (kind == "warm")
            seconds += took * own.get("rounds", count) / count
        found.append((kind, count, seconds))
    return found, less


def split(costs, limit):
    """Group (size, kind, rounds, seconds per round) into parts of at most the
    limit. Only what does not fit into a part of its own is split by rounds."""
    parts, room = [], 0
    for place, kind, count, each in costs:
        first = 0
        while first < count:
            left = count - first
            if left * each > room:
                parts.append({"seconds": 0, "pieces": []})
                room = limit
            take = left if left * each <= room else max(1, int(room / each))
            parts[-1]["pieces"].append([*place, kind, first, take])
            parts[-1]["seconds"] = round(parts[-1]["seconds"] + take * each, 1)
            room -= take * each
            first += take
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
    parser.add_argument("--rest-device-only", action="store_true",
                        help="start programs that never use the GPU without half a second of rest")
    parser.add_argument("--work-before", type=int, default=100, metavar="MS",
                        help="work on one core before every start, in milliseconds")
    parser.add_argument("--rest", type=int, metavar="MS",
                        help="time without work for the GPU before a program that may use it, 600 if not given. It "
                             "includes the work on the CPU")
    parser.add_argument("--clock", action="store_true",
                        help="find the shortest work and the shortest rest that are enough, and measure nothing else")
    parser.add_argument("--spare", action="store_true",
                        help="with --plan: fewer repetitions and rounds for slow CPU programs, see PROTOCOL.md")
    parser.add_argument("--no-forced-process", dest="forced_process", action="store_false",
                        help="leave Vela forced onto the GPU and hand-written Metal out of the whole processes")
    parser.add_argument("--cold-workload", action="append", metavar="NAME", help="cold starts only of these workloads")
    parser.add_argument("--binaries", type=Path, help="build here once and reuse the programs afterwards")
    parser.add_argument("--check", action="store_true", help="build and compare checksums without timing")
    parser.add_argument("--plan", type=Path, metavar="FILE", help="estimate the time and write the parts")
    parser.add_argument("--part-seconds", type=int, default=90, help="longest planned time of a part")
    parser.add_argument("--parts", type=Path, metavar="FILE", help="measure the parts that have no report yet")
    parser.add_argument("--part", action="append", type=int, help="measure only this part, counted from 1")
    parser.add_argument("--again", action="store_true",
                        help="with --parts, after the last one: measure the cases beyond a limit once more")
    parser.add_argument("--repeat-above", type=float, metavar="LOAD",
                        help="also repeat the parts in which the load average was higher")
    parser.add_argument("--json", type=Path, help="a new report file, or a folder with --parts")
    parser.add_argument("--until", type=measure.moment, metavar="HH:MM", help="start nothing under the lock after this time")
    options = parser.parse_args(arguments)
    options.fewer = None
    measure.Turn.UNTIL, measure.Turn.EVERY = options.until, not options.rest_device_only
    Ready.WARM = options.work_before / 1000
    if options.rest:
        measure.Turn.REST = options.rest / 1000
    # Six wins in six rounds is the smallest run that can pass the sign test.
    # Nine rounds allow one exception.
    if min(options.rounds, options.large_rounds) < 6 or options.cold < 0 or \
            (options.reps is not None and options.reps < 2) or options.work_before < 20:
        parser.error("use at least 6 rounds, 2 repetitions, 20 ms of work and no negative cold count")
    if options.rest is not None and options.rest < 500:
        parser.error("the GPU needs 0.4 seconds to return to its lowest clock, so use at least 500 ms of rest")
    if options.spare and not options.plan:
        parser.error("--spare needs --plan, because the plan decides it before anything is measured")
    if options.again and not options.parts:
        parser.error("--again needs --parts")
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


def plan_parts(options, built, folder):
    found = collect(options, built, folder, [(*unit, None) for unit in units(options)])
    costs, fewer = [], {}
    for domain, entry in found["domains"].items():
        for result in entry["workloads"]:
            plan = described(options, domain, result["workload"])
            for row in result["rows"]:
                if "rejected" not in row:
                    place = domain, result["workload"], row["size"]
                    costed, less = estimate(row, plan, row["size"], options)
                    costs += [(place, *cost) for cost in costed]
                    if less:
                        fewer.setdefault(f"{domain}/{result['workload']}", {}).update(less)
    parts = split(costs, options.part_seconds)
    write(options.plan, {"revision": built["revision"], "rounds": options.rounds, "cold": options.cold,
                         "large_rounds": options.large_rounds, "reps": options.reps, "rest_for_all": measure.Turn.EVERY,
                         "forced_process": options.forced_process, "cold_workload": options.cold_workload, "fewer": fewer,
                         "parts": parts})
    for number, part in enumerate(parts, 1):
        print(f"part {number}: {part['seconds']:.0f} s, " + ", ".join(
            f"{domain}/{name} at {size} {kind} {first + 1}-{first + count}"
            for domain, name, size, kind, first, count in part["pieces"]))
    total = sum(part["seconds"] for part in parts)
    print(f"{len(parts)} parts, about {total / 60:.0f} minutes under the lock, "
          f"longest {max((p['seconds'] for p in parts), default=0):.0f} s")
    return 1 if failed(found) else 0


def grouped(pieces):
    """Join neighbouring pieces of one size."""
    found = []
    for domain, name, size, *piece in pieces:
        if not found or found[-1][:3] != (domain, name, size):
            found.append((domain, name, size, []))
        found[-1][3].append(piece)
    return found


def set_aside(target):
    """Keep a disturbed report under a name that the tables do not read."""
    number = 1
    while (other := target.with_suffix(f".disturbed-{number}")).exists():
        number += 1
    target.rename(other)
    return other


def run_parts(options, built, folder):
    plan = json.loads(options.parts.read_text())
    if plan["revision"] != built["revision"]:
        raise Rejected("the plan belongs to other binaries")
    for name in ("rounds", "cold", "large_rounds", "reps", "forced_process", "cold_workload", "fewer"):
        setattr(options, name, plan[name])
    measure.Turn.EVERY = plan["rest_for_all"]
    options.json.mkdir(parents=True, exist_ok=True)
    with open(options.json / "lock", "a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Rejected(f"another run is writing its parts to {options.json}") from None
        return (repeat_parts if options.again else measured_parts)(options, built, folder, plan["parts"])


def measured_parts(options, built, folder, parts):
    bad = False
    for number, part in enumerate(parts, 1):
        target = options.json / f"part-{number:02}.json"
        if options.part and number not in options.part:
            continue
        if target.exists():
            load = report.highest_load(json.loads(target.read_text()))
            if options.repeat_above is None or load <= options.repeat_above:
                continue
            print(f"{target}: repeated, its load average reached {load:.1f}. The old one is {set_aside(target)}")
        # Waiting for the lock and a busy machine take time as well.
        if 1.5 * part["seconds"] > measure.Turn.left():
            print(f"no time left for part {number}. Repeat the command to continue there")
            return 1
        turn = measure.Turn(measure.LOCK, held=[])
        found = collect(options, built, folder, grouped(part["pieces"]), turn)
        write(target, found)
        print(f"{target}: {found['lock_s']:.0f} s under the lock in {found['lock_periods']} periods, "
              f"planned {part['seconds']:.0f} s, load average up to {report.highest_load(found):.1f}")
        bad = bad or failed(found)
    return 1 if bad else 0


def repeat(options, built, folder, found):
    """Measure every case beyond a limit once more, with all of its rounds."""
    pieces = []
    for domain, name, size, kind, reason in report.beyond(found):
        count = {k: rounds for k, _, rounds in measure.pieces(described(options, domain, name), size, options)}[kind]
        pieces.append([domain, name, size, kind, 0, count])
        print(f"{domain}/{name} at {size}, {kind}, once more: {reason}")
    second = collect(options, built, folder, grouped(pieces), measure.Turn(measure.LOCK, held=[]))
    return {**second, "again": [piece[:4] for piece in pieces]}


def repeat_parts(options, built, folder, parts):
    """Repeat what is beyond a limit after the last part, and only once."""
    target = options.json / "again.json"
    files = [options.json / f"part-{number:02}.json" for number in range(1, len(parts) + 1)]
    missing = [file.name for file in files if not file.exists()]
    if missing:
        raise Rejected(f"measure every part before the repeat, {', '.join(missing)} is missing")
    found = report.combine([json.loads(file.read_text()) for file in files])
    if not target.exists() and report.beyond(found):
        write(target, repeat(options, built, folder, found))
    if target.exists():
        found = report.combine([found, json.loads(target.read_text())])
    bad = report.beyond(found)
    print(f"{len(report.repeats(found)) + len(bad)} cases were beyond a limit, {len(bad)} of them twice")
    for domain, name, size, kind, reason in bad:
        print(f"{domain}/{name} at {size}, {kind}, NOT USABLE: {reason}")
    return 0


def find_work(options, built, folder):
    """Find the shortest work that lifts the clock of the CPU after a rest."""
    plan = listing("image")["mandelbrot"]
    programs = build.programs(folder / "image", built["domains"]["image"]["sha256"], os.cpu_count(), plan)
    vela = next(program for program in programs if program.name == "vela")
    turn, tried, enough = measure.Turn(measure.LOCK, held=[]), [], None
    for length in measure.LENGTHS:
        Ready.WARM = length / 1000
        # The shortest loop of all sizes, because it suffers most from a low clock.
        runs, reason = measure.rested(vela, "mandelbrot", 64, turn)
        tried.append({"work_before_ms": length, "unequal": reason, "runs": runs})
        ready, used = report.middles(runs, lambda run: run["ready_ghz"]), report.middles(runs, report.cpu_clock)
        loops = report.middles(runs, lambda run: run["samples"][0]["wall_ns"])
        starts = sorted(run["ready_ghz"] for run in runs)
        print(f"{length} ms of work, {turn.REST} s of rest against none: {ready['rested']:.2f} and {ready['direct']:.2f} GHz "
              f"before the start, {used['rested']:.2f} and {used['direct']:.2f} GHz in the program, its loop took "
              f"{loops['rested'] / 1e6:.3f} and {loops['direct'] / 1e6:.3f} ms, all starts at {starts[0]:.2f} to "
              f"{starts[-1]:.2f} GHz, load average {os.getloadavg()[0]:.1f}: " +
              (f"not enough, {reason}" if reason else "enough"))
        if not reason:
            enough = length
            break
    rests, rest = {}, None
    if enough:
        forced = next((program for program in programs if program.name == "vela-gpu"), None)
        if forced:
            rests, rest = measure.cooled(forced, "mandelbrot", 1000, 64, turn)
            print("first repetition after a long one on the GPU: " + ", ".join(
                f"{' '.join(map(str, clocks))} MHz after {ms} ms" for ms, clocks in rests.items()) +
                  f": {f'{rest} ms are enough' if rest else 'no rest is known to be enough'}")
    turn.close()
    if options.json:
        write(options.json, {"kind": "vela-gpu-work-before", "machine": build.machine(), "revision": built["revision"],
                             "limit": report.CLOCK, "work_before_ms": enough, "tried": tried,
                             "rest_ms": rest, "gpu_mhz_after_ms": rests})
    if enough is None:
        print("no length is enough. Do not measure with --rest-device-only")
    return 1 if enough is None else 0


def main(arguments=None):
    options = options_from(arguments)
    with build.workspace("vela-gpu-bench-") as work:
        folder = (options.binaries or work / "binaries").resolve()
        folder.mkdir(parents=True, exist_ok=True)
        try:
            built = build.prepare(folder, ["image"] if options.clock else options.domain or DOMAINS)
            if options.clock:
                return find_work(options, built, folder)
            if options.parts:
                return run_parts(options, built, folder)
            if options.plan:
                return plan_parts(options, built, folder)
            turn = None if options.check else measure.Turn(measure.LOCK, held=[])
            found = collect(options, built, folder, [(*unit, None) for unit in units(options)], turn)
            if report.beyond(found):
                try:
                    found = report.combine([found, repeat(options, built, folder, found)])
                except measure.Busy as error:
                    print(f"{error}, so the cases beyond a limit were not repeated", file=sys.stderr)
        except (Rejected, measure.Busy) as error:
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
    return 1 if failed(found) or report.beyond(found) else 0


if __name__ == "__main__":
    # A run takes minutes. Show each result as soon as it exists.
    sys.stdout.reconfigure(line_buffering=True)
    sys.exit(main())
