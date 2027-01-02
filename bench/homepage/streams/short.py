"""Write the page with the second set of official runs on Apple Silicon.

usage: short.py FOLDER [--check]

FOLDER holds the reports of rerun.py for a newer version of Vela. The first
official runs in v0.9-mac-json-streams beside it stay as they are, and the page
shows both. The rivals have to be the same programs, on the same documents. A
group without two complete runs gets no verdict, and the page names it. The
text lives in short.md.
"""
import argparse
import json
from pathlib import Path
import re
import statistics

# report puts bench/ on the path, where latin is.
import report
import latin
from report import RIVALS, describe, grid, listed, medians, pair, times

FIRST = "v0.9-mac-json-streams"
# Turns of every run, fixed on 2 January 2027 before the first one of this set.
# Each is a multiple of a complete order, for 5, 4 and 21 programs, and 6 with single values.
TURNS = {"small": 30, "public": 24, "numbers": 24, "values": 30, "extended": 24, "controls": 42}
OURS = {"small": "vela-small", "values": "vela-small"}
TITLES = {"small": "Small documents", "public": "Public files", "numbers": "Number files", "values": "Single values", "extended": "More documents",
          "controls": "Controls"}
JUDGED = [kind for kind in TITLES if kind != "controls"]
VALUES = {"value-true.json": "`true`", "value-integer.json": "`48213`", "value-decimal.json": "`0.1`", "value-string.json": '`"ok"`'}
BEFORE = "vela-before"
LINE = re.compile(r"(before|after) (\S+) (\S+) fseventsd (\d+):(\d\d)\.(\d\d) load .+")


def name(kind, run):
    return f"{run}.json" if kind == "public" else f"{kind}-{run}.json"


def load(folder):
    """Return {kind: its reports}, with one report for a group that is not complete."""
    found = {kind: [json.loads(path.read_text()) for run in ("one", "two") if (path := folder / name(kind, run)).exists()] for kind in TURNS}
    return {kind: reports for kind, reports in found.items() if reports}


def spans(text):
    """Return {report: (start, end, hundredths of a second that fseventsd used)} and the reports that were started and not finished."""
    done, stopped, open_ = {}, [], None
    for line in text.splitlines():
        found = LINE.fullmatch(line)
        if not found:
            raise ValueError("conditions.txt has a line that is not a reading")
        when, run, moment = found[1], found[2], found[3]
        used = 6000 * int(found[4]) + 100 * int(found[5]) + int(found[6])
        if when == "before":
            if open_:
                stopped.append(open_[0])
            open_ = run, moment, used
        else:
            if not open_ or open_[0] != run or run in done:
                raise ValueError(f"{run} finished without a start, or twice")
            done[run], open_ = (open_[1], moment, used - open_[2]), None
    return done, stopped + ([open_[0]] if open_ else [])


def seconds(start, end):
    clocks = [sum(int(n) * f for n, f in zip(re.search(r"T(\d\d):(\d\d):(\d\d)", t).groups(), (3600, 60, 1))) for t in (start, end)]
    return clocks[1] - clocks[0]


def background(text, reports):
    """Say what else ran, from the readings before and after every report."""
    done, stopped = spans(text)
    wanted = {f"{kind}-{run}": r for kind, pairs in reports.items() for run, r in zip(("one", "two"), pairs)}
    if set(done) != set(wanted):
        raise ValueError("conditions.txt needs the readings of every report, and of no other")
    for run, r in wanted.items():
        starts = [t for row in r["rows"].values() for t in row["started"]]
        if not done[run][0] <= min(starts) <= max(starts) <= done[run][1]:
            raise ValueError(f"{run} did not run between its readings")
    # Over all runs together, because the readings only have whole seconds.
    share = sum(used for *_, used in done.values()) / sum(seconds(start, end) for start, end, _ in done.values())
    return (f"fseventsd, a macOS service, used {share:.0f}% of one core while they ran. " +
            (f"These runs stopped early and started again from the beginning: {listed(stopped)}. Their first samples count for nothing. " if stopped else "No run was stopped or repeated. "))


def same(first, now):
    """Refuse a comparison that changes more than Vela."""
    for kind, reports in now.items():
        for r in reports:
            if r["revision"] != now["small"][0]["revision"]:
                raise ValueError("the new runs need one revision")
        if kind == "values":
            if any(r["binaries_sha256"][n] != now["small"][0]["binaries_sha256"][n] for r in reports for n in ("vela-small", "vela", *RIVALS)) or \
                    any(r["binaries_sha256"][BEFORE] != first["small"][0]["binaries_sha256"]["vela-small"] for r in reports):
                raise ValueError("the single values need the programs of both versions")
            continue
        old = first[kind][0]
        for r in reports:
            if any(r[key].keys() != old[key].keys() for key in ("rows", "commands", "binaries_sha256")) or \
                    any(r["inputs_sha256"][file] != old["inputs_sha256"][file] for file in r["rows"]):
                raise ValueError(f"{kind} needs the documents and the programs of the first runs")
            changed = {n for n, digest in r["binaries_sha256"].items() if digest != old["binaries_sha256"][n]}
            if any(not n.startswith("vela") for n in changed):
                raise ValueError("a rival is another program than in the first runs")
            # stream.vel does not use the kernel, so its program can stay the same.
            if not {n for n in r["binaries_sha256"] if n.startswith("vela")} - {"vela-stream"} <= changed:
                raise ValueError("these are not the programs of a newer Vela")
    last = max(t for reports in first.values() for r in reports for row in r["rows"].values() for t in row["started"])
    if last >= min(t for reports in now.values() for r in reports for row in r["rows"].values() for t in row["started"]):
        raise ValueError("the new runs come after the first ones")


def titles(kind, r):
    """Return {file: name for a table}."""
    if kind == "small":
        return {file: f"{report.SMALL[file]}, {row['bytes']:,} bytes" for file, row in r["rows"].items()}
    return {**report.FILES, **report.NUMBERS, **VALUES, **{file: file[:-5] for file in r["rows"] if kind == "extended"}}


def brief(title):
    """Shorten the names of a table for a list, as long as they stay different."""
    short = {file: text.split(", ")[0] for file, text in title.items()}
    return {file: text if list(short.values()).count(text) == 1 else title[file].replace(", ", " of ") for file, text in short.items()}


def cell(found):
    return describe(found) if "ratios" in found else "loss, cannot read it"


def count(judged):
    """Say how often Vela loses, leads and wins, in this order."""
    found = [c["verdict"] for cells in judged.values() for c in cells.values()]
    parts = [f"{words} {found.count(verdict)}" for verdict, words in
             (("loss", "loses"), ("inconclusive", "has no clear lead in"), ("win", "wins")) if verdict in found]
    return f"{listed(parts)} of {len(found)}"


def summary(label, judged, before, title, rivals=RIVALS, then="first runs"):
    """Count the results of one group, and name every comparison that Vela does not win."""
    title = brief(title)
    lines = [f"- **{label}:** Vela {count(judged)} comparisons. " +
             (f"In the {then}, it {count(before).replace('loses', 'lost').replace('has no', 'had no').replace('wins', 'won')}." if before else
              f"These were not in the {then}.")]
    for verdict, words in (("loss", "Loses to"), ("inconclusive", "No clear lead over")):
        for r, rival in rivals.items():
            found = [f"{title[file]} ({times(cells[r]['ratios']) if 'ratios' in cells[r] else 'cannot read it'})"
                     for file, cells in judged.items() if r in cells and cells[r]["verdict"] == verdict]
            if found:
                lines.append(f"  - {words} {rival}: {listed(found)}")
    return "\n".join(lines)


def changes(pairs):
    """List every verdict that differs between the two sets, worse ones first."""
    rank = ["win", "inconclusive", "loss"]
    words = {"win": "win", "inconclusive": "no clear lead", "loss": "loss"}
    lines = []
    for word, worse in (("Worse", True), ("Better", False)):
        found = []
        for r, rival in RIVALS.items():
            moved = [f"{brief(title)[file]} (from {words[before[file][r]['verdict']]} to {words[cells[r]['verdict']]})"
                     for judged, before, title in pairs for file, cells in judged.items()
                     if cells[r]["verdict"] != before[file][r]["verdict"]
                     and (rank.index(cells[r]["verdict"]) > rank.index(before[file][r]["verdict"])) == worse]
            if moved:
                found.append(f"  - Against {rival}: {listed(moved)}")
        lines.append(f"- **{word}:**" + ("\n" + "\n".join(found) if found else " none"))
    return "\n".join(lines)


def compared(kind, now, old, judged, before, title, then="first runs"):
    """Show the verdicts and the times of both sets side by side."""
    ours, unit = OURS.get(kind, "vela"), 1e6 if kind in OURS else 1

    def cost(reports, file, program):
        if program not in reports[0]["rows"][file]["median"]:
            return "cannot read it"
        return pair([n * unit for n in medians(reports, file, program, "cpu_ns")])

    def itself(file):
        if any(ours not in rs[0]["rows"][file]["median"] for rs in (now, old)):
            return ""
        return shift([b / a for a, b in zip(medians(old, file, ours, "cpu_ns"), medians(now, file, ours, "cpu_ns"))])

    return "\n\n".join([
        grid(["Document", *(f"vs {r}, {when}" for r in RIVALS.values() for when in (then, "now"))],
             [[title[file], *(cell(found[file][r]) for r in RIVALS for found in (before, judged))] for file in judged]),
        f"Medians of the CPU time in {'ns' if kind in OURS else 'ms'}, for run one and run two of each set:",
        grid(["Document", *(f"{r}, {when}" for r in ("Vela", *RIVALS.values()) for when in (then, "now")), "Vela against itself"],
             [[title[file], *(cost(rs, file, n) for n in (ours, *RIVALS) for rs in (old, now)), itself(file)] for file in judged])])


def shift(ratios):
    """The change of a time in percent, with its sign."""
    return " / ".join(f"{100 * (n - 1):+.0f}%" for n in ratios)


def drift(first, now):
    """Say how far the times of the unchanged rivals moved between the sets."""
    moved = []
    for kind, reports in now.items():
        if kind not in first or len(reports) < 2:
            continue
        for file, row in reports[0]["rows"].items():
            for r in row["median"]:
                if not r.startswith("vela"):
                    a, b = (statistics.mean(medians(rs, file, r, "cpu_ns")) for rs in (first[kind], reports))
                    moved.append(b / a - 1)
    return (f"The rivals are the same programs as before. Their CPU time differs between the two sets by {statistics.median(map(abs, moved)):.1%} in the "
            f"median and by at most {max(map(abs, moved)):.1%}. That is how much the Mac alone can change a time.")


def single_values(now, judged):
    rows = []
    for file in judged:
        new, old = (medians(now, file, n, "cpu_ns") for n in ("vela-small", BEFORE))
        rows.append([VALUES[file], *(pair([n * 1e6 for n in medians(now, file, n_, "cpu_ns")]) for n_ in ("vela-small", *RIVALS, BEFORE)),
                     *(describe(judged[file][r]) for r in RIVALS), shift([b / a for a, b in zip(old, new)])])
    return grid(["Value, CPU ns", "Vela", *RIVALS.values(), "Vela of the first runs", *(f"vs {r}" for r in RIVALS.values()), "Vela against itself"], rows)


def missing(now):
    """Name every group without a verdict."""
    gone = [TITLES[k].lower() for k in TURNS if k not in now]
    half = [TITLES[k].lower() for k, reports in now.items() if len(reports) < 2]
    return "".join([f"We did not run these groups again: {listed(gone)}. " if gone else "",
                    f"These have only one run, which is not enough for a verdict: {listed(half)}. " if half else ""])


def fill(first, now, text, broken, search, folder):
    """Return the value of every placeholder."""
    if len(now.get("small", ())) < 2 or len(now.get("public", ())) < 2:
        raise ValueError("the page needs both runs of the small documents and of the public files")
    same(first, now)
    every = [(kind, r) for kind, reports in now.items() for r in reports]
    full = {kind: reports for kind, reports in now.items() if len(reports) == 2}
    one = now["public"][0]
    judge, used = report.judging(search, one)
    for kind, reports in now.items():
        if len(reports) < 2:
            report.conditions(reports, TURNS[kind])
    values = {**report.conditions([r for pairs in full.values() for r in pairs], [TURNS[kind] for kind in full for _ in (1, 2)]),
              **report.machine(one), "folder": folder, "clock": report.clock([r for _, r in every]), "background": background(text, now),
              "drift": drift(first, now), "missing": missing(now), "first_revision": first["public"][0]["revision"][:7]}
    for kind, reports in now.items():
        for r in reports:
            if r["order"] != latin.orders(list(r["commands"]), TURNS[kind]):
                raise ValueError(f"the order of {kind} is not balanced")
    lines, pairs = [], []
    for kind in JUDGED:
        if kind not in full:
            values[kind] = "This group has no two new runs. The [first runs](../" + FIRST + "/README.md) have their own results for it." \
                if kind != "values" else "We did not run this group."
            continue
        title, ours = titles(kind, full[kind][0]), OURS.get(kind, "vela")
        judged = judge(full[kind], ours, list(RIVALS))
        before = judge(first[kind], ours, list(RIVALS)) if kind in first else None
        lines.append(summary(TITLES[kind], judged, before, title))
        if before:
            pairs.append((judged, before, title))
            values[kind] = compared(kind, full[kind], first[kind], judged, before, title)
        else:
            values[kind] = single_values(full[kind], judged)
    values.update(summary="\n".join(lines), changes=changes(pairs))
    found = report.sections(*full["public"], search=search, controls=full.get("controls"), small=full["small"], broken=broken)
    values.update({key: found[key] for key in ("compilers", "broken", "broken_count", "broken_valid", "small_cycles", "small_passes", "broken_seconds")})
    values["controls"] = controls(found) if "controls" in full else (
        "We have no two new runs of the controls. [Those of the first runs](../" + FIRST + "/README.md#where-the-gsoc-result-comes-from) show "
        "where the lead on GSoC comes from.")
    values["slower"] = "".join(f" Our search found a faster build for {RIVALS[lang]} later, so each verdict counts its times as {(gap - 1) * 100:.1f}% lower."
                               for lang, (_, _, gap) in used.items() if gap > 1)
    return values


def controls(found):
    return "\n\n".join([found["headline"].split("\n")[0], found["gsoc"], found["claim"],
                        "What Vela costs if it checks UTF-8 in every pass, as the rivals do:", found["utf8"],
                        "All programs, median cycles in millions:", found["controls"]])


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    beside = args.folder.resolve().parent / FIRST
    found = fill(load(beside), load(args.folder), (args.folder / "conditions.txt").read_text(), json.loads((args.folder / "broken.json").read_text()),
                 json.loads((beside / "variants.json").read_text()), f"bench/results/{args.folder.resolve().name}")
    found["newer"] = report.newer(args.folder, "v0.9-mac-json-third", "the same rivals", "the second official runs", "v0.9-mac-json-fourth")
    report.finish(args.folder, report.render(found, "short.md"), args.check)
