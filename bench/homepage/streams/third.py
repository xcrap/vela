"""Write the page with the third set of official runs on Apple Silicon.

usage: third.py FOLDER [--check]

FOLDER holds the reports of rerun.py for the newest Vela. The published runs
beside it stay as they are, and the page shows both: the second runs for the
documents that the stream programs read, and the first ones for the record
filter and the transforms, which no later set had measured. Everything else is
as in short.py. The text lives in third.md.
"""
import argparse
import json
from pathlib import Path
import sys

# report puts bench/ on the path, where latin is.
import report
import latin
import pages
import short
import verdict
from pages import FILTERS, PARTIAL, TRANSFORMS
from report import RIVALS, grid, listed, medians, pair
from short import BEFORE, OURS, name  # noqa: F401, rerun.py takes them from here

# The published runs that each group is shown beside.
PREVIOUS = {"small": "v0.9-mac-json-short", "values": "v0.9-mac-json-short", "filter": "v0.9-mac-json-filter", "transforms": "v0.9-mac-json-transforms",
            "public": "v0.9-mac-json-short", "numbers": "v0.9-mac-json-short"}
# Turns of every run, fixed on 2 January 2027 before the first one of this set,
# in the order of the runs. The transforms get at least this many, filled up to
# complete orders: 30 for quote, 24 for filter and 28 for minify.
TURNS = {"small": 30, "values": 30, "filter": 30, "transforms": 24, "public": 24, "numbers": 24}
# Expected seconds of one run, from the first two sets.
EXPECTED = {"small": 36, "values": 20, "filter": 24, "transforms": 95, "public": 15, "numbers": 13}
# The set that the stream programs are shown beside.
THEN = "second runs"
TITLES = {**short.TITLES, "filter": "Record filter", "transforms": "Transforms"}
CONTROL = pages.CONTROL
RIVAL_TRANSFORMS = {n: title for mode in TRANSFORMS.values() for n, title in mode.items()}


def groups():
    """Return the groups that rerun.py builds and measures, in order."""
    return list(TURNS)


def load(folder, kinds=TURNS):
    """Return {kind: its reports}, the transforms in the shape of a stream report."""
    found = {}
    for kind in kinds:
        paths = [folder / name(kind, run) for run in ("one", "two")]
        if reports := [json.loads(path.read_text()) for path in paths if path.exists()]:
            found[kind] = [pages.adapt(r) for r in reports] if kind == "transforms" else reports
    return found


def planned(kind, r):
    """Return {turns: the part of a report with this many}, and refuse an order that is not complete."""
    if kind != "transforms":
        if r["order"] != latin.orders(list(r["commands"]), TURNS[kind]):
            raise ValueError(f"the order of {kind} is not balanced")
        return {TURNS[kind]: r}
    parts = {}
    for case, row in r["rows"].items():
        mode = case.split(" ", 1)[0]
        programs = {"vela", *TRANSFORMS[mode], *(PARTIAL.keys() & {"filter": {"simdjson on-demand"}, "minify": {"simdjson minify"}}.get(mode, set())),
                    *([CONTROL] if mode != "quote" else [])}
        if set(row["counters"]) != programs or row["order"] != latin.complete(list(row["counters"]), TURNS[kind]):
            raise ValueError(f"{case} is not complete or not balanced")
        part = parts.setdefault(len(row["order"]), {**r, "rounds": len(row["order"]), "rows": {}})
        part["rows"][case] = row
    return parts


def same(before, now, then=THEN):
    """Refuse a comparison that changes more than Vela."""
    if len({r["revision"] for reports in now.values() for r in reports}) != 1:
        raise ValueError("the new runs need one revision")
    small = before["small"][0]["binaries_sha256"]
    for kind, reports in now.items():
        old = before[kind][0]
        for r in reports:
            if r["rows"].keys() != old["rows"].keys() or any(r["inputs_sha256"][file] != old["inputs_sha256"][file] for file in r["rows"]):
                raise ValueError(f"{kind} needs the documents of the published runs")
            ours, theirs = ({n: d for n, d in x["binaries_sha256"].items() if not n.startswith("vela")} for x in (r, old))
            if ours != theirs:
                raise ValueError("a rival is another program than in the published runs")
            if kind == "filter" and any(r["builds"][n] != old["builds"][n] for n in FILTERS):
                raise ValueError("a rival of the record filter was built in another way")
            if any(r["binaries_sha256"][n] == old["binaries_sha256"][n] for n in ("vela", "vela-small") if n in r["binaries_sha256"]):
                raise ValueError("these are not the programs of a newer Vela")
            if kind == "values" and r["binaries_sha256"][BEFORE] != small["vela-small"]:
                raise ValueError(f"the single values need the small program of the {then}")
    last = max(t for reports in before.values() for r in reports for row in r["rows"].values() for t in row["started"])
    if last >= min(t for reports in now.values() for r in reports for row in r["rows"].values() for t in row["started"]):
        raise ValueError("the new runs come after the published ones")


def changes(groups):
    """List every verdict that differs from the published runs, worse ones first."""
    rank, words = ["win", "inconclusive", "loss"], {"win": "win", "inconclusive": "no clear lead", "loss": "loss"}
    lines = []
    for word, worse in (("Worse", True), ("Better", False)):
        found = []
        for label, judged, before, title, rivals in groups:
            for r, rival in rivals.items():
                moved = [f"{short.brief(title)[file]} (from {words[before[file][r]['verdict']]} to {words[cells[r]['verdict']]})"
                         for file, cells in judged.items() if r in cells and cells[r]["verdict"] != before[file][r]["verdict"]
                         and (rank.index(cells[r]["verdict"]) > rank.index(before[file][r]["verdict"])) == worse]
                if moved:
                    found.append(f"  - {label} against {rival}: {listed(moved)}")
        lines.append(f"- **{word}:**" + ("\n" + "\n".join(found) if found else " none"))
    return "\n".join(lines)


def table(now, old, judged, before, title, rivals, extra=None, digits=1):
    """One row for each comparison, with both sets side by side. extra holds verdicts of the control."""
    head = ["Work", "Program", "CPU ms, published", "CPU ms, now", "Vela against it, published", "Vela against it, now"]
    rows = []
    for file, cells in judged.items():
        ratios = [b / a for a, b in zip(medians(old, file, "vela", "cpu_ns"), medians(now, file, "vela", "cpu_ns"))]
        rows.append([title[file], "**Vela**", *(pair(medians(rs, file, "vela", "cpu_ns"), digits) for rs in (old, now)), "", f"{short.shift(ratios)} itself",
                     *([""] if extra else [])])
        rows += [["", rivals[r], *(pair(medians(rs, file, r, "cpu_ns"), digits) for rs in (old, now)), short.cell(before[file][r]), short.cell(c),
                  *([short.cell(extra[file][r]) if file in extra else ""] if extra else [])] for r, c in cells.items()]
    return grid([*head, *(["With a UTF-8 check in every pass"] if extra else [])], rows)


def only(reports, modes):
    """Keep the rows of some modes of the transforms."""
    return [{**r, "rows": {case: row for case, row in r["rows"].items() if case.split(" ", 1)[0] in modes}} for r in reports]


def transforms(now, old, old_control, groups, lines):
    """Return the section about the transforms, and add to the lists at the top."""
    compare = verdict.native().compare
    title = {case: case for case in now[0]["rows"]}
    everyone = {**RIVAL_TRANSFORMS, **PARTIAL}

    def judge(reports, rivals, ours="vela"):
        return verdict.judge(reports, compare, "cpu_ns", ours, list(rivals))

    judged, before = (judge(rs, RIVAL_TRANSFORMS) for rs in (now, old))
    less, less_before = (judge(only(rs, ("filter", "minify")), PARTIAL) for rs in (now, old))
    # The control checks UTF-8 in every pass and joins both modes that read a document.
    checking = only(now, ("filter", "minify"))
    checked, checked_before = ({case: {**cells, **judge(rs, PARTIAL, CONTROL)[case]} for case, cells in judge(rs, RIVAL_TRANSFORMS, CONTROL).items()}
                               for rs in (checking, old_control))
    lines += [short.summary("Transforms", judged, before, title, RIVAL_TRANSFORMS, "published runs"),
              short.summary("Transforms, programs that check less", less, less_before, title, PARTIAL, "published runs"),
              short.summary("Transforms with a UTF-8 check in every pass", checked, checked_before, title, everyone, "published runs")]
    groups += [("Transforms", judged, before, title, RIVAL_TRANSFORMS), ("Transforms", less, less_before, title, PARTIAL),
               ("With a UTF-8 check in every pass, transforms", checked, checked_before, title, everyone)]
    cost = {case: [b / a for a, b in zip(medians(checking, case, "vela", "cpu_ns"), medians(checking, case, CONTROL, "cpu_ns"))] for case in checked}
    merged = [{case: {**cells, **some.get(case, {})} for case, cells in all_.items()} for all_, some in ((judged, less), (before, less_before))]
    return table(now, old, *merged, title, everyone, checked, 2) + "\n\nThe check in every pass changes Vela's CPU time by " + \
        listed(f"{short.shift(found)} for {case}" for case, found in cost.items()) + "."


def fill(before, control, now, text, broken, malformed, search, folder, plan=sys.modules[__name__]):
    """Return the value of every placeholder. plan is the module of a set, with its turns and the published runs beside it."""
    full = {kind: reports for kind, reports in now.items() if len(reports) == 2}
    if "small" not in full:
        raise ValueError("the page needs both runs of the small documents")
    same(before, now, plan.THEN)
    one = now["small"][0]
    parts = [[planned(kind, r) for r in reports] for kind, reports in now.items()]
    every = [(n, run[n]) for runs in parts for n in runs[0] for run in runs]
    whole = [(n, run[n]) for runs in parts if len(runs) == 2 for n in runs[0] for run in runs]
    for n, r in every:
        report.conditions([r], n)
    judge, used = report.judging(search, one)
    values = {**report.conditions([r for _, r in whole], [n for n, _ in whole]), **report.machine(one), "folder": folder,
              "clock": report.clock([r for _, r in every]), "background": short.background(text, now), "drift": short.drift(before, now),
              "missing": "".join([f"We did not run these groups again: {listed(gone)}. " if (gone := [TITLES[k].lower() for k in plan.TURNS if k not in now]) else "",
                                  f"These have only one run, which is not enough for a verdict: {listed(half)}. "
                                  if (half := [TITLES[k].lower() for k in now if k not in full]) else ""]),
              "second_revision": before["small"][0]["revision"][:7], "first_revision": before["filter"][0]["revision"][:7]}
    lines, groups = [], []
    for kind in plan.TURNS:
        if kind not in full:
            values[kind] = f"This group has no two new runs. The [published ones](../{plan.PREVIOUS[kind]}/README.md) stay the latest."
        elif kind == "transforms":
            values[kind] = transforms(full[kind], before[kind], control, groups, lines)
        else:
            reports, old = full[kind], before[kind]
            if kind == "filter":
                title, rivals = {file: f"`{file[len('filter-'):-len('.json')]}`" for file in reports[0]["rows"]}, FILTERS
                judged, earlier = (pages.judge(rs, FILTERS) for rs in (reports, old))
                values[kind] = table(reports, old, judged, earlier, title, rivals)
            else:
                title, rivals, ours = short.titles(kind, reports[0]), RIVALS, OURS.get(kind, "vela")
                judged, earlier = (judge(rs, ours, list(RIVALS)) for rs in (reports, old))
                values[kind] = short.compared(kind, reports, old, judged, earlier, title, plan.THEN)
            lines.append(short.summary(TITLES[kind], judged, earlier, title, rivals, "published runs"))
            groups.append((TITLES[kind], judged, earlier, title, rivals))
    if "values" in full:
        values["values"] += f"\n\nIn the same turns, the small program of the {plan.THEN} took:\n\n" + grid(
            ["Value, CPU ns", f"Vela of the {plan.THEN}", "Vela now", "Vela against itself"],
            [[short.VALUES[file], *(pair([n * 1e6 for n in found]) for found in (old, new)), short.shift([b / a for a, b in zip(old, new)])]
             for file in full["values"][0]["rows"] for old, new in [[medians(full["values"], file, n, "cpu_ns") for n in (BEFORE, "vela-small")]]])
    if "filter" in full:
        first, second = full["filter"]
        if first["malformed"] != second["malformed"] or first["builds"] != second["builds"] or first["malformed"]["accepted"]["vela"]:
            raise ValueError("Vela has to refuse every malformed document of the record filter, and both runs need the same programs")
        values["checks"] = pages.checks(first["malformed"])
    else:
        values["checks"] = ""
    if "transforms" in full:
        values["malformed"], _ = pages.refusals(malformed, {n: d for n, d in full["transforms"][0]["binaries_sha256"].items() if n != CONTROL})
    else:
        values["malformed"] = ""
    values.update(summary="\n".join(lines), changes=changes(groups), compilers=report.compilers(one))
    if broken["binaries_sha256"]["stream"]["vela-small"] != one["binaries_sha256"]["vela-small"]:
        raise ValueError("the long malformed documents went to other programs")
    values.update(broken=report.long_documents(broken), **{f"broken_{key}": str(broken[n]) for key, n in
                                                           (("count", "documents"), ("valid", "valid"), ("seconds", "seconds"))})
    values["slower"] = "".join(f" Our search found a faster build for {RIVALS[lang]} later, so each verdict of the stream programs counts its times as "
                               f"{(gap - 1) * 100:.1f}% lower." for lang, (_, _, gap) in used.items() if gap > 1)
    return values


def published(beside, previous):
    """Return {kind: both published reports} from the folders beside the new one."""
    return {kind: load(beside / folder, [kind])[kind] for kind, folder in previous.items()}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path)
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    beside = args.folder.resolve().parent
    control = [pages.adapt(json.loads((beside / PREVIOUS["transforms"] / f"balanced-{run}.json").read_text())) for run in ("one", "two")]
    found = fill(published(beside, PREVIOUS), control, load(args.folder), (args.folder / "conditions.txt").read_text(),
                 *(json.loads((args.folder / f"{n}.json").read_text()) for n in ("broken", "malformed")),
                 json.loads((beside / short.FIRST / "variants.json").read_text()), f"bench/results/{args.folder.resolve().name}")
    report.finish(args.folder, report.render(found, "third.md"), args.check)
