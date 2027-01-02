#!/usr/bin/env python3
"""Turn the raw runs of one or more reports into tables.

    python3 -B bench/gpu/report.py PART.json... [--subject metal]
    python3 -B bench/gpu/report.py SAMPLES.json.gz... --short

Parts of one plan can be combined. They must come from the same binaries. A
file of published samples is a list of such parts, compressed with gzip.
"""
import argparse
import gzip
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


CLOCK = 0.05  # the largest difference of the CPU clock at the start and between CPU programs
CLOCK_DEVICE = 0.15  # the same for a program that waits for the GPU, since its clock falls meanwhile
SAME_CODE = 0.10  # the largest difference between both Vela builds where no loop used the GPU
ENOUGH = {"cold": 5, "complete": ROUNDS, "warm": ROUNDS}  # rounds before a case is judged
SHORT = 100_000  # nanoseconds. The few microseconds of a decision show in shorter loops


def threads(program):
    found = re.match(r"rust-([0-9]+)", program)
    return int(found[1]) if found else 1


def cpu_clock(run):
    """The clock in GHz. All CPU time counts for a program with one thread, so
    that a move to an efficiency core shows. Metal and programs with more
    threads use those cores anyway, so only their fast cores are looked at."""
    alone = threads(run["program"]) == 1 and not run["program"].startswith(DEVICE)
    return (run.get("cpu") or {}).get("ghz" if alone else "fast_ghz")


def middles(runs, value):
    """The median of each program, without the runs that lack the value."""
    return {name: statistics.median(known) for name, found in by_program(runs, value).items()
            if (known := [v for v in found if v is not None])}


def apart(found, limit):
    """The slowest and the fastest program if they are further apart."""
    if not found:
        return None
    low, high = min(found, key=found.get), max(found, key=found.get)
    return (low, high) if found[low] < (1 - limit) * found[high] else None


def cpu_lines(runs):
    """What the clock of the CPU did in a comparison of two device programs."""
    lines = []
    for text, value in (("at the start", lambda run: run.get("ready_ghz")), ("in the program", cpu_clock)):
        found = middles(runs, value)
        if found:
            lines.append(f"  CPU clock {text}: " + ", ".join(f"{name} {ghz:.2f} GHz" for name, ghz in found.items()) +
                         (", NOT EQUAL, so the elapsed times prove nothing" if apart(found, CLOCK) else ""))
    return lines


def same_code(runs):
    """How long the loops of the default mode took against the ordinary build,
    over the processes that never offered a loop to the GPU. Where a shader was
    not ready, a wait for it is a cost of the default mode and no fault."""
    runs = [r for r in runs if not r.get("refused") or r["refused"] == ["cost"]]
    sides = by_program([r for r in runs if not any(s["gpu_ns"] for s in r["samples"])],
                       lambda run: statistics.median(s["wall_ns"] for s in run["samples"][1:] or run["samples"]))
    ours, theirs = sides.get("vela-auto", []), sides.get("vela", [])
    if min(len(ours), len(theirs)) < ROUNDS or statistics.median(theirs) < SHORT:
        return None
    return statistics.median(ours) / statistics.median(theirs)


def unequal(runs, kind):
    """Why the programs of a case did not run under equal conditions. A case is
    one workload at one size in one kind of measurement."""
    whole, single = beyond_limits(runs, kind)
    return whole or next(iter(single.values()), None)


def beyond_limits(runs, kind):
    """A reason against the whole case, or one for each program that waited for
    the GPU so often that its own clock fell. Such a program says nothing about
    the others, so only its own comparisons are lost. A slow CPU program spoils
    the case, because without it the GPU could look better than it is."""
    if len({run["round"] for run in runs}) < ENOUGH[kind]:
        return None, {}
    ready, used = middles(runs, lambda run: run.get("ready_ghz")), middles(runs, cpu_clock)
    # With a thread on every core the clock is lower by design.
    used = {name: ghz for name, ghz in used.items() if threads(name) == 1}
    alone = {name: ghz for name, ghz in used.items() if not name.startswith(DEVICE)}
    def reason(text, found, low, high):
        return f"unequal clock of the CPU, {found[low]:.2f} GHz {text} {low} and {found[high]:.2f} GHz {text} {high}"
    for text, found, limit in (("before the start of", ready, CLOCK), ("in", alone, CLOCK)):
        if pair := apart(found, limit):
            return reason(text, found, *pair), {}
    times = same_code(runs)
    if times and abs(times - 1) > SAME_CODE:
        return (f"the loops of vela-auto took {times:.2f} times as long as those of vela, "
                "although none was offered to the GPU"), {}
    single = {}
    while pair := apart(used, CLOCK_DEVICE):
        if not pair[0].startswith(DEVICE):
            return reason("in", used, *pair), {}
        single[pair[0]] = reason("in", used, *pair)
        del used[pair[0]]
    return None, single


# Reports before format 7 dropped the whole case for one such program.
SINGLE = 7


def judge(row, single=True):
    """Mark each case of this size that is beyond a limit, and each program
    that is left out of one."""
    row.pop("unequal", None), row.pop("left_out", None)
    for kind in KINDS if "rejected" not in row else ():
        whole, programs = beyond_limits(row.get(kind, []), kind)
        if programs and not single:
            whole, programs = next(iter(programs.values())), {}
        if whole:
            row.setdefault("unequal", {})[kind] = whole
        if programs:
            row.setdefault("left_out", {})[kind] = programs
    return row


def reasons(row):
    """Everything beyond a limit at this size, by kind."""
    return {**{kind: "; ".join(found.values()) for kind, found in row.get("left_out", {}).items()}, **row.get("unequal", {})}


def left_out(row, kind):
    return row.get("left_out", {}).get(kind, {})


def usable(row, kind):
    return "rejected" not in row and kind not in row.get("unequal", {})


def fair(row, kind):
    """The runs of this case without those of a program that is left out."""
    return [run for run in row.get(kind, []) if run["program"] not in left_out(row, kind)] if usable(row, kind) else []


def beyond(report):
    """Every case beyond a limit as (domain, workload, size, kind, reason)."""
    return [(domain, result["workload"], row["size"], kind, reason) for domain, entry in report["domains"].items()
            for result in entry.get("workloads", []) for row in result["rows"]
            for kind, reason in reasons(row).items()]


def verdicts(row, kind, ours):
    runs, value = by_program(fair(row, kind), lambda run: run), VALUES[kind]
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
            got = verdicts(row, kind, ours) if usable(row, kind) else None
            if not got:
                continue
            unclear = {name: "~" * (name in got["mixed"]) for name in (ours, *got["versus"])}
            cells = {column(n): (f"{ratio(1 / v['time_over_rival'])}{unclear[n]} " if v["time_over_rival"] else "") +
                     MARKS[v["verdict"]] for n, v in got["versus"].items()}
            notes |= {f"{column(n)} in {title} is {n.partition(':')[2]}" for n in got["versus"] if ":" in n}
            for name in left_out(row, kind):
                if name in rivals(ours, [name]):
                    cells[column(name)] = "left out"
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
        got = verdicts(row, kind, ours) if usable(row, kind) else None
        for name, versus in (got["versus"] if got else {}).items():
            found.setdefault(name, {})[row["size"]] = versus["verdict"]
        cpu = [v["verdict"] for n, v in got["versus"].items() if not n.startswith("metal")] if got else []
        if cpu:
            found.setdefault(EVERY, {})[row["size"]] = "win" if set(cpu) == {"win"} else "no"
    for row in result["rows"]:
        # A size that cannot be used is a gap. Nothing below it may count as a win.
        gone = left_out(row, kind)
        for name in found if not usable(row, kind) or ours in gone else set(gone) & set(found):
            found[name][row["size"]] = "rejected"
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


# For a short table the rivals form three groups. The fastest program of a group
# counts, in whichever order it does the work.
GROUPS = {"ordinary Vela": lambda name: name.partition(":")[0] == "vela",
          "best on one thread": lambda name: name.startswith(("rust", "blood")) and threads(name) == 1,
          "Rust on all cores": lambda name: threads(name) > 1}


TITLES = {"vela-auto": "`--with-gpu`"}


def against_groups(row, kind, ours):
    """One verdict for each group, or nothing if this size cannot be used."""
    runs = by_program(fair(row, kind), VALUES[kind])
    if ours not in runs:
        return None
    found = {}
    for group, belongs in GROUPS.items():
        times = [runs[name] for name in runs if belongs(name)]
        if times:
            found[group] = compare(runs[ours], min(times, key=statistics.median))
    return found


def used_clock(runs):
    """Where the loops ran and the clock of the GPU meanwhile."""
    samples = [s for run in runs for s in run["samples"][1:] or run["samples"]]
    share, found = sum(s["gpu_ns"] > 0 for s in samples), clocks(runs)
    if not share:
        return "CPU"
    text = "GPU" if not found else f"{min(found)} to {max(found)} MHz" if mixed(runs) else f"{statistics.median(found):.0f} MHz"
    return text + (f", {share} of {len(samples)}" if share < len(samples) else "")


def short_table(report, kind, ours):
    """The largest size of each workload against the best of each group."""
    rows = []
    for title, result in workloads(report):
        largest = [(row, got) for row in result["rows"] if (got := against_groups(row, kind, ours))][-1:]
        for row, got in largest:
            runs = by_program(row[kind], lambda run: run)[ours]
            cells = [f"{ratio(1 / got[g]['time_over_rival'])} {MARKS[got[g]['verdict']]}" if g in got else "" for g in GROUPS]
            rows.append([title, row["size"], milliseconds(statistics.median(map(VALUES[kind], runs))), *cells, used_clock(runs)])
    return markdown(["workload", "size", f"{TITLES.get(ours, ours)}, ms", *GROUPS, "GPU clock"], rows) if rows else []


def tally(report, kind, ours):
    """Wins, losses and undecided comparisons over every usable size."""
    found = {group: [] for group in GROUPS}
    for _, result in workloads(report):
        for row in result["rows"]:
            for group, got in (against_groups(row, kind, ours) or {}).items():
                found[group].append(got["verdict"])
    return {group: tuple(verdicts.count(v) for v in ("win", "loss", "inconclusive")) for group, verdicts in found.items()}


def short(reports, ours="vela-auto"):
    """The two tables for readers who want the outcome, over all domains."""
    lines, counted = [], []
    for kind, text in (("complete", "Whole process"), ("warm", "One warm repetition")):
        tables = [short_table(report, kind, ours) for report in reports]
        rows = [[c.strip() for c in line.strip("|").split("|")] for table in tables if table for line in table[2:]]
        head = next(([c.strip() for c in table[0].strip("|").split("|")] for table in tables if table), None)
        if not head:
            continue
        lines += [f"### {text}, largest size", "", *markdown(head, rows), ""]
        for group in GROUPS:
            wins, losses, others = (sum(tally(report, kind, ours)[group][i] for report in reports) for i in range(3))
            counted.append([f"{text}, {group}", wins, losses, others])
    return "\n".join(["### All sizes", "", *markdown(["compared with", "wins", "losses", "undecided"], counted), "", *lines]).rstrip() + "\n"


def cold_table(report):
    rows = []
    for title, result in workloads(report):
        for row in result["rows"]:
            runs = fair(row, "cold")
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
            runs = next((row[kind] for kind in ("warm", "complete") if row.get(kind) and usable(row, kind)), [])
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


def clock_table(report):
    rows, names = [], set()
    for title, result in workloads(report):
        for row in result["rows"]:
            for kind in KINDS:
                runs = row.get(kind, [])
                used = middles(runs, cpu_clock)
                if not used:
                    continue
                share = middles(runs, lambda run: (run.get("cpu") or {}).get("fast_share"))
                ready, same = middles(runs, lambda run: run.get("ready_ghz")), same_code(runs)
                cells = {column(name): f"{ghz:.2f}" + (f" ({share[name]:.0%})" if share[name] < 0.95 else "") for name, ghz in used.items()}
                names |= set(cells)
                span = f"{min(ready.values()):.2f} to {max(ready.values()):.2f}" if ready else ""
                rows.append(([title, row["size"], kind, span], cells, f"{same:.2f}" if same else ""))
    names = sorted(names, key=order)
    return markdown(["workload", "size", "measured", "at the start", *names, "vela-auto / vela"],
                    [[*head, *(cells.get(n, "") for n in names), same] for head, cells, same in rows]) if rows else []


CLOCK_TEXT = (f"Every program starts after the same work on one core. The table shows the clock in GHz that this work "
              f"reached, then the median clock during each program, from the cycles and the CPU time that the kernel "
              f"counted. In brackets is the part of the CPU time on fast cores if it is below 95%. The last column "
              f"compares the loops of both Vela builds where the GPU was never offered one, in loops of at least 0.1 ms. "
              f"One line is one case. It is measured once more if the clocks differ by more than {CLOCK:.0%}, or "
              f"{CLOCK_DEVICE:.0%} for a program that waits for the GPU, or if the last column is more than "
              f"{SAME_CODE:.0%} from 1. If that happens again, the case is not usable and is missing from all other "
              f"tables. Programs with a thread on every core are shown but not judged, because their clock is lower by "
              f"design.")


SINGLE_TEXT = (" If only a program that waits for the GPU has too low a clock, only that program is left out of the case, "
               "since its own waiting lowers it.")


EARLY_TEXT = ("Without VELA_GPU a loop can come before its shader is ready. Then it runs on the CPU, at once or after it "
              "waited. The table has every size at which this happened in the first loop of a process. A number above 1 in "
              "the last column is a cost of the default mode and not a fault of the measurement.")


def early(run):
    """Did the first loop come before its shader was ready and then run on the CPU?"""
    first = run["samples"][0]
    return not first["gpu_ns"] and "compiling" in (first.get("fallbacks") or run.get("refused", []))


def early_loops(report):
    rows = []
    for title, result in workloads(report):
        for row in result["rows"]:
            runs = fair(row, "complete") + fair(row, "warm")
            sides = by_program(runs, lambda run: run)
            every, plain = sides.get("vela-auto", []), sides.get("vela", [])
            ours = [run["samples"][0]["wall_ns"] for run in every if early(run)]
            if ours and plain:
                ours, theirs = statistics.median(ours), statistics.median(run["samples"][0]["wall_ns"] for run in plain)
                rows.append([title, row["size"], f"{sum(map(early, every))} of {len(every)}", milliseconds(ours),
                             milliseconds(theirs), ratio(ours / theirs)])
    return markdown(["workload", "size", "processes", "vela-auto ms", "vela ms", "vela-auto / vela"], rows) if rows else []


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
            for kind in ["complete"] * (not row.get("small")) + ["warm"] * (not row["large"]):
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
    for title, result in workloads(report):
        for row in result["rows"]:
            if "rejected" in row:
                lines.append(f"- {title} at {row['size']} REJECTED: {row['rejected']}")
            for kind, reason in reasons(row).items():
                before = row.get("repeated", {}).get(kind)
                what = f"{kind}, NOT USABLE" if kind in row.get("unequal", {}) else \
                    f"{kind}, only {' and '.join(left_out(row, kind))} LEFT OUT"
                lines.append(f"- {title} at {row['size']}, {what}: {reason}. " + (
                    "It was not repeated yet" if not before else f"The repeat failed: {before['failed']}" if "failed" in before
                    else f"The first measurement: {before['reason']}"))
    return lines


def repeats(report):
    """Cases that were beyond a limit at first and within all of them in the repeat."""
    return [f"- {title} at {row['size']}, {kind}: {before['reason']}" for title, result in workloads(report)
            for row in result["rows"] for kind, before in row.get("repeated", {}).items()
            if kind not in reasons(row)]


def render(report, subjects=("vela-gpu", "vela-auto")):
    facts = report["machine"]
    lines = [f"{facts['cpu']}, {facts['cores']} cores, macOS {facts['os']}, commit {report['revision']['commit'][:12]}"
             + ("" if report["revision"]["clean"] else " with local changes")
             + f", load average {report['load_before'][0]:.1f} to {report['load_after'][0]:.1f}.", "", RULE, ""]
    caches = report.get("shader_caches", {})
    if caches:
        lines[2:2] = ["Every device program has a shader cache of its own, in MB: " +
                      ", ".join(f"{name} {size / 1e6:.1f}" for name, size in sorted(caches.items())) + ".", ""]
    sections = [("Not measured or not usable", rejections(report) + gaps(report)),
                ("Measured twice because the first time was beyond a limit, the tables have the second one", repeats(report)),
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
    loops = early_loops(report)
    sections.append(("First loop of a process in the default mode", [EARLY_TEXT, "", *loops] if loops else []))
    clocks_of = clock_table(report)
    text = CLOCK_TEXT + SINGLE_TEXT * (report["format"] >= SINGLE)
    sections.append(("Clock of the CPU", [text, "", *clocks_of] if clocks_of else []))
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


def replace(joined, again):
    """Put repeated cases in the place of the first measurement and keep that as
    well. Only a case beyond a limit has a second chance, and only one."""
    old, new = ({(title, row["size"]): row for title, result in workloads(report) for row in result["rows"]}
                for report in (joined, again))
    for domain, name, size, kind in again["again"]:
        title = f"{domain}/{name}"
        row, second = old.get((title, size), {}), new[title, size]
        if kind in row.get("repeated", {}):
            raise ValueError(f"{title} at {size}, {kind} was repeated more than once")
        if kind not in reasons(row):
            raise ValueError(f"{title} at {size}, {kind} was repeated without a reason")
        row.setdefault("repeated", {})[kind] = {"reason": reasons(row)[kind], "runs": row[kind]}
        if "rejected" in second:
            # Without a second measurement the first one stays, and stays unusable.
            row["repeated"][kind]["failed"] = second["rejected"]
            continue
        if second["checksum"] != row["checksum"]:
            raise ValueError(f"{title} at {size} has a different checksum in its repeat")
        row[kind] = second[kind]
        judge(row, joined["format"] >= SINGLE)


def combine(reports):
    """Join the parts of one plan. Refuse parts that do not belong together."""
    first, again = ([r for r in reports if ("again" in r) == later] for later in (False, True))
    if not first:
        raise ValueError("a repeat means nothing without the parts before it")
    for other in reports:
        for key in ("kind", "format", "machine", "revision", "rounds", "large_rounds", "rest_for_all", "work_before_ms",
                    "rest_ms"):
            if other.get(key) != first[0].get(key):
                raise ValueError(f"the parts differ in {key}")
    joined = {**first[0], "domains": {}, "shader_caches": {}}
    for key, join in (("load_before", max), ("load_after", max), ("longest_lock_s", max), ("lock_s", sum), ("lock_periods", sum)):
        joined[key] = join(r[key] for r in reports)
    for report in reports:
        for name, size in report["shader_caches"].items():
            joined["shader_caches"][name] = max(size, joined["shader_caches"].get(name, 0))
        for domain, entry in report["domains"].items():
            kept = joined["domains"].setdefault(domain, {**entry, "workloads": []})
            if {k: v for k, v in kept.items() if k != "workloads"} != {k: v for k, v in entry.items() if k != "workloads"}:
                raise ValueError(f"the parts used different {domain} programs")
            for result in entry.get("workloads", []) if "again" not in report else []:
                same = [w for w in kept["workloads"] if w["workload"] == result["workload"]]
                if not same:
                    kept["workloads"].append({**result, "rows": list(result["rows"])})
                    continue
                try:
                    same[0]["rows"] = joined_rows(same[0]["rows"] + result["rows"])
                except ValueError as error:
                    raise ValueError(f"{domain}/{result['workload']} {error}") from None
    for _, result in workloads(joined):
        # The rounds of one case can lie in several parts, so judge them together.
        result["rows"] = [judge(dict(row), joined["format"] >= SINGLE) for row in result["rows"]]
    for report in again:
        replace(joined, report)
    return joined


def read(path):
    """The parts in a file, which holds one of them or a list."""
    data = path.read_bytes()
    found = json.loads(gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data)
    return found if isinstance(found, list) else [found]


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Combine GPU comparison reports into tables.")
    parser.add_argument("parts", nargs="+", type=Path)
    parser.add_argument("--subject", action="append", choices=SUBJECTS)
    parser.add_argument("--short", action="store_true",
                        help="only the largest sizes of the default mode, where each file has its own domain")
    options = parser.parse_args(arguments)
    try:
        if options.short:
            sys.stdout.write(short([combine(read(path)) for path in options.parts]))
            return
        report = combine([part for path in options.parts for part in read(path)])
    except ValueError as error:
        parser.error(str(error))
    sys.stdout.write(render(report, options.subject or SUBJECTS[:2]))


if __name__ == "__main__":
    main()
