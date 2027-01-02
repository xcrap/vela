"""Write the page with the fourth set of official runs on Apple Silicon.

usage: fourth.py FOLDER [--check]

FOLDER holds the reports of rerun.py for the newest Vela. The page shows them
beside the third official runs, which stay as they are. The groups, their turns
and orders, the rivals and all rules for a verdict are those of third.py, and
so is most of the code. The transforms are left out, and the record filter as
well if its Vela program is still the published one. The text lives in
fourth.md.
"""
import argparse
import json
from pathlib import Path
import statistics
import sys

# report puts bench/ on the path, where latin is.
import report
import build
import pages
import short
import third
from report import RIVALS, grid, listed, medians, pair
from third import BEFORE, CONTROL, name  # noqa: F401, rerun.py takes them from here

FOLDER = "v0.9-mac-json-third"
# The published runs that each group is shown beside, in the order of the runs.
PREVIOUS = dict.fromkeys(("small", "values", "filter", "public", "numbers"), FOLDER)
TURNS = {kind: third.TURNS[kind] for kind in PREVIOUS}
EXPECTED = {kind: third.EXPECTED[kind] for kind in PREVIOUS}
THEN = "third runs"
# Vela's hash code in the third runs, whose reports do not record it.
HASH = "4dbfc4eb06acffb6b775204668a39ce8d05bb6269691c65fd9848d7c94d671ed"
# A process is slow if it needs this much more than the lower quartile of its run.
# A program has two speeds if this many of its processes are slow in one run.
SLOW, OFTEN = 1.12, 3


def groups():
    """Return the groups to measure. The record filter needs another Vela program than the published one."""
    old = json.loads((build.ROOT / "bench/results" / FOLDER / "filter-one.json").read_text())["builds"]["vela"]["source_sha256"]
    changed = build.digest(build.HERE.parent / "cli.vel") != old
    return [kind for kind in TURNS if kind != "filter" or changed]


def slow(cycles):
    """Return the samples of one run that belong to a slower state, and the others."""
    limit = SLOW * sorted(cycles)[len(cycles) // 4]
    return [n for n in cycles if n > limit], [n for n in cycles if n <= limit]


def speeds(before, now):
    """List every program that ran at two speeds on a short document, in either set."""
    names = {"vela-small": "Vela", **RIVALS, BEFORE: f"Vela of the {THEN}, in the same turns"}
    rows = []

    def describe(reports, file, n):
        """Return the counts of both runs and how much more the slow processes needed."""
        found = [slow(r["rows"][file]["counters"][n]["cycles"]) for r in reports]
        counts = [len(more) for more, _ in found]
        more, less = ([n for run in found for n in run[k]] for k in (0, 1))
        cost = f", {statistics.median(more) / statistics.median(less) - 1:+.0%} cycles" if max(counts) >= OFTEN else ""
        return max(counts) >= OFTEN, f"{pair(counts, 0)}{cost}"

    for kind in ("small", "values"):
        if len(now.get(kind, ())) < 2:
            continue
        title = short.brief(short.titles(kind, now[kind][0]))
        for file in now[kind][0]["rows"]:
            for n, program in names.items():
                # The older program of the third runs was the one of the second runs.
                sets = [describe(rs, file, n) if n in rs[0]["rows"][file]["counters"] and not (n == BEFORE and rs is before[kind]) else None
                        for rs in (before[kind], now[kind])]
                if any(found and found[0] for found in sets):
                    rows.append([title[file], program, *(found[1] if found else "" for found in sets)])
    if not rows:
        return "No program ran at two speeds, in either set."
    return grid(["Document", "Program", f"Slow processes, {THEN}", "Slow processes, now"], rows)


def memory(before, now):
    """Compare the largest memory of the filter programs."""
    def peak(reports, file, n):
        return pair(medians(reports, file, n, "peak_rss")) if "peak_rss" in reports[0]["rows"][file]["median"][n] else ""

    return grid(["Document", "Document, MB", f"Vela, {THEN}", "Vela, now", "Rust, now", "Blood, now"],
                [[f"`{file[len('filter-'):-len('.json')]}`", f"{row['bytes'] / 1e6:.1f}", peak(before, file, "vela"), *(peak(now, file, n) for n in ("vela", "rust", "blood"))]
                 for file, row in now[0]["rows"].items()])


def sources(now):
    """Return whether the hash code and the filter program differ from those of the third runs, and refuse a mixture."""
    found = {tuple(r["source_sha256"][name] for name in ("hash.s", "cli.vel")) for reports in now.values() for r in reports}
    if len(found) != 1:
        raise ValueError("the new runs need the same sources")
    return found.pop()


def fill(before, now, text, broken, search, folder, transform):
    """Return the value of every placeholder. transform is the hash of the published Vela transforms."""
    code, program = sources(now)
    newer = {"hash": code != HASH, "filter": program != before["filter"][0]["builds"]["vela"]["source_sha256"]}
    if "filter" in now and (not newer["filter"] or any(r["builds"]["vela"]["source_sha256"] != program for r in now["filter"])):
        raise ValueError("the record filter needs its new Vela program")
    values = third.fill(before, None, now, text, broken, None, search, folder, sys.modules[__name__])
    full = len(now.get("filter", ())) == 2
    values.update(
        published_revision=before["small"][0]["revision"][:7],
        speeds=speeds(before, now),
        files=listed([f"`{kind}`" for kind in now if kind != "public"]),
        transforms="Their Vela program is byte for byte that of the third runs." if broken["binaries_sha256"]["minify"]["vela"] == transform else
        "Their Vela program has changed as well, because it shares code with the others. So the results of the third runs are those of an older program.",
        hash_change="\n- **Hash of keys and strings:** Up to seven strings have a loop of their own. For more short strings, Vela only computes as many groups of 16 "
        "as there are, and before it always computed four. It also builds its tables in fewer steps after each other." if newer["hash"] else "",
        hash_control="They use Vela's hash code from before this change." if newer["hash"] else "This code has not changed since.",
        filter_change="\n- **Record filter:** We changed the Vela program itself. [Its section](#record-filter) says how." if newer["filter"] else "")
    if full:
        values["filter"] += "\n\n" + "\n\n".join([
            values["checks"], "Losses to a program that checks less still count as losses.",
            "The largest memory of a whole process in MB, the median of each run. It decides nothing:", memory(before["filter"], now["filter"])])
    values["filter_program"] = (
        "**The Vela program is not the one of the published runs.** Two things are new:\n\n"
        "- It reads up to 4,096 records at a time into one buffer, with the new function `json.streamRows`. The published program reserved room for as many "
        "records as a document of this size can hold, and it fails without a message on documents above 79,691,756 bytes.\n"
        "- It puts the digits of every match into one buffer and writes that once. The published program made a string for each match and wrote up to 128 "
        "lines at a time.\n\n"
        "Both check the whole document before they print anything, and the output is the same. So a difference between the two sets comes from the program as "
        "well as from the JSON library. The rivals are unchanged."
        if newer["filter"] else
        "A new version of the Vela program was not ready before these runs, so we left this group out before the first of them.")
    return values


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    beside = args.folder.resolve().parent
    found = fill(third.published(beside, PREVIOUS), third.load(args.folder, TURNS), (args.folder / "conditions.txt").read_text(),
                 json.loads((args.folder / "broken.json").read_text()), json.loads((beside / short.FIRST / "variants.json").read_text()),
                 f"bench/results/{args.folder.resolve().name}", json.loads((beside / FOLDER / "transforms-one.json").read_text())["binaries_sha256"]["vela"])
    report.finish(args.folder, report.render(found, "fourth.md"), args.check)
