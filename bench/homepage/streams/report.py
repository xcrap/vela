"""Write the Apple Silicon results page from saved reports.

usage: report.py FOLDER [--check]

FOLDER holds two reports of each kind, one.json and two.json with the public
programs, numbers-*.json with the number files and controls-*.json with every
program, all from `controls.py --table`, and extended-*.json from `run.py
--extended --wall`. The build search of `variants.py --json` is in
variants.json. The text lives in report.md. Every number and every
sentence that depends on the outcome comes from the samples, so a loss cannot
keep the words of a win. --check compares README.md with the samples instead of
writing it.
"""
import argparse
import json
from pathlib import Path
import re
import shlex
import statistics
import sys

import verdict

sys.path.append(str(Path(__file__).resolve().parents[2]))
import lock

HERE = Path(__file__).resolve().parent
RIVALS = {"blood": "Blood", "rust": "Rust", "simdjson": "simdjson"}
FILES = {"gsoc-2018.json": "GSoC", "canada.json": "Canada", "citm_catalog.json": "CITM"}
NUMBERS = {"doubles.json": "Doubles", "exponents.json": "Exponents", "science.json": "Science", "integers.json": "Integers"}
SMALL = {"small-empty.json": "`[]`", "small-decimal.json": "`[0.1]`", "small-exponent.json": "`[6.02214076e23]`",
         "small-point.json": "Two coordinates", "small-eight.json": "8 decimals", "small-message.json": "Chat message",
         "small-order.json": "Order", "small-800.json": "Decimals", "small-3200.json": "Decimals"}
GSOC = "gsoc-2018.json"
# Turns of every published run, fixed on 1 January 2027 before the first one.
# A run that stopped early or went on for longer is not accepted.
TURNS = 24
# The comparison may use a rival build that is up to this much slower than the
# fastest one in the search. Each verdict then has to hold against the faster one.
TIE = 1.01
# The build settings that matter for each rival.
KEYS = {"simdjson": ["compiler", "cxx"], "rust": ["rustflags", "cargo"], "blood": ["blood", "blood_cpu"]}
NAMES = {
    "vela": "Vela", "vela-each": "Vela, UTF-8 check every pass", "vela-stream": "Vela, `stream.vel`",
    "vela-parse": "Vela, parse only", "vela-parse-each": "Vela, parse only, UTF-8 check every pass",
    **RIVALS, **{f"{k}-lanes": f"{v}, 8 lanes" for k, v in RIVALS.items()},
    **{f"{k}-kernel": f"{v} + `hash.s`" for k, v in RIVALS.items()},
    **{f"{k}-kernel-once": f"{v} + `hash.s`, one check" for k, v in RIVALS.items()},
    **{f"{k}-once": f"{v}, one check" for k, v in RIVALS.items()},
    **{f"{k}-parse": f"{v}, parse only" for k, v in RIVALS.items()},
}


def medians(reports, file, name, clock):
    return [r["rows"][file]["median"][name][clock] / 1e6 for r in reports]


def pair(values, digits=1):
    return " / ".join(f"{v:.{digits}f}" for v in values)


def grid(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "| --- |" + " ---: |" * (len(head) - 1),
                      *("| " + " | ".join(row) + " |" for row in rows)])


def listed(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def percent(ratios):
    """Say how far two ratios are from one, as a range if they differ."""
    found = sorted({round(abs(1 - r) * 100) for r in ratios})
    return f"{found[0]}%" if len(found) == 1 else f"{found[0]} to {found[-1]}%"


def times(ratios):
    return " / ".join(f"{r:.3g}×" if r >= 10 else f"{r:.2f}×" for r in ratios)


def describe(cell):
    """Put a judged comparison into words, from Vela's side."""
    ratios = cell["ratios"]
    if cell["verdict"] == "win":
        return f"win, {percent(ratios)} less"
    alone = single(cell)
    return f"{cell['verdict']}, {times(ratios)}" + (f", {alone}" if alone else "")


def single(cell):
    """Name a run that shows a win or a loss alone, which the other run does not confirm."""
    found = [f"{run['verdict']} in run {n}" for n, run in zip(("one", "two"), cell.get("runs", ()))
             if run["verdict"] != cell["verdict"]]
    return " and ".join(found)


def one_sided(cell):
    """Put a result into words that one run shows alone, if both runs point the same way."""
    ratios = cell["ratios"]
    if not single(cell) or min(ratios) < 1 < max(ratios):
        return ""
    ends = [f"{'a ' if run['verdict'] != 'inconclusive' else ''}{run['verdict']} in run {n}" for n, run in zip(("one", "two"), cell["runs"])]
    return f"was about {percent(ratios)} {'ahead' if ratios[0] > 1 else 'behind'} in both runs, {listed(ends)}"


def headline(reports, judged, files, rivals=RIVALS, partial=None, slack=None, notes=None):
    """Judge Vela against the fastest rival of every file.

    partial holds {file: {(program, what it leaves out): comparison}} for
    programs that check less of the document. A result against one of them
    comes first if Vela does not win it. slack holds {file: sentence} if one of
    the rivals that decide a row accepted a malformed document. They are not
    said to validate the whole document then, and the sentence says why. notes
    holds {(file, program): sentence} to put right behind the result against one
    of the programs that check less.
    """
    notes = notes or {}
    lines, slack = [], slack or {}
    for file, title in files.items():
        cells = judged[file]
        fastest = min(cells, key=lambda r: sum(medians(reports, file, r, "cpu_ns")))
        lost = [f"{rivals[r]} ({times(c['ratios'])} the CPU time)" for r, c in cells.items() if c["verdict"] == "loss"]
        open_ = [f"{rivals[r]} ({times(c['ratios'])} the CPU time{', a ' + single(c) if single(c) else ''})"
                 for r, c in cells.items() if c["verdict"] == "inconclusive" and not one_sided(c)]
        apart = [f"{rivals[r]} {one_sided(c)}." for r, c in cells.items() if c["verdict"] == "inconclusive" and one_sided(c)]
        less = (partial or {}).get(file, {})
        words = {"win": "wins against", "loss": "loses to", "inconclusive": "has no clear lead over"}
        before = "".join(f"Vela {words[c['verdict']]} {name} ({times(c['ratios'])} the CPU time), which {gap}. " +
                         (notes[file, name] + " " if (file, name) in notes else "")
                         for (name, gap), c in less.items())
        after = f" {slack[file]}" if file in slack else ""
        if not lost and not open_ and not apart:
            group = " that decide this row" if after else " that validate the whole document" if before else ""
            count = ("none", "the rival", "both", "all three", "all four", "all five")[len(cells)]
            lines.append(f"- **{title}:** {before}{'It' if before and not any(f == file for f, _ in notes) else 'Vela'} wins against {count}"
                         f"{group}. It uses {percent(cells[fastest]['ratios'])} "
                         f"less CPU time than {rivals[fastest]}, the fastest {'of them' if group else 'rival'}.{after}")
        else:
            parts = ([f"loses to {listed(lost)}"] if lost else []) + \
                    ([f"has no clear lead over {listed(open_)}"] if open_ else [])
            lines.append(f"- **{title}:** " + " ".join(filter(None, [before.strip(), f"Vela {' and '.join(parts)}." if parts else "", *apart])) + after)
    return "\n".join(lines)


def tally(judged, public, sizes):
    """Count the verdicts against each rival over all documents, for two programs of Vela."""
    def count(cells):
        found = [c["verdict"] for c in cells.values()]
        parts = [f"{words} {found.count(verdict)}" for verdict, words in
                 (("loss", "loses"), ("inconclusive", "has no clear lead in"), ("win", "wins")) if verdict in found]
        won = [f"{sizes[file]:,}" for file, c in cells.items() if c["verdict"] == "win"]
        where = f" It wins at {listed(won)} bytes." if 0 < len(won) < len(cells) else ""
        worst = max(cells.values(), key=lambda c: max(c["ratios"]))["ratios"]
        return f"{listed(parts)} of {len(found)} documents.{where} Its weakest result is {times(worst)} the CPU time."

    return "\n".join(f"- **{name}:** Vela {count({f: cells[rival] for f, cells in judged.items()})} "
                     f"The public program {count({f: cells[rival] for f, cells in public.items()})}" for rival, name in RIVALS.items())


def small_rows(reports, judge):
    """The cost of one small document, in nanoseconds of CPU time and in cycles."""
    def cost(file, name, clock, digits=0):
        return " / ".join(f"{r['rows'][file]['median'][name][clock]:.{digits}f}" for r in reports)

    judged = judge(reports, "vela-small", list(RIVALS))
    whole = judge(reports, "vela", list(RIVALS))
    titles = {file: f"{SMALL[file]}, {row['bytes']} bytes" for file, row in reports[0]["rows"].items()}
    passes = [n for r in reports for row in r["rows"].values() for n in row["passes"].values()]
    return {
        "small_headline": tally(judged, whole, {file: row["bytes"] for file, row in reports[0]["rows"].items()}),
        "small": grid(["Document, CPU ns", "Vela", *RIVALS.values(), *(f"vs {r}" for r in RIVALS.values())],
                      [[title, *(cost(file, n, "cpu_ns") for n in ("vela-small", *RIVALS)),
                        *(describe(judged[file][r]) for r in RIVALS)] for file, title in titles.items()]),
        "small_cycles": grid(["Document, cycles", "Vela", "Vela, public program", *RIVALS.values()],
                             [[title, *(cost(file, n, "cycles") for n in ("vela-small", "vela", *RIVALS))]
                              for file, title in titles.items()]),
        "small_passes": f"{min(passes):,} to {max(passes):,}",
    }


def hash_note(whole, public):
    """Say how much of a lead on GSoC is left if every program hashes with the same code."""
    if any(c["verdict"] != "win" for c in public.values()):
        return ""
    if any(c["verdict"] != "win" for c in whole.values()):
        return " This lead comes from the way Vela computes the sum of the hashes. With the same hash code and a UTF-8 check on every pass, Vela does not win."
    lead, left = (min(1 / max(c["ratios"]) - 1 for c in cells.values()) for cells in (public, whole))
    closest = max(whole, key=lambda r: max(whole[r]["ratios"]))
    return (f" {'Most' if left < lead / 2 else 'Part'} of this lead comes from the way Vela computes the sum of the hashes. With the same hash code "
            f"and a UTF-8 check on every pass, it uses {percent(whole[closest]['ratios'])} less than {NAMES[closest].split(' + ')[0]}, then the closest rival.")


def claim(whole, parse, public):
    """Choose the sentence about parsing.

    A claim needs Vela, with its UTF-8 check on every pass, to win against
    every rival that uses the same hash and against every parse-only rival.
    """
    def failed(cells):
        return [f"{NAMES[r]} ({describe(c)})" for r, c in cells.items() if c["verdict"] != "win"]

    missed = failed(whole) + failed(parse)
    if lost := failed(public):
        return (f"**Vela does not win the public workload on this document, and we do not claim faster parsing.** It does not "
                f"beat {listed(lost)} by the required margin in both runs.")
    if missed:
        return ("**Vela wins the public workload on this document because of the hash, and we do not claim faster parsing.** "
                f"With its UTF-8 check on every pass, Vela does not beat {listed(missed)} by the required margin in both runs.")
    cells = {**whole, **parse}
    closest = max(cells, key=lambda r: max(cells[r]["ratios"]))
    return ("**Vela also parses this document faster.** With its UTF-8 check on every pass, it wins against every rival "
            f"that uses the same hash and against every parse-only build. The closest is {NAMES[closest]}, where Vela "
            f"uses {percent(cells[closest]['ratios'])} less CPU time. The rest of its lead on the public workload comes "
            "from the hash.")


def results(reports, judged, files, rivals=RIVALS, digits=1):
    """Vela and its rivals on some files, with a verdict for each rival."""
    return grid(["Document, CPU ms", "Vela", *rivals.values(), *(f"vs {r}" for r in rivals.values())],
                [[title, *(pair(medians(reports, file, n, "cpu_ns"), digits) for n in ("vela", *rivals)),
                  *(describe(judged[file][r]) for r in rivals)] for file, title in files.items()])


def extended(reports, judge):
    judged = judge(reports, "vela", list(RIVALS))
    rows = []
    for file, cells in judged.items():
        row = reports[0]["rows"][file]
        missing = row.get("unsupported", {})
        size = f"{file[:-5]}, {row['bytes'] / 1e6:.1f} MB"
        rows.append([size, *(pair(medians(reports, file, name, "cpu_ns")) if name not in missing else "cannot read it"
                             for name in ("vela", *RIVALS)),
                     *(cells[r]["verdict"] if "ratios" not in cells[r] else describe(cells[r]) for r in RIVALS)])
    text = grid(["Document", "Vela", *RIVALS.values(), *(f"vs {r}" for r in RIVALS.values())], rows)
    largest = max(judged, key=lambda file: reports[0]["rows"][file]["bytes"])
    row = reports[0]["rows"][largest]
    if reason := row.get("unsupported", {}).get("vela"):
        text += (f"\n\nVela cannot read {largest} and loses that row to all three. `readFile` reports \"{reason}\". "
                 "The stream of 16 MiB is a separate row.")
    else:
        memory = listed(f"{name} {pair(medians(reports, largest, key, 'peak_rss'), 0)}"
                        for key, name in (("vela", "Vela"), *RIVALS.items()))
        text += f"\n\nEvery program reads the whole file. On {largest[:-5]} the peak memory in MB was {memory}."
        if row["passes"] == 1:
            text += " That file is read once, so there all four check UTF-8 equally often."
    return text


def builds(search, flags):
    """Return {rival: (name of the build in use, fastest build, how much slower ours is)}."""
    result = {}
    for lang, found in search.items():
        normal(found.get("priority"))
        fastest = found["order_by_speed"][0]
        name = next((n for n in found["order_by_speed"] if all(found["flags"][n][key] == flags[key] for key in KEYS[lang])), None)
        gap = found["relative"][name] / found["relative"][fastest] if name else None
        if not name or gap > TIE:
            raise ValueError(f"the comparison does not use the fastest {lang} build, {fastest}")
        result[lang] = name, fastest, gap
    return result


def searched(search, used):
    """Show the search for rival builds and how sure its first place is."""
    rows = []
    for lang, found in search.items():
        for name in found["order_by_speed"]:
            samples = [found["rows"][file]["counters"][name]["cycles"] for file in FILES]
            rows.append([f"{RIVALS[lang]} {name}", *(f"{statistics.median(n) / 1e6:.1f}" for n in samples),
                         f"{found['relative'][name]:.3f}"])
    text = [f"Cycles are in millions, medians of {len(samples[0])} alternating trials on the three files above. The last column "
            "is the geometric mean over the files, relative to the fastest build on each. We use "
            f"{listed(f'{RIVALS[lang]} `{name}`' for lang, (name, _, _) in used.items())} everywhere."]
    for lang, found in search.items():
        if lead := found.get("lead"):
            text.append(f"- {RIVALS[lang]}: `{lead['first']}` was ahead of `{lead['second']}` in {lead['ahead']} trials and behind in "
                        f"{lead['behind']}. " + ("That order is stable." if lead["settled"] else "**That order is not stable.**"))
    for lang, found in search.items():
        alike = {}
        for name in found["order_by_speed"]:
            alike.setdefault(found.get("code_sha256", {}).get(name, name), []).append(name)
        for names in alike.values():
            if len(names) > 1:
                text.append(f"- {RIVALS[lang]}: {listed(f'`{n}`' for n in names)} contain the same machine code, so the difference "
                            "between them is noise.")
    return text[0] + "\n\n" + "\n".join(text[1:]) + "\n\n" + grid(["Build", *FILES.values(), "Relative"], rows)


def doubts(search):
    """Say how far the search for rival builds can be trusted."""
    loads = [n for found in search.values() for row in found["rows"].values() for n in row["load_1m"]]
    settled = [found["lead"]["settled"] for found in search.values()]
    order = "was not stable for any rival" if not any(settled) else "was stable" if all(settled) else "was not stable for every rival"
    return (f"The search for the rival builds ran at loads of {min(loads):.0f} to {max(loads):.0f}, and the order it found {order}. "
            "Profile-guided builds were not tried.")


def normal(state):
    """Refuse samples taken at a lowered priority, or without a record of it."""
    wrong = lock.lowered(state) if state else "no record of its priority"
    if wrong:
        raise ValueError(f"every run needs normal priority, and one has {wrong}")


def conditions(every, turns):
    """Check pairs of runs and describe when and how they ran. turns is one number, or a list with one for each report."""
    planned = [turns] * len(every) if isinstance(turns, int) else turns
    if len(planned) != len(every):
        raise ValueError("every report needs its number of turns")
    for r, turns in zip(every, planned):
        normal(r.get("priority"))
        found = {len(n) for row in r["rows"].values() for samples in row["counters"].values() for n in samples.values()}
        notes = {len(row[key]) for row in r["rows"].values() for key in ("load_1m", "started")}
        if r["rounds"] != turns or found != {turns} or notes != {turns}:
            raise ValueError(f"every run needs {turns} complete turns with their times and load averages")
    starts = [[t for row in r["rows"].values() for t in row["started"]] for r in every]
    if any(max(first) >= min(second) for first, second in zip(starts[::2], starts[1::2])):
        raise ValueError("the second run has to start after the first one has finished")
    loads = [n for r in every for row in r["rows"].values() for n in row["load_1m"]]
    return {"turns": " or ".join(map(str, sorted(set(planned)))), "revision": every[0]["revision"][:7], "load": f"{min(loads):.1f} to {max(loads):.1f}",
            "from": min(map(min, starts)).replace("T", " ")[:16], "to": max(map(max, starts)).replace("T", " ")[:16]}


def clock(every):
    """Say how fast the processor ran, from the cycles and the CPU time of every sample."""
    speeds = {}
    for i, r in enumerate(every):
        for row in r["rows"].values():
            for name, samples in row["counters"].items():
                speeds.setdefault((i, name), []).extend(c / t for c, t in zip(samples["cycles"], samples["cpu_ns"]))
    middle = [statistics.median(n) for n in speeds.values()]
    if max(middle) > 1.01 * min(middle):
        raise ValueError("the clock differed between programs")
    # The official runs of 2 January 2027 did not store this. Their log shows 0 s for every step.
    waited = sum(r.get("lock_waited_s", 0) for r in every)
    flow = ("The programs ran one after the other without a pause." if waited < 1 else
            f"Between batches of programs, the harness waited {waited:.0f} s in all for other work on the Mac.")
    return (f"{flow} We recomputed the clock speed from the cycles and the CPU time of every sample. "
            f"Its median was {' to '.join(sorted({f'{n:.2f}' for n in (min(middle), max(middle))}))} GHz for every program, and the slowest "
            f"single sample ran at {min(map(min, speeds.values())):.2f} GHz.")


def warmup(every):
    """Say what the first counted sample of a program cost if no uncounted run came before it."""
    if any("uncounted_runs" in r for r in every):
        raise ValueError("these reports had an uncounted run")
    over = [n["cpu_ns"][0] / statistics.median(n["cpu_ns"]) - 1 for r in every for row in r["rows"].values() for n in row["counters"].values()]
    return (f"no uncounted run came first. The first sample of a program took {statistics.median(over):.1%} more CPU time than its own median "
            f"in the middle case and {max(over):.1%} more in the worst")


def first_places(reports):
    """Return {program: turns in which it came first} for reports with one order."""
    if any(r["order"] != reports[0]["order"] for r in reports):
        raise ValueError("the runs differ in the order of the programs")
    opened = [turn[0] for turn in reports[0]["order"]]
    return {name: opened.count(name) for name in reports[0]["order"][0]}


def first_cost(reports, name):
    """The relative CPU time of a program in the turns that it opens, in the median over all files and runs."""
    found = []
    for r in reports:
        opens = [turn[0] == name for turn in r["order"]]
        for row in r["rows"].values():
            first, rest = ([n for n, is_first in zip(row["counters"][name]["cpu_ns"], opens) if is_first == want] for want in (True, False))
            found.append(statistics.median(first) / statistics.median(rest) - 1)
    return statistics.median(found)


def readings(text):
    """Return the seconds of both runs and the CPU hundredths of fseventsd in them.

    conditions.txt holds the date, its CPU time and the uptime, before, between and after the runs."""
    clocks = [3600 * int(h) + 60 * int(m) + int(s) for h, m, s in re.findall(r"^\w{3} \w{3} +\d+ (\d+):(\d+):(\d+) ", text, re.M)]
    used = [6000 * int(m) + 100 * int(s) + int(part) for m, s, part in re.findall(r"^ *(\d+):(\d\d)\.(\d\d)$", text, re.M)]
    if len(clocks) != 3 or len(used) != 3 or clocks != sorted(clocks):
        raise ValueError("conditions.txt needs the date and the CPU time before, between and after the runs")
    return [b - a for a, b in zip(clocks, clocks[1:])], [b - a for a, b in zip(used, used[1:])]


def service(text):
    """Say how busy fseventsd was, however much that is."""
    one, two = (round(c / max(s, 1)) for s, c in zip(*readings(text)))
    return f"fseventsd, a macOS service, used {one}% of one core in run one and {two}% in run two."


def background(text, machine):
    """Describe the service that kept one core busy in both runs."""
    spans, cost = readings(text)
    if any(round(c / 100 / s, 1) != 1 for c, s in zip(cost, spans)):
        raise ValueError("fseventsd did not keep one core busy in both runs")
    tenths = [(c + 5) // 10 for c in cost]
    one, two = (f"{n // 600}:{n % 600 // 10:02}.{n % 10}" for n in tenths)
    return (f"fseventsd, a macOS service, kept one of the {machine['performance_cores'] + machine['efficiency_cores']} cores busy the whole time. "
            f"It used {one} minutes of processor time in run one and {two} in run two. The runs took "
            + " and ".join(f"{s // 60}:{s % 60:02}" for s in spans) + " minutes. That was the same for all programs, but we do not know what it "
            "costs them. Our other projects on this Mac paused for both runs.")


def machine(report):
    tools, cores = report["tools"], [report["machine"][kind + "_cores"] for kind in ("performance", "efficiency")]
    return {"machine": f"an {report['machine']['cpu']} ({cores[0]} performance and {cores[1]} efficiency cores) with macOS {report['machine']['macos']}",
            "tools": listed([tools["blood"].split("\n")[0], tools["rust"].split(" (")[0], f"simdjson {report['simdjson']}"])}


def options(flags, lang):
    """The settings of one rival as they stand on a command line."""
    given = {"blood_cpu": "BLOOD_CPU=", "rustflags": "RUSTFLAGS="}
    words = []
    for key in sorted(KEYS[lang], key=lambda key: key not in given):
        found = flags[key]
        words += [given.get(key, "") + (f'"{found}"' if " " in found else found)] if isinstance(found, str) else found
    return " ".join(words)


def long_documents(found):
    """Show what every program does with the documents of broken.py."""
    if found["failed"]:
        raise ValueError("Vela has to refuse every malformed document")
    if found["unread"] or not found["valid"]:
        raise ValueError("every program has to answer the valid documents first")
    tasks = {"stream": "Read all values", "records": "Record filter", "filter": "Transform, filter", "minify": "Transform, minify"}
    makers = {"vela": "Vela", **RIVALS}
    rows, notes = [], []
    for group, programs in found["found"].items():
        for name, ends in programs.items():
            maker, rest = re.fullmatch(r"(\w+)[ -]?(.*)", name).groups()
            title = NAMES.get(name) if group == "stream" and name in NAMES else makers[maker] + (f", {rest}" if rest else "")
            crashed = [end for end in ends if end.startswith("crashed")]
            counts = [sum(len(ends.get(end, ())) for end in kinds)
                      for kinds in (("refused", "refused after output"), ("aborted",), ("accepted",), crashed, ("unfinished",))]
            if sum(counts) != found["documents"]:
                raise ValueError(f"{name} did not get every malformed document")
            rows.append([tasks[group], title, *map(str, counts)])
            for end in ("accepted", *crashed, "unfinished"):
                if end in ends:
                    cases = {}
                    for opening, byte, *_ in ends[end]:
                        cases.setdefault(opening, {})[byte] = None
                    notes.append(f"- {tasks[group]}, {title}, {end if end != 'unfinished' else 'not finished'}: "
                                 + "; ".join(f"{opening} with {listed(list(names))}" for opening, names in cases.items()) + ".")
    return "\n\n".join(filter(None, [grid(["Work", "Program", "Refused", "Aborted", "Accepted", "Crashed", "Not finished"], rows),
                                     "\n".join(notes)]))


def compilers(report):
    """Name what built each program, with the flags of the rivals."""
    tools, flags = report["tools"], report["machine"]["flags"]
    cxx = "Apple's Clang" if tools["cxx"].startswith("Apple") else "Homebrew's Clang" if tools["cxx"].startswith("Homebrew") else "Clang"
    return "\n".join([
        f"- **simdjson:** {cxx}, {tools['cxx']}, with `{' '.join(flags['cxx'])}`",
        f"- **Rust:** {tools['rust']}, {tools['rust_llvm']}, with `{options(flags, 'rust')}`",
        f"- **Blood:** {tools['blood']}, with `{options(flags, 'blood')}`",
        "- **Vela:** the Vela compiler at the revision above, which writes assembly. The JSON kernels are hand-written assembly. "
        f"Apple's assembler, {tools['assembler']}, and Apple's linker finish the program. It contains no compiled C."])


def judging(search, one):
    """Return the function that judges two reports, and the builds of the rivals in the search."""
    compare = verdict.native().compare
    used = builds(search, {**one["machine"]["flags"], "compiler": shlex.join(one["machine"]["cxx"])}) if search else {}
    # Judge a rival as if its fastest build had been measured.
    factors = {name: 1 / gap for lang, (_, _, gap) in used.items() for name in NAMES if name.split("-")[0] == lang}

    def judge(data, ours, rivals, clock="cpu_ns"):
        return verdict.judge(data, compare, clock, ours, rivals, factors)

    return judge, used


def fill(one, two, more=None, search=None, folder="FOLDER", numbers=None, controls=None, small=None, broken=None):
    """Return the value of every placeholder."""
    reports = [one, two]
    every = [*reports, *(numbers or ()), *(small or ()), *(more or ()), *(controls or ())]
    values = {**conditions(every, TURNS), **machine(one), "folder": folder, "clock": clock(every),
              "warmup": warmup([*reports, *(numbers or ()), *(controls or ())])}
    if controls:
        opened = list(first_places(controls).values())
        values["places"] = (f"{len(opened) - opened.count(0)} of its {len(opened)} programs came first in {min(n for n in opened if n)} or "
                            f"{max(opened)} of the {TURNS} turns and {opened.count(0)} never did.")
        others = {n for pair in (reports, numbers, more) if pair for n in first_places(pair).values()}
        if len(others) == 1:
            values["places"] += f" In the tables with four programs, each came first {others.pop()} times."
        if small:
            values["places"] += f" With the small documents, it was {' or '.join(sorted({str(n) for n in first_places(small).values()}))} times."
    return {**values, **sections(one, two, more, search, numbers, controls, small, broken)}


def sections(one, two, more=None, search=None, numbers=None, controls=None, small=None, broken=None):
    """Return the tables and the sentences that depend on results."""
    reports, values = [one, two], {}
    if any(r["binaries_sha256"][name] != one["binaries_sha256"][name] for group in (reports, numbers, small, more, controls) for r in group or ()
           for name in ("vela", *RIVALS)):
        raise ValueError("every run needs the same programs as the public files")
    judge, used = judging(search, one)
    notes = [f"**In a later search, the {RIVALS[lang]} build used here, `{name}`, was {(gap - 1) * 100:.1f}% slower than `{fastest}`.** "
             f"So every verdict and ratio against {RIVALS[lang]} on this page counts its times as lower by that gap. The times "
             "themselves are shown as measured." for lang, (name, fastest, gap) in used.items() if gap > 1]
    public = judge(reports, "vela", list(RIVALS))
    values.update(headline=headline(reports, public, FILES), compilers=compilers(one),
                  public="\n\n".join([results(reports, public, FILES), *notes]),
                  variants_file="- [variants.json](variants.json) holds the search for rival builds.\n" if search else "")
    if controls:
        whole = judge(controls, "vela-each", [f"{r}-kernel" for r in RIVALS])[GSOC]
        parse = judge(controls, "vela-parse-each", [f"{r}-parse" for r in RIVALS])[GSOC]
        lanes = judge(controls, "vela", [f"{r}-lanes" for r in RIVALS])[GSOC]
        groups = [("Public workload", reports, "vela", public[GSOC]), ("8 lanes", controls, "vela", lanes),
                  ("`hash.s`, UTF-8 every pass", controls, "vela-each", whole),
                  ("Parse only, UTF-8 every pass", controls, "vela-parse-each", parse)]
        values["gsoc"] = grid(["GSoC, CPU ms", "Vela", *RIVALS.values(), *(f"vs {r}" for r in RIVALS.values())],
                              [[title, pair(medians(data, GSOC, ours, "cpu_ns")),
                                *(pair(medians(data, GSOC, r, "cpu_ns")) for r in cells), *map(describe, cells.values())]
                               for title, data, ours, cells in groups])
        values["claim"] = claim(whole, parse, public[GSOC])
        first, *others = values["headline"].split("\n")
        values["headline"] = "\n".join([first + hash_note(whole, public[GSOC]), *others])
        values["utf8"] = grid(["Document, cycles in millions", "Checked once", "Checked every pass", "Added"],
                              [[title, pair(a), pair(b), pair([(y / x - 1) * 100 for x, y in zip(a, b)], 0) + "%"]
                               for file, title in FILES.items()
                               for a, b in [[medians(controls, file, n, "cycles") for n in ("vela", "vela-each")]]])
        values["controls"] = grid(["Program", *FILES.values()],
                                  [[NAMES[n], *(pair(medians(controls, file, n, "cycles")) for file in FILES)]
                                   for n in NAMES if n in controls[0]["commands"]])
    if numbers:
        judged = judge(numbers, "vela", list(RIVALS))
        values["numbers_headline"] = headline(numbers, judged, NUMBERS)
        values["numbers"] = results(numbers, judged, NUMBERS)
        values["number_passes"] = str(numbers[0]["rows"]["doubles.json"]["passes"])
    if small:
        values.update(small_rows(small, judge))
    if more:
        values["extended"] = extended(more, judge)
    if broken:
        if any(broken["binaries_sha256"]["stream"][name] != one["binaries_sha256"][name] for name in ("vela", *RIVALS)):
            raise ValueError("the malformed documents went to other programs")
        values.update(broken=long_documents(broken), broken_count=str(broken["documents"]), broken_valid=str(broken["valid"]), broken_seconds=str(broken["seconds"]))
    if search:
        values["search"] = searched(search, used)
    else:
        values["search"] = (
            "An earlier search over compilers, optimization levels and link-time modes chose these settings. We did not keep "
            "its samples, so we do not claim that they are the best ones.\n\n" + "\n".join(
                f"- {name}: `{options(one['machine']['flags'], lang)}`" for lang, name in RIVALS.items()))
    return values


def render(values, template="report.md"):
    """Fill a page. A value that is not there yet stays visible as {{name}}."""
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values.get(m[1], m[0]), (HERE / template).read_text())


def newer(folder, later, rivals, these, last=""):
    """Point from an older page to later runs, and to the last ones as well, once these exist."""
    beside = folder.resolve().parent
    if not (beside / later / "small-one.json").exists():
        return ""
    again = f" The [fourth runs](../{last}/README.md) did that again." if last and (beside / last / "small-one.json").exists() else ""
    return f"**[Later runs](../{later}/README.md) measured a newer Vela against {rivals}.**{again} This page keeps the results of {these}.\n\n"


def finish(folder, page, check):
    """Write README.md, or compare it with the samples."""
    left = sorted(set(re.findall(r"\{\{(\w+)\}\}", page)))
    if check:
        if left or page != (folder / "README.md").read_text():
            sys.exit("README.md does not match the samples")
        print("README.md matches the samples")
    else:
        (folder / "README.md").write_text(page)
        print("wrote README.md" + (", still missing " + ", ".join(left) if left else ""))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    def load(name):
        path = args.folder / name
        return json.loads(path.read_text()) if path.exists() else None

    def both(kind):
        found = [load(f"{kind}-{n}.json") for n in ("one", "two")]
        return found if all(found) else None

    found = fill(load("one.json"), load("two.json"), both("extended"), load("variants.json"),
                 f"bench/results/{args.folder.resolve().name}", both("numbers"), both("controls"), both("small"), load("broken.json"))
    found["doubts"] = doubts(load("variants.json"))
    found["newer"] = newer(args.folder, "v0.9-mac-json-short", "the same rivals", "the first official runs")
    found["background"] = background((args.folder / "conditions.txt").read_text(), load("one.json")["machine"])
    finish(args.folder, render(found), args.check)
