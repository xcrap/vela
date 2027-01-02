#!/usr/bin/env python3
"""Turn the raw runs of one or more reports into tables.

    python3 -B bench/gpu/report.py PART.json... [--subject metal]

Parts of one plan can be combined. They must come from the same binaries.
"""
import argparse
import json
import math
from pathlib import Path
import re
import statistics
import sys

import clock

# Hand-written Metal shows what any device version of the workload can gain.
SUBJECTS = ("vela-gpu", "vela-auto", "metal")
DEVICE = SUBJECTS  # the programs that may use the GPU
MARGIN = 0.03
ALPHA = 0.05
ROUNDS = 6  # the fewest that can pass the sign test
RULE = (f"Ratios are the time of the rival divided by the time of the program in the title, so a number above 1 "
        f"means that this program is faster. W is a win and L a loss: an exact sign test over the paired rounds gives "
        f"p <= {ALPHA} and the medians differ by at least {MARGIN:.0%}. Everything else is inconclusive, =. The tables "
        f"of first sizes name the smallest size that wins together with every larger one. The word only marks a win "
        f"at nothing but the largest size. The clock of the GPU changes with its load by a factor of up to five. ~ "
        f"marks a time whose runs met different clocks, so its median and its ratios belong to none of them. Warm "
        f"times of two device programs are compared only between repetitions at the same clock. With fewer than "
        f"{ROUNDS} rounds that have such repetitions there is no verdict, ?.")


def decided(rounds, ratio):
    """A verdict from the ratios of the rounds and the ratio of the whole. It
    needs a 3% gap and a sign test."""
    faster, slower = sum(r < 1 for r in rounds), sum(r > 1 for r in rounds)
    n = faster + slower
    tail = sum(math.comb(n, k) for k in range(min(faster, slower) + 1))
    p = min(1.0, 2 * tail / 2 ** n)
    verdict = "inconclusive"
    if p <= ALPHA and faster > slower and ratio <= 1 - MARGIN:
        verdict = "win"
    elif p <= ALPHA and slower > faster and ratio >= 1 + MARGIN:
        verdict = "loss"
    return {"verdict": verdict, "time_over_rival": ratio, "faster": faster, "slower": slower, "p": p}


def compare(ours, theirs):
    return decided([a / b for a, b in zip(ours, theirs)], statistics.median(ours) / statistics.median(theirs))


def on_device(run):
    """The warm repetitions that ran on the device."""
    return [s for s in run["samples"][1:] or run["samples"] if s["gpu_ns"]]


def device_time(run):
    return statistics.median(s["gpu_ns"] for s in on_device(run))


def clocks(runs):
    """The clock of each repetition, or nothing if most were not read. A few
    readings find the device idle."""
    samples = [sample for run in runs for sample in on_device(run)]
    found = [sample["mhz"] for sample in samples if "mhz" in sample]
    return found if 2 * len(found) >= len(samples) else []


def at_each_clock(runs, field):
    """Times by clock. A repetition during which it changed belongs to none."""
    found = {}
    for run in runs:
        for sample in on_device(run):
            if sample.get("steady"):
                found.setdefault(sample["mhz"], []).append(sample[field])
    return found


def compare_devices(ours, theirs, field):
    """Compare the warm repetitions of two device programs at the same clock.

    The ratio of a round comes from the clocks that both programs had in it.
    Without readings two groups of device times stand for two clocks. Then
    both programs must be in the slow group equally often.
    """
    pairs = list(zip(ours, theirs))
    if clocks(ours) and clocks(theirs):
        ratios = []
        for pair in pairs:
            one, other = (at_each_clock([run], field) for run in pair)
            common = [statistics.median(one[mhz]) / statistics.median(other[mhz]) for mhz in one if mhz in other]
            ratios += [statistics.median(common)] if common else []
    else:
        split = clock.groups([device_time(run) for pair in pairs for run in pair])
        slow = [sum(device_time(run) >= split[1][0] for run in runs) for runs in (ours, theirs)] if split else [0, 0]
        ratios = [statistics.median(s[field] for s in on_device(one)) / statistics.median(s[field] for s in on_device(other))
                  for one, other in pairs] if slow[0] == slow[1] else []
    if len(ratios) < min(ROUNDS, len(pairs)):
        return {"verdict": "clock", "time_over_rival": None, "rounds": len(ratios)}
    return {**decided(ratios, statistics.median(ratios)), "rounds": len(ratios)}


def mixed(runs):
    """Did the runs of one program on the device meet different GPU clocks?"""
    runs = [run for run in runs if on_device(run)]
    found = clocks(runs)
    return clock.changed(found) if found else clock.groups([device_time(run) for run in runs]) is not None


KINDS = ("cold", "complete", "warm")


def runs_of(row):
    return [run for kind in KINDS for run in row.get(kind, [])]


def highest_load(report):
    return max((run["load"] for _, result in workloads(report) for row in result["rows"] for run in runs_of(row)),
               default=0)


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


VALUES = {"complete": process_time, "warm": warm_time}


def device_times(runs):
    """Device time of the warm repetitions that ran there, and how many did."""
    found = {}
    for run in runs:
        for sample in run["samples"][1:] or run["samples"]:
            found.setdefault(run["program"], []).append(sample["gpu_ns"])
    return {name: {"median_ns": statistics.median(t for t in times if t),
                   "on_device": sum(t > 0 for t in times), "repetitions": len(times)}
            for name, times in found.items() if any(times)}


def verdicts(row, kind, ours):
    runs, value = by_program(row.get(kind, []), lambda run: run), VALUES[kind]
    if ours not in runs:
        return None
    def versus(name):
        # From a cold start the clock follows from the program's own work.
        # That is part of the result. In warm runs it hides which kernel is better.
        if kind == "warm" and ours.startswith(DEVICE) and name.startswith(DEVICE):
            return compare_devices(runs[ours], runs[name], "wall_ns")
        return compare([value(run) for run in runs[ours]], [value(run) for run in runs[name]])
    return {"time": statistics.median(value(run) for run in runs[ours]),
            "mixed": {name for name, found in runs.items() if mixed(found)},
            "versus": {name: versus(name) for name in rivals(ours, runs)}}


def column(name):
    """productByRows and the like do the same work in another way. It is not
    always the faster one."""
    return name.partition(":")[0] + " alt" if ":" in name else name


def order(name):
    base = name.partition(" ")[0]
    first = ("vela", "rust", "blood", "metal").index(base.partition("-")[0])
    return first, [int(n) for n in re.findall("[0-9]+", base)], len(base), name


def milliseconds(nanoseconds):
    value = nanoseconds / 1e6
    return f"{value:.0f}" if value >= 1000 else f"{value:.3g}" if value >= 0.1 else f"{value:.4f}"


def ratio(value):
    return f"{value:.0f}" if value >= 100 else f"{value:.3g}" if value >= 0.01 else f"{value:.1g}"


def markdown(head, rows):
    widths = [max(len(str(r[i])) for r in [head, *rows]) for i in range(len(head))]
    def line(cells):
        first, *rest = cells
        return "| " + " | ".join([str(first).ljust(widths[0]), *(str(c).rjust(w) for c, w in zip(rest, widths[1:]))]) + " |"
    rule = "| " + " | ".join(["-" * widths[0], *("-" * (w - 1) + ":" for w in widths[1:])]) + " |"
    return [line(head), rule, *map(line, rows)]


MARKS = {"win": "W", "loss": "L", "inconclusive": "=", "clock": "?"}


def workloads(report):
    for domain, entry in report["domains"].items():
        for result in entry.get("workloads", []):
            yield f"{domain}/{result['workload']}", result


def table(report, kind, ours):
    """One line per workload and size, one column per rival."""
    found, names, notes = [], set(), set()
    for title, result in workloads(report):
        for row in result["rows"]:
            got = verdicts(row, kind, ours) if "rejected" not in row else None
            if not got:
                continue
            unclear = {name: "~" * (name in got["mixed"]) for name in (ours, *got["versus"])}
            cells = {column(n): (f"{ratio(1 / v['time_over_rival'])}{unclear[n]} " if v["time_over_rival"] else "") +
                     MARKS[v["verdict"]] for n, v in got["versus"].items()}
            notes |= {f"{column(n)} in {title} is {n.partition(':')[2]}" for n in got["versus"] if ":" in n}
            for name, reason in row.get("omitted", {}).items():
                if name in rivals(ours, [name]):
                    cells[column(name)] = "not run"
                    notes.add(f"{column(name)} in {title} at {row['size']} was not run: {reason}")
            names |= set(cells)
            found.append((title, row["size"], milliseconds(got["time"]) + unclear[ours], cells))
    if not found:
        return []
    names = sorted(names, key=order)
    lines = markdown(["workload", "size", f"{ours} ms", *names],
                     [[title, size, time, *(cells.get(n, "") for n in names)] for title, size, time, cells in found])
    return lines + ([""] if notes else []) + ["- " + note for note in sorted(notes)]


def crossover(results):
    """The first size that wins together with every larger measured size."""
    first = None
    for size, verdict in sorted(results.items(), reverse=True):
        if verdict != "win":
            break
        first = size
    return first


# One thread alone would flatter the device, so the tables also say from where
# on it beats the CPU however that is used.
EVERY = "every CPU program"


def first_wins(result, kind, ours):
    """For each rival, the first size of a consistent win and the last size."""
    found = {}
    for row in result["rows"]:
        # A rival that was left out at a size says nothing about that size.
        got = None if "rejected" in row else verdicts(row, kind, ours)
        for name, versus in (got["versus"] if got else {}).items():
            found.setdefault(name, {})[row["size"]] = versus["verdict"]
        cpu = [v["verdict"] for n, v in got["versus"].items() if not n.startswith("metal")] if got else []
        if cpu:
            found.setdefault(EVERY, {})[row["size"]] = "win" if set(cpu) == {"win"} else "no"
    for row in result["rows"]:
        if "rejected" in row:
            # A rejected size is a gap. Nothing below it may count as a win.
            for sizes in found.values():
                sizes[row["size"]] = "rejected"
    return {column(name): (crossover(sizes), max(sizes)) for name, sizes in found.items()}


def crossings(report, kind, ours):
    rows, names = [], set()
    for title, result in workloads(report):
        found = first_wins(result, kind, ours)
        if not found:
            continue
        # One size at the end of the list is not yet a trend, so mark it.
        cells = {name: "never" if first is None else f"{first} (only)" if first == last else str(first)
                 for name, (first, last) in found.items()}
        names |= set(cells)
        rows.append((title, cells))
    names = [EVERY] * (EVERY in names) + sorted(names - {EVERY}, key=order)
    return markdown(["workload", *names], [[t, *(c.get(n, "") for n in names)] for t, c in rows]) if rows else []


def cold_table(report):
    rows = []
    for title, result in workloads(report):
        for row in result["rows"]:
            runs = row.get("cold", [])
            times = {cache: by_program([r for r in runs if r["cache"] == cache], process_time)
                     for cache in ("cleared", "filled")}
            for name, cleared in times["cleared"].items():
                rows.append([title, row["size"], name, milliseconds(statistics.median(cleared)),
                             milliseconds(statistics.median(times["filled"][name]))])
    return markdown(["workload", "size", "program", "shader not cached, ms", "shader cached, ms"], rows) if rows else []


def at_clock(runs, median):
    """A device time with its clock. If the clock changed there is no single
    time, so name the most frequent clocks."""
    runs = [run for run in runs if on_device(run)]
    found = clocks(runs)
    if not mixed(runs):
        return milliseconds(median) + (f" at {statistics.median(found):.0f} MHz" if found else "")
    by_clock = at_each_clock(runs, "gpu_ns")
    frequent = sorted(sorted(by_clock, key=lambda mhz: -len(by_clock[mhz]))[:3])
    if frequent:
        return ", ".join(f"{milliseconds(statistics.median(by_clock[mhz]))} at {mhz}" for mhz in frequent) + " MHz~"
    times = sorted(map(device_time, runs))
    return f"{milliseconds(times[0])} to {milliseconds(times[-1])}~"


def device_table(report):
    rows = []
    for title, result in workloads(report):
        for row in result["rows"]:
            runs = row.get("warm") or row.get("complete", [])
            found, by_name = device_times(runs), by_program(runs, lambda run: run)
            if not found:
                continue
            cells = []
            for name in ("vela-gpu", "vela-auto", "metal"):
                got = found.get(name)
                share = "" if not got or got["on_device"] == got["repetitions"] else \
                    f" ({got['on_device']} of {got['repetitions']})"
                cells.append(at_clock(by_name[name], got["median_ns"]) + share if got else "")
            rows.append([title, row["size"], *cells])
    return markdown(["workload", "size", "vela-gpu ms", "vela-auto ms (on device)", "metal ms"], rows) if rows else []


def places(report):
    lines = []
    for title, result in workloads(report):
        rows = [r for r in result["rows"] if "rejected" not in r]
        if rows:
            ran = {r["program"]: r["samples"][0]["places"] for r in reversed(runs_of(rows[-1]))}
            lines += [f"- {title} at {rows[-1]['size']}, {name}: " + ", ".join(f"{p} ({n}x)" for p, n in found.items())
                      for name, found in sorted(ran.items()) if found and name != "vela-auto"]
    return lines


def gaps(report):
    """Sizes with fewer rounds than the plan, for example from missing parts."""
    lines = []
    for title, result in workloads(report):
        for row in result["rows"]:
            if "rejected" in row:
                continue
            ran = {run["program"] for run in runs_of(row)}
            for name in sorted(ran):
                base, _, better = name.partition(":")
                if base == "rust-1" and not any(re.fullmatch(r"rust-(?!1$)\d+", other.partition(":")[0]) and
                                                other.partition(":")[2] == better for other in ran):
                    lines.append(f"- {title} at {row['size']}: {name} ran on one thread only")
            wanted = report["large_rounds"] if row["large"] else report["rounds"]
            for kind in ("complete",) if row["large"] else ("complete", "warm"):
                count = len({run["round"] for run in row.get(kind, [])})
                if count < wanted:
                    lines.append(f"- {title} at {row['size']}: {count} of {wanted} {kind} rounds")
    return lines


def disturbances(report):
    """Sizes that were measured while the machine had other work to do."""
    limit = report["machine"]["cores"]
    lines = []
    for title, result in workloads(report):
        for row in result["rows"]:
            loads = [run["load"] for run in runs_of(row)]
            if loads and max(loads) > limit:
                lines.append(f"- {title} at {row['size']}: load average {min(loads):.1f} to {max(loads):.1f}")
    return lines


def rejections(report):
    lines = [f"- {domain}: {name} is missing, {reason}" for domain, entry in report["domains"].items()
             for name, reason in entry.get("missing", {}).items()]
    return lines + [f"- {title} at {row['size']} REJECTED: {row['rejected']}" for title, result in workloads(report)
                    for row in result["rows"] if "rejected" in row]


def render(report, subjects=("vela-gpu", "vela-auto")):
    facts = report["machine"]
    lines = [f"{facts['cpu']}, {facts['cores']} cores, macOS {facts['os']}, commit {report['revision']['commit'][:12]}"
             + ("" if report["revision"]["clean"] else " with local changes")
             + f", load average {report['load_before'][0]:.1f} to {report['load_after'][0]:.1f}.", "", RULE, ""]
    sections = [("Not measured", rejections(report) + gaps(report)),
                (f"Measured while the load average was above {facts['cores']}", disturbances(report)),
                ("What ran on the device", places(report)),
                ("Cold start, whole process", cold_table(report))]
    for ours in subjects:
        for kind, text in (("complete", "Complete process with one repetition"), ("warm", "One warm repetition")):
            lines_of = table(report, kind, ours)
            if lines_of:
                sections.append((f"{text}, {ours}", lines_of))
                sections.append((f"{text}, first size from which {ours} always wins", crossings(report, kind, ours)))
    sections.append(("Device time per repetition", device_table(report)))
    for title, body in sections:
        if body:
            lines += [f"## {title}", "", *body, ""]
    return "\n".join(lines).rstrip() + "\n"


def joined_rows(rows):
    """Merge the pieces of each size."""
    found = {}
    for row in rows:
        size = row["size"]
        kept = found.get(size)
        if kept and "rejected" in kept:
            continue
        if not kept or "rejected" in row:
            found[size] = row
            continue
        if kept["checksum"] != row["checksum"]:
            raise ValueError(f"at {size} has different checksums in two parts")
        merged = dict(kept)
        for kind in KINDS:
            if kind in row:
                merged[kind] = kept.get(kind, []) + row[kind]
                if len({run["round"] for run in kept.get(kind, [])} | {run["round"] for run in row[kind]}) < \
                        sum(len({run["round"] for run in part.get(kind, [])}) for part in (kept, row)):
                    raise ValueError(f"at {size} has the same {kind} rounds in two parts")
        found[size] = merged
    return [found[size] for size in sorted(found)]


def combine(reports):
    """Join the parts of one plan. Refuse parts that do not belong together."""
    first = reports[0]
    for other in reports:
        for key in ("kind", "format", "machine", "revision", "rounds", "large_rounds"):
            if other[key] != first[key]:
                raise ValueError(f"the parts differ in {key}")
    joined = {**first, "domains": {}, "load_before": max(r["load_before"] for r in reports),
              "load_after": max(r["load_after"] for r in reports)}
    for report in reports:
        for domain, entry in report["domains"].items():
            kept = joined["domains"].setdefault(domain, {**entry, "workloads": []})
            if {k: v for k, v in kept.items() if k != "workloads"} != {k: v for k, v in entry.items() if k != "workloads"}:
                raise ValueError(f"the parts used different {domain} programs")
            for result in entry.get("workloads", []):
                same = [w for w in kept["workloads"] if w["workload"] == result["workload"]]
                if not same:
                    kept["workloads"].append({**result, "rows": list(result["rows"])})
                    continue
                try:
                    same[0]["rows"] = joined_rows(same[0]["rows"] + result["rows"])
                except ValueError as error:
                    raise ValueError(f"{domain}/{result['workload']} {error}") from None
    return joined


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Combine GPU comparison reports into tables.")
    parser.add_argument("parts", nargs="+", type=Path)
    parser.add_argument("--subject", action="append", choices=SUBJECTS)
    options = parser.parse_args(arguments)
    try:
        report = combine([json.loads(path.read_text()) for path in options.parts])
    except ValueError as error:
        parser.error(str(error))
    sys.stdout.write(render(report, options.subject or SUBJECTS[:2]))


if __name__ == "__main__":
    main()
