"""Write the result pages of the record filter and of the JSON transforms.

usage: pages.py filter FOLDER [--check]
       pages.py transforms FOLDER [--check]

FOLDER holds filter-one.json and filter-two.json from filters.py, or
transforms-one.json and transforms-two.json from ../json/run.py on a Mac, with
malformed.json from malformed.py. The text lives in filter.md and transforms.md.
As on the stream page, every number and every sentence that depends on the
outcome comes from the samples.
"""
import argparse
import json
from pathlib import Path
import statistics

import report
from report import describe, grid, listed, medians, pair
import verdict

# Turns of every published run, fixed on 1 January 2027 before the first one.
TURNS = {"filter": 24, "transforms": 20}
FILTERS = {"rust": "Rust", "rust-lto": "Rust with LTO", "blood": "Blood", "blood-lto": "Blood with LTO"}
TRANSFORMS = {
    "quote": {"rust": "Rust", "blood": "Blood", "simdjson": "simdjson", "simdjson loop": "simdjson, one by one"},
    "filter": {"rust raw": "Rust, raw", "rust typed": "Rust, typed", "blood raw": "Blood, raw", "blood typed": "Blood, typed",
               "simdjson dom": "simdjson DOM"},
    "minify": {"rust": "Rust", "blood doc": "Blood document", "blood pull": "Blood Pull", "simdjson parse + minify": "simdjson"},
}
# These check less of their input. They are shown but decide nothing.
PARTIAL = {"simdjson on-demand": "simdjson On-Demand", "simdjson minify": "`simdjson::minify`"}
GAPS = {"simdjson on-demand": "does not check the contents of fields that it does not read",
        "simdjson minify": "does not validate and accepts invalid documents"}


def judge(reports, rivals):
    return verdict.judge(reports, verdict.native().compare, "cpu_ns", "vela", list(rivals))


def checks(found):
    """Say which malformed documents each program accepts."""
    total, accepted = len(found["documents"]), found["accepted"]
    lines = []
    for name, title in (("vela", "Vela"), ("rust", "Rust"), ("blood", "Blood")):
        taken = accepted[name]
        if name != "vela" and accepted[f"{name}-lto"] != taken:
            raise ValueError(f"the two {title} builds differ in what they accept")
        text = {"vela": "**Vela** validates the whole document and checks its UTF-8.",
                "rust": "**The Rust port only finds where values end.** It never checks UTF-8.",
                "blood": "**Blood** reads every record with its own parser."}[name]
        lines.append(f"- {text} It " + (f"accepts {len(taken)} of our {total} malformed documents: {listed(taken)}." if taken
                                        else f"rejects all {total} of our malformed documents."))
    return "\n".join(lines)


def programs(report):
    """Say how each program was built. The report holds the full hashes."""
    rows = []
    for name, title in (("vela", "Vela"), *FILTERS.items()):
        built = report["builds"][name]
        if built["binary_sha256"] != report["binaries_sha256"][name]:
            raise ValueError(f"the build record does not describe {name}")
        rows.append([title, built["compiler"].split(" (")[0], f"`{built['settings']}`" if built["settings"] else "none",
                     *(f"`{built[key][:12]}`" for key in ("source_sha256", "binary_sha256"))])
    return grid(["Program", "Compiler", "Settings", "Source SHA-256", "Program SHA-256"], rows)


def filter_values(reports):
    first = reports[0]
    if first["builds"] != reports[1]["builds"]:
        raise ValueError("the runs differ in how the programs were built")
    if first["malformed"] != reports[1]["malformed"]:
        raise ValueError("the runs differ in the malformed documents that were accepted")
    if not all(first["malformed"]["accepted"][name] for name in FILTERS):
        raise ValueError("the page says that every rival accepts some malformed documents")
    values = {**report.conditions(reports, TURNS["filter"]), **report.machine(first)}
    files = {file: f"`{file[len('filter-'):-len('.json')]}`" for file in first["rows"]}
    judged = judge(reports, FILTERS)
    opened = report.first_places(reports)
    values["clock"] = report.clock(reports)
    values["places"] = (f"Each program came first in {' or '.join(sorted({str(n) for n in opened.values()}))} of the {TURNS['filter']} turns, just after the "
                        "harness had saved its report. In the median, that cost "
                        + listed([f"{title} {max(0, report.first_cost(reports, n)):.1%}" for n, title in (("vela", "Vela"), *FILTERS.items())]) + ".")
    values.update(rust=first["tools"]["rust"].split(" (")[0], blood=first["tools"]["blood"].split("\n")[0],
                  headline=report.headline(reports, judged, files, FILTERS),
                  times=report.results(reports, judged, files, FILTERS),
                  cycles=grid(["Document", "Vela", *FILTERS.values()],
                              [[title, *(pair(medians(reports, file, n, "cycles")) for n in ("vela", *FILTERS))]
                               for file, title in files.items()]),
                  checks=checks(first["malformed"]), programs=programs(first))
    return values


def rotation(names, turns):
    """The order of the official runs at be71a81c, which did not store it. It is not balanced."""
    turned = [names[turn % len(names):] + names[:turn % len(names)] for turn in range(turns)]
    return [row if turn % 2 else row[::-1] for turn, row in enumerate(turned)]


def unbalanced(reports):
    """Say how uneven the order of the transforms was, and how much a place in it mattered."""
    counts, places = {}, {}
    for r in reports:
        for case, row in r["rows"].items():
            names = list(row["counters"])
            opened = [turn[0] for turn in row["order"]]
            counts[case.split(" ", 1)[0]] = {name: opened.count(name) for name in names}
            if any(len({b for turn in row["order"] for b, a in zip(turn, turn[1:]) if a == name}) > 2 for name in names):
                raise ValueError("the page says that every program follows only two others")
            for turn, order in enumerate(row["order"]):
                for place, name in enumerate(order):
                    places.setdefault(place, []).append(row["counters"][name]["cpu_ns"][turn] / row["median"][name]["cpu_ns"] - 1)
    titles = {**TRANSFORMS["minify"], **PARTIAL}
    never = [name for name, n in counts["minify"].items() if not n]
    if "vela" not in never or len(set(counts["quote"].values())) != 1:
        raise ValueError("the page describes another order")
    return ("The order of the programs was not balanced. In the rows that remove whitespace, only "
            + listed([titles[name] for name, n in counts["minify"].items() if n]) + " ever came first. In the filter row, a program came first "
            f"{min(counts['filter'].values())} to {max(counts['filter'].values())} times, and in the quote rows {counts['quote']['vela']} times. "
            "Every program followed only two others. In the median, the CPU time in each place of a turn was within "
            f"{max(abs(statistics.median(n)) for n in places.values()):.1%} of the program's own median.")


def adapt(data):
    """Give a transform report the shape of a stream report, one row for each case."""
    rows, commands = {}, {}
    for case, found in data["cases"].items():
        samples, notes = found["samples"], found["notes"]
        commands.update(dict.fromkeys(samples))
        # Each sample has its own start. The first one of a turn stands for the turn.
        starts = list(zip(*(note["started"] for note in notes.values())))
        loads = list(zip(*(note["load_1m"] for note in notes.values())))
        rows[case] = {"bytes": found["bytes"], "counters": samples, "started": [min(turn) for turn in starts],
                      "order": found.get("order") or rotation(list(samples), len(starts)),
                      "load_1m": [max(turn) for turn in loads],
                      "median": {name: {key: statistics.median(n) for key, n in clocks.items()} for name, clocks in samples.items()}}
    return {"rows": rows, "commands": commands, "revision": data["revision"], "priority": data.get("priority"), "binaries_sha256": data["binaries_sha256"],
            "inputs_sha256": {case: found["input_sha256"] for case, found in data["cases"].items()},
            "rounds": len(next(iter(rows.values()))["started"])}


def refusals(found, hashes):
    """Say what the transform programs do with the documents of malformed.py.

    Return the text and {mode: sentence} for the modes in which a rival that
    decides a verdict did not refuse all of them.
    """
    labels, lines, slack = list(found["documents_sha256"]), [], {}
    for mode, work, less in (("filter", "Filter records", "simdjson on-demand"), ("minify", "Remove whitespace", "simdjson minify")):
        titles = {name: title.replace(",", "") for name, title in {"vela": "Vela", **TRANSFORMS[mode], less: PARTIAL[less]}.items()}
        if "blood doc" in titles:
            titles["blood doc"] = "Blood's document reader"
        programs = found["programs"][mode]
        if set(programs) != set(titles):
            raise ValueError(f"the malformed documents need every {mode} program")
        rest = {}
        for name, title in titles.items():
            row = programs[name]
            if row["sha256"] != hashes[name]:
                raise ValueError(f"{mode} {name} got the malformed documents in another build")
            if row["valid"] != "accepted":
                raise ValueError(f"{mode} {name} does not read the valid document")
            if list(row["found"]) != labels or "not run" in row["found"].values():
                raise ValueError(f"{mode} {name} did not get every malformed document")
            ends = {}
            for label, how in row["found"].items():
                if how not in ("refused", "refused after output", "aborted"):
                    ends.setdefault({"accepted": "accepts", "unfinished": "does not finish"}.get(how, how.replace("crashed", "crashes") + " on"), []).append(label)
            if ends:
                rest[name] = f"{title} " + " and ".join(
                    (f"{how} all {len(labels)} of our malformed documents" if taken == labels else
                     f"{how} {len(taken)} of our {len(labels)} malformed documents: {listed(taken)}") for how, taken in ends.items()) + "."
        if "vela" in rest:
            raise ValueError("Vela has to refuse every malformed document")
        if less not in rest:
            raise ValueError(f"the page says that {titles[less]} checks less, but it refuses every malformed document")
        sound = [title for name, title in titles.items() if name not in rest]
        lines.append(f"- **{work}:** {listed(sound)} {'refuses' if len(sound) == 1 else 'refuse'} all {len(labels)}. " + " ".join(rest.values()))
        if len(rest) > 1:
            slack[mode] = " ".join(text for name, text in rest.items() if name != less)
    return "\n".join(lines), slack


def transform_values(reports, malformed):
    reports = [adapt(r) for r in reports]
    values = {**report.conditions(reports, TURNS["transforms"]), "clock": report.clock(reports), "places": unbalanced(reports)}
    # All comparisons of equal work form one group, whatever the mode.
    names = {name: title for mode in TRANSFORMS.values() for name, title in mode.items()}
    judged = judge(reports, names)
    less = judge(reports, PARTIAL)
    values["malformed"], slack = refusals(malformed, reports[0]["binaries_sha256"])
    values["headline"] = report.headline(reports, judged, {case: case for case in judged}, names,
                                         {case: {(PARTIAL[n], GAPS[n]): cell for n, cell in cells.items()} for case, cells in less.items()},
                                         {case: slack[mode] for case in judged if (mode := case.split(" ", 1)[0]) in slack})
    for mode, rivals in TRANSFORMS.items():
        files = {case: f"`{case.split(' ', 1)[1]}`" for case in judged if case.startswith(mode + " ")}
        sizes = {case: reports[0]["rows"][case]["bytes"] for case in files}
        values[mode] = report.results(reports, judged, files, rivals, 2) + "\n\nMedian cycles for each byte of input:\n\n" + grid(
            ["Document", "Vela", *rivals.values()],
            [[title, *(pair([m * 1e6 / sizes[case] for m in medians(reports, case, n, "cycles")], 2) for n in ("vela", *rivals))]
             for case, title in files.items()])
    values["partial"] = grid(["Work", "Program", "Vela, CPU ms", "Program, CPU ms", "Vela"],
                             [[case, PARTIAL[n], pair(medians(reports, case, "vela", "cpu_ns"), 2),
                               pair(medians(reports, case, n, "cpu_ns"), 2), describe(cell)]
                              for case, cells in less.items() for n, cell in cells.items()])
    return values


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("page", choices=TURNS)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    runs = [json.loads((args.folder / f"{args.page}-{n}.json").read_text()) for n in ("one", "two")]
    if args.page == "filter":
        found = filter_values(runs)
    else:
        found = transform_values(runs, json.loads((args.folder / "malformed.json").read_text()))
    # The transform reports leave the Mac to the stream report beside them.
    streams = args.folder.resolve().parent / "v0.9-mac-json-streams"
    machine = runs[0].get("machine") or json.loads((streams / "one.json").read_text())["machine"]
    found["doubts"] = report.doubts(json.loads((streams / "variants.json").read_text()))
    found["background"] = report.background((args.folder / "conditions.txt").read_text(), machine)
    found["folder"] = f"bench/results/{args.folder.resolve().name}"
    report.finish(args.folder, report.render(found, f"{args.page}.md"), args.check)
