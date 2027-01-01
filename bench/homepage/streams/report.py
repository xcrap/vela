"""Write the Apple Silicon results page from saved reports.

usage: report.py FOLDER [--check]

FOLDER holds one.json and two.json from `controls.py --table`, numbers-one.json
and numbers-two.json from the same command with `--numbers`, extended-one.json
and extended-two.json from `run.py --extended --wall`, and variants.json from
`variants.py --json`. The text lives in report.md. Every number and every
sentence that depends on the outcome comes from the samples, so a loss cannot
keep the words of a win. --check compares README.md with the samples instead of
writing it.
"""
import argparse
import json
from pathlib import Path
import re
import statistics
import sys

import verdict

HERE = Path(__file__).resolve().parent
RIVALS = {"blood": "Blood", "rust": "Rust", "simdjson": "simdjson"}
FILES = {"gsoc-2018.json": "GSoC", "canada.json": "Canada", "citm_catalog.json": "CITM"}
NUMBERS = {"doubles.json": "Doubles", "exponents.json": "Exponents", "science.json": "Science", "integers.json": "Integers"}
GSOC = "gsoc-2018.json"
# Turns of every published run, fixed on 1 January 2027 before the first one.
# A run that stopped early or went on for longer is not accepted.
TURNS = 24
# The build settings that matter for each rival.
KEYS = {"simdjson": ["cxx"], "rust": ["rustflags", "cargo"], "blood": ["blood", "blood_cpu"]}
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
    return f"{cell['verdict']}, {times(ratios)}"


def headline(reports, judged, files):
    """Judge Vela against the fastest rival of every file."""
    lines = []
    for file, title in files.items():
        fastest = min(RIVALS, key=lambda r: sum(medians(reports, file, r, "cpu_ns")))
        cells = judged[file]
        lost = [f"{RIVALS[r]} ({times(cells[r]['ratios'])} the CPU time)" for r in RIVALS if cells[r]["verdict"] == "loss"]
        open_ = [RIVALS[r] for r in RIVALS if cells[r]["verdict"] == "inconclusive"]
        if not lost and not open_:
            lines.append(f"- **{title}:** Vela wins against all three. It uses {percent(cells[fastest]['ratios'])} "
                         f"less CPU time than {RIVALS[fastest]}, the fastest rival.")
        else:
            parts = ([f"loses to {listed(lost)}"] if lost else []) + \
                    ([f"has no clear lead over {listed(open_)}"] if open_ else [])
            lines.append(f"- **{title}:** Vela {' and '.join(parts)}.")
    return "\n".join(lines)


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


def results(reports, judged, files):
    """The four public programs on some files, with a verdict for each rival."""
    return grid(["Document, CPU ms", "Vela", *RIVALS.values(), *(f"vs {r}" for r in RIVALS.values())],
                [[title, *(pair(medians(reports, file, n, "cpu_ns")) for n in ("vela", *RIVALS)),
                  *(describe(judged[file][r]) for r in RIVALS)] for file, title in files.items()])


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
    for file in judged:
        if reason := reports[0]["rows"][file].get("unsupported", {}).get("vela"):
            text += (f"\n\nVela cannot read {file} and loses that row to all three. `readFile` stops at 16 MiB and reports "
                     f"\"{reason}\". The stream just below that size is a separate row.")
    return text


def fill(one, two, more=None, search=None, folder="FOLDER", numbers=None):
    """Return the value of every placeholder."""
    reports = [one, two]
    for r in (*reports, *(numbers or ()), *(more or ())):
        found = {len(n) for row in r["rows"].values() for samples in row["counters"].values() for n in samples.values()}
        notes = {len(row[key]) for row in r["rows"].values() for key in ("load_1m", "started")}
        if r["rounds"] != TURNS or found != {TURNS} or notes != {TURNS}:
            raise ValueError(f"every run needs {TURNS} complete turns with their times and load averages")
    starts = [[t for row in r["rows"].values() for t in row["started"]] for r in (*reports, *(numbers or ()), *(more or ()))]
    if any(max(first) >= min(second) for first, second in zip(starts[::2], starts[1::2])):
        raise ValueError("the second run has to start after the first one has finished")
    compare = verdict.native().compare

    def judge(data, ours, rivals, clock="cpu_ns"):
        return verdict.judge(data, compare, clock, ours, rivals)

    public = judge(reports, "vela", list(RIVALS))
    whole = judge(reports, "vela-each", [f"{r}-kernel" for r in RIVALS])[GSOC]
    parse = judge(reports, "vela-parse-each", [f"{r}-parse" for r in RIVALS])[GSOC]
    lanes = judge(reports, "vela", [f"{r}-lanes" for r in RIVALS])[GSOC]
    loads = [n for r in (*reports, *(numbers or ()), *(more or ())) for row in r["rows"].values() for n in row["load_1m"]]
    names = [n for n in NAMES if n in one["commands"]]
    groups = [("Public workload", "vela", public[GSOC]), ("8 lanes", "vela", lanes),
              ("`hash.s`, UTF-8 every pass", "vela-each", whole), ("Parse only, UTF-8 every pass", "vela-parse-each", parse)]
    values = {
        "turns": str(one["rounds"]),
        "machine": f"an {one['machine']['cpu']} with macOS {one['machine']['macos']}",
        "tools": listed([one["tools"]["blood"].split("\n")[0], one["tools"]["rust"].split(" (")[0],
                         f"simdjson {one['simdjson']}"]),
        "revision": one["revision"][:7],
        "headline": headline(reports, public, FILES),
        "public": results(reports, public, FILES),
        "gsoc": grid(["GSoC, CPU ms", "Vela", *RIVALS.values(), *(f"vs {r}" for r in RIVALS.values())],
                     [[title, pair(medians(reports, GSOC, ours, "cpu_ns")),
                       *(pair(medians(reports, GSOC, r, "cpu_ns")) for r in cells), *map(describe, cells.values())]
                      for title, ours, cells in groups]),
        "claim": claim(whole, parse, public[GSOC]),
        "utf8": grid(["Document, cycles in millions", "Checked once", "Checked every pass", "Added"],
                     [[title, pair(a), pair(b), pair([(y / x - 1) * 100 for x, y in zip(a, b)], 0) + "%"]
                      for file, title in FILES.items()
                      for a, b in [[medians(reports, file, n, "cycles") for n in ("vela", "vela-each")]]]),
        "controls": grid(["Program", *FILES.values()],
                         [[NAMES[n], *(pair(medians(reports, file, n, "cycles")) for file in FILES)] for n in names]),
        "load": f"{min(loads):.0f} to {max(loads):.0f}",
        "from": min(map(min, starts)).replace("T", " ")[:16],
        "to": max(map(max, starts)).replace("T", " ")[:16],
        "folder": folder,
        "variants_file": "- [variants.json](variants.json) holds the search for rival builds.\n" if search else "",
    }
    if numbers:
        if any(numbers[0]["binaries_sha256"][name] != one["binaries_sha256"][name] for name in ("vela", *RIVALS)):
            raise ValueError("the number files need the same programs as the public files")
        judged = judge(numbers, "vela", list(RIVALS))
        values["numbers_headline"] = headline(numbers, judged, NUMBERS)
        values["numbers"] = results(numbers, judged, NUMBERS)
        values["number_passes"] = str(numbers[0]["rows"]["doubles.json"]["passes"])
    if more:
        values["extended"] = extended(more, judge)
    if search:
        rows = []
        for lang, found in search.items():
            compiler, flags = found["flags"][found["order"][0]]
            used = one["machine"]["flags"]
            if compiler or any(flags[key] != used[key] for key in KEYS[lang]):
                raise ValueError(f"the comparison does not use the fastest {lang} build, {found['order'][0]}")
            for name in found["order"]:
                mid = [statistics.median(found["cycles"][file][name]) / 1e6 for file in FILES]
                rows.append([f"{RIVALS[lang]} {name}", *(f"{n:.1f}" for n in mid), f"{found['relative'][name]:.3f}"])
                trials = len(found["cycles"][GSOC][name])
        values["search"] = (
            f"Cycles are in millions, medians of {trials} alternating trials on the three files above. The last column is the "
            "geometric mean over the files, relative to the fastest build of each. We use the first setting of each rival "
            "everywhere.\n\n" + grid(["Build", *FILES.values(), "Relative"], rows))
    else:
        values["search"] = (
            "An earlier search over compilers, optimization levels and link-time modes chose these settings. We did not keep "
            "its samples, so we do not claim that they are the best ones.\n\n" + "\n".join(
                f"- {name}: `{' '.join(x for key in KEYS[lang] for x in ([flags[key]] if isinstance(flags[key], str) else flags[key]))}`"
                for lang, name in RIVALS.items() for flags in [one["machine"]["flags"]]))
    return values


def render(values):
    """Fill the page. A value that is not there yet stays visible as {{name}}."""
    return re.sub(r"\{\{(\w+)\}\}", lambda m: values.get(m[1], m[0]), (HERE / "report.md").read_text())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()

    def load(name):
        path = args.folder / name
        return json.loads(path.read_text()) if path.exists() else None

    more = [load("extended-one.json"), load("extended-two.json")]
    numbers = [load("numbers-one.json"), load("numbers-two.json")]
    page = render(fill(load("one.json"), load("two.json"), more if all(more) else None, load("variants.json"),
                       f"bench/results/{args.folder.resolve().name}", numbers if all(numbers) else None))
    left = sorted(set(re.findall(r"\{\{(\w+)\}\}", page)))
    if args.check:
        if left or page != (args.folder / "README.md").read_text():
            sys.exit("README.md does not match the samples")
        print("README.md matches the samples")
    else:
        (args.folder / "README.md").write_text(page)
        print("wrote README.md" + (", still missing " + ", ".join(left) if left else ""))
