"""Run every I/O comparison twice and report a verdict for every row.

  compare.py run       build, check and time everything, or continue a stopped run
  compare.py dry       the same with small inputs and few rounds, under .build
  compare.py check     build and check every answer, without clocks or the lock
  compare.py report    write the summary again from the raw files
  compare.py audit     check the raw files and that the summary follows from them

Everything is built before the first clock starts. Pass 2 goes through the
cases backwards, after all of pass 1. Each finished case is saved, so a run that
was stopped continues with the next one. The raw files hold samples and no
verdicts. Those are always worked out from the samples, by verdict.py."""
import argparse
from collections import Counter
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import statistics
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import harness  # noqa: E402
import verdict  # noqa: E402

ROOT = harness.ROOT
OUT = ROOT / "bench/results/v0.9-mac-io"
DRY = ROOT / ".build/io-compare-dry"
PASSES = 2
ROUNDS = 24  # enough that two bad rounds do not decide a row among 1,000 comparisons
GROUP = 4  # cases timed together, and so the most that a stop can lose
HOLD = 8  # seconds, agreed between the teams that share the lock


def checksum(name):
    return name.startswith(("crc32", "adler32"))


# Title, module in cases, and which of its cases belong here.
SECTIONS = {
    "file": ("Whole files and reads at a position", "file", None),
    "map": ("Mapped files", "map", None),
    "stream": ("Lines, blocks and output in constant space", "stream", None),
    "search": ("Byte and substring search in memory", "search", None),
    "walk": ("Directory traversal and source search", "walk", None),
    "regex": ("Regular expressions over a log", "regex", None),
    "deflate": ("DEFLATE compression", "compress", None),
    "inflate": ("DEFLATE decompression", "inflate", lambda name: not checksum(name)),
    "checksum": ("CRC-32 and Adler-32", "inflate", checksum),
    "batch": ("Parallel work over many files", "batch", None),
    "homepage": ("Startup and the homepage tasks as whole programs", "baseline", None),
    "archive": ("gzip and gunzip as whole programs", "archive", None),
}
# Every section needs these, so that a rival which is missing or fails to build
# cannot just disappear from the report. Blood has no gzip program.
RIVALS = {
    "file": ("rust", "blood"), "map": ("rust", "blood"), "stream": ("rust", "blood", "BSD grep", "wc", "cat"),
    "search": ("rust", "blood", "C libc"), "walk": ("rust", "blood", "ripgrep", "bsd_grep", "bsd_find"),
    "regex": ("rust", "blood", "ripgrep", "BSD grep"), "deflate": ("rust", "blood", "libdeflate", "apple-zlib"),
    "inflate": ("rust", "blood", "libdeflate", "apple-zlib"), "checksum": ("rust", "blood", "libdeflate", "apple-zlib"),
    "batch": ("rust", "blood", "ripgrep"), "homepage": ("rust", "blood", "ripgrep", "BSD grep"),
    "archive": ("rust", "gzip", "libdeflate-gzip"),
}
LIBRARIES = {"libdeflate", "apple-zlib", "C libc"}
TOOLS = {"ripgrep", "ripgrep_1", "BSD grep", "BSD grep -F", "bsd_grep", "bsd_find", "wc -l", "cat", "gzip", "libdeflate-gzip",
         "blood bawk2", "blood bjq"}
# The same Vela program as "vela" with another number of workers. The tables show
# these forms, but they win no case. Otherwise Vela would get one try per form.
OPTIONS = {"vela one", "vela per core", "vela 6 workers"}
KINDS = {"native": "Native programs", "library": "Libraries in another language", "tool": "Whole tools"}
# What cannot be measured on this machine, and how to tell.
MISSING = (
    ("GNU grep", lambda ctx: ctx.tool("ggrep"), "The rows named BSD grep are Apple's grep. Nothing here compares Vela with GNU grep."),
    ("The Silesia corpus", lambda ctx: os.environ.get("SILESIA"), "Compression ran on this repository's own corpus. Ratios and speeds cannot be set beside published Silesia results."),
)


class Stop(Exception):
    """A reason not to go on, for the person who started the run."""


def kind(name, native):
    if name in native:
        return "native"
    if name in LIBRARIES or name in TOOLS:
        return "library" if name in LIBRARIES else "tool"
    raise Stop(f"{name} is neither native nor a known library or tool. Add it to compare.py")


def plan(work, scale, sections):
    """Build every area and return {section: (context, cases)}."""
    built, found = {}, {}
    for section in sections:
        title, area, keep = SECTIONS[section]
        if area not in built:
            print(f"building {area}", flush=True)
            ctx = harness.Context(work, scale)
            built[area] = ctx, harness.gather(area, [ctx])
        ctx, cases = built[area]
        chosen = [case for case in cases if not keep or keep(case.name)]
        for case in chosen:
            for name in case.commands:
                kind(name, case.native)
        if len({c.name for c in chosen}) != len(chosen):
            raise Stop(f"two cases in {section} have one name")
        names = {n for c in chosen for n in c.commands}
        for rival in RIVALS[section]:
            if not any(n == rival or n.startswith((rival + " ", rival + "_", rival + "-")) for n in names):
                raise Stop(f"{section} has no {rival} program. Provide it first, since a report without it would hide a rival")
        found[section] = ctx, chosen
    return found


def scrub(value, work):
    """Shorten the paths of this machine, which say nothing about a result."""
    if isinstance(value, dict):
        return {scrub(k, work): scrub(v, work) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub(v, work) for v in value]
    if isinstance(value, str):
        for path, short in ((work, "WORK"), (ROOT, "VELA"), (Path.home(), "~")):
            value = re.sub(re.escape(str(path)) + r"(?![\w.-])", short, value)
    return value


def header(ctx, work, scale, rounds):
    """What has to stay the same while a run is stopped and continued."""
    tree = harness.checkout(ROOT, ctx.env)
    ours = str(OUT.relative_to(ROOT))
    tree["modified"] = [line for line in tree["modified"] if ours not in line]
    if tree["modified"]:  # Two edits of one file have the same name.
        tree["diff"] = hashlib.sha256((harness.text_of("git", "-C", ROOT, "diff", "HEAD") or "").encode()).hexdigest()
    return scrub({"schema": 7, "scale": scale, "rounds": rounds, "rule": verdict.RULE, "checkout": tree, "host": harness.host(ctx)}, work)


def differs(old, new):
    """Names of the fields in which two headers disagree. Power may change."""
    def flat(value, name=""):
        if not isinstance(value, dict):
            return {name: value}
        return {k: v for key, item in value.items() for k, v in flat(item, f"{name}.{key}".strip(".")).items()}
    a, b = (flat(json.loads(json.dumps({k: h[k] for k in new}))) for h in (old, new))
    return sorted(k for k in a.keys() | b.keys() if a.get(k) != b.get(k) and k != "host.power")


def columns(samples):
    """Raw samples by field, which takes a tenth of the space."""
    return {name: {key: [run.get(key) for run in runs] for key in runs[0]} for name, runs in samples.items()}


def rows_of(samples):
    return {name: [dict(zip(fields, values)) for values in zip(*fields.values())] for name, fields in samples.items()}


def save(path, report):
    """One line for each case, written whole."""
    text = json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=1)[:-2]
    lines = ",\n".join(json.dumps(row, separators=(",", ":")) for row in report["rows"])
    harness.store(path, f'{text},\n "rows": [\n{lines}\n]}}\n'.encode())


def continued(path, top, names):
    """The unfinished or finished raw file at path, or a new one."""
    if not path.exists():
        return dict(top, complete=False, planned=names, failures=[], rows=[])
    report = json.loads(path.read_text())
    changed = differs(report, top)
    if report["planned"] != names:
        changed.append("the list of cases")
    if changed:
        raise Stop(f"{path} comes from a different run. Changed: {', '.join(changed)}. Move its folder away to start again")
    return report


def drop_leftovers(ctx):
    """Output of a run that was killed. Nothing reads it again."""
    for path in ctx.work.glob("timed-*"):
        path.unlink()


def time_all(out, work, scale, rounds, sections, group, passes=PASSES):
    plans = plan(work, scale, sections)
    first = next(iter(plans.values()))[0]
    drop_leftovers(first)
    top = header(first, work, scale, rounds)
    if not harness.standalone(top["checkout"]["driver"]):
        raise Stop(f"./vela does not use the standalone compiler here, but {top['checkout']['driver']}")
    if top["checkout"]["modified"] and scale == "full":
        raise Stop("this checkout has uncommitted changes, so nobody could repeat the run: " + ", ".join(top["checkout"]["modified"][:5]))
    for turn in range(1, passes + 1):
        for section in sections if turn % 2 else reversed(sections):
            ctx, cases = plans[section]
            path = out / "raw" / f"pass-{turn}" / f"{section}.json"
            names = [c.name for c in cases]
            report = continued(path, dict(top, section=section, **{"pass": turn}), names)
            done = {row["case"] for row in report["rows"]}
            todo = [c for c in (cases if turn % 2 else cases[::-1]) if c.name not in done]
            if not todo:
                print(f"pass {turn} {section}: complete", flush=True)
                continue
            print(f"pass {turn} {section}: {len(todo)} of {len(cases)} cases to go, load {os.getloadavg()[0]:.0f}", flush=True)
            report.update(complete=False, failures=[])  # Failed cases run again.
            save(path, report)
            for at in range(0, len(todo), group):
                for case, row in harness.measure(ctx, todo[at:at + group], rounds):
                    if isinstance(row, Exception):
                        print("FAIL", section, row, file=sys.stderr, flush=True)
                        report["failures"].append({"case": case.name, "error": scrub(str(row)[-1500:], work)})
                    else:
                        row["samples"] = columns(row["samples"])
                        report["rows"].append(scrub(row, work))
                        print(f"  {case.name}", flush=True)
                    save(path, report)
            report["complete"] = not report["failures"]
            save(path, report)


def gathered(out, passes=PASSES):
    """One report from all raw files, in the form that verdict.py understands,
    and what is wrong or missing."""
    wrong, parts = [], {}
    for turn in range(1, passes + 1):
        for path in (out / "raw" / f"pass-{turn}").glob("*.json"):
            parts[turn, path.stem] = json.loads(path.read_text())
    if not parts:
        raise Stop(f"no raw files in {out}")
    top = next(iter(parts.values()))
    shared = ("schema", "scale", "rounds", "rule", "checkout", "host")
    rows, failures = [], []
    for section in SECTIONS:
        for turn in range(1, passes + 1):
            part = parts.get((turn, section))
            if part is None:
                wrong.append(f"pass {turn} of {section} did not run")
                continue
            changed = differs(part, {k: top[k] for k in shared})
            if changed:
                wrong.append(f"pass {turn} of {section} differs from the rest in {', '.join(changed)}")
            if not part["complete"]:
                wrong.append(f"pass {turn} of {section} has {len(part['rows'])} of {len(part['planned'])} cases")
            failures += [dict(f, area=section) for f in part["failures"]]
            order = {name: i for i, name in enumerate(part["planned"])}
            for row in sorted(part["rows"], key=lambda r: order[r["case"]]):
                rows.append(dict(row, area=section, turn=turn - 1, samples=rows_of(row["samples"])))
    family = sum({(r["area"], r["case"]): len(verdict.pairs(list(r["samples"]))) for r in rows}.values()) or 1
    report = {"schema": 5, "complete": True, "planned": len(rows) + len(failures), "family": family, "rule": top["rule"],
              "scale": top["scale"], "rounds": top["rounds"], "passes": passes, "paired": False, "checkouts": [top["checkout"]],
              "host": top["host"], "failures": failures, "rows": [verdict.judge(r, family, top["host"]["cores"]) for r in rows]}
    report = json.loads(json.dumps(report))
    return report, wrong + verdict.replay(report)


ORDER = ("loss", "inconclusive", "undecided", "tie", "win")


def comparisons(report):
    """One entry for each pair of programs, with both passes."""
    medians = {}
    for row in report["rows"]:
        for name, value in row["medians"].items():
            medians.setdefault((row["area"], row["case"], name), []).append(value["cpu"] / 1e6)
    noise = {}
    for row in report["rows"]:
        noise.setdefault((row["area"], row["case"]), []).extend(row["noise"])
    natives = {(r["area"], r["case"]): r["native"] for r in report["rows"]}
    loads = {}
    for row in report["rows"]:
        loads.setdefault((row["area"], row["case"]), []).append(statistics.median(row["loads"]))
    found = []
    for (area, case, ours, theirs), v in verdict.combined(report).items():
        for clock in ("cpu", "wall"):  # The passes disagree, and nobody repeats them until they agree.
            if v[clock]["verdict"] == "unrepeated":
                v[clock] = dict(v[clock], verdict="undecided")
        found.append({"section": area, "case": case, "ours": ours, "theirs": theirs, "kind": kind(theirs, natives[area, case]),
                      "ours_ms": medians[area, case, ours], "theirs_ms": medians[area, case, theirs], "cpu": v["cpu"], "wall": v["wall"], "loads": loads[area, case],
                      "noise": sorted(set(n for n in noise[area, case] if n.startswith((ours + " ", theirs + " ", "load"))))})
    return found


def tally(entries, clock="cpu"):
    counts = Counter(e[clock]["verdict"] for e in entries)
    return ", ".join(f"{counts[k]} {k}" for k in reversed(ORDER) if counts[k]) or "none"


def standing(entries, kinds):
    """Cases won, lost and all. A case is won if one Vela program beats every rival
    of these kinds, in every form that the rival has. It is lost if every Vela
    program loses to one of them. Some cases have several Vela programs, so wins
    alone would count them twice."""
    cases = {}
    for e in entries:
        if e["kind"] in kinds and e["ours"] not in OPTIONS:
            cases.setdefault((e["section"], e["case"]), {}).setdefault(e["ours"], []).append(e["cpu"]["verdict"])
    won = sum(any(all(v == "win" for v in found) for found in ours.values()) for ours in cases.values())
    return won, sum(all("loss" in found for found in ours.values()) for ours in cases.values()), len(cases)


def swept(entries, kinds):
    return "{0} of {2}".format(*standing(entries, kinds))


def table(entries):
    def both(values, digits):
        return " / ".join(f"{v:.{digits}f}" for v in values)
    lines = ["| Case | Vela | Rival | Vela CPU ms | Rival CPU ms | CPU ratio | CPU verdict | Wall ratio | Wall verdict | Load |",
             "| --- | --- | --- | ---: | ---: | ---: | --- | ---: | --- | ---: |"]
    for e in entries:
        digits = 1 if min(e["ours_ms"] + e["theirs_ms"]) >= 100 else 2
        lines.append(f"| {e['case']} | {e['ours']} | {e['theirs']} | {both(e['ours_ms'], digits)} | {both(e['theirs_ms'], digits)} | "
                     f"{both(e['cpu']['ratios'], 2)} | {e['cpu']['verdict']}{' (noisy)' if e['noise'] else ''} | "
                     f"{both(e['wall']['ratios'], 2)} | {e['wall']['verdict']} | {both(e['loads'], 0)} |")
    return lines


def notes(out):
    """What a person wrote about the run: findings, each a block of Markdown, and
    conditions of the Mac, each a sentence or two."""
    path = out / "notes.json"
    return json.loads(path.read_text()) if path.exists() else {}


def summary(report, wrong, missing, noted=None):
    """The Markdown report. Every number in it comes from the raw files, except in
    the notes."""
    noted = noted or {}
    entries, host, tree = comparisons(report), report["host"], report["checkouts"][0]
    loads = [x for row in report["rows"] for x in row["loads"]]
    holds = {(r["turn"], r["area"], h["id"]): h["held_s"] for r in report["rows"] for h in r["holds"]}
    by_kind = {k: [e for e in entries if e["kind"] == k] for k in KINDS}
    full = report["scale"] == "full"
    won, lost, cases = standing(entries, ["native"])
    out = ["# File, search and compression results on macOS", ""]
    if not full:
        out += ["**This is a dry run with small inputs and few rounds. Its numbers mean nothing.**", ""]
    if wrong:
        out += ["**These results are incomplete or inconsistent. Do not quote them.**", "", *[f"- {w}" for w in wrong], ""]
    out += [f"{PASSES} passes of at least {report['rounds']} rounds over {len({(r['area'], r['case']) for r in report['rows']})} cases, "
            f"with {len(entries)} comparisons. `bench/io/compare.py` measured them and wrote this page from the files in `raw`.", "",
            "| Rivals | CPU time | Wall time |", "| --- | --- | --- |",
            *[f"| {KINDS[k]} | {tally(v)} | {tally(v, 'wall')} |" for k, v in by_kind.items() if v], "",
            f"In **{won} of {cases} cases** one Vela program wins on CPU time against every native rival. In **{lost} of {cases} cases** every "
            f"Vela program loses to at least one of them. The remaining {cases - won - lost} are neither, because of ties or unclear results. Counting libraries and "
            f"whole tools too, Vela wins {swept(entries, KINDS)}. The table above counts every pair of programs, and some cases have several Vela programs. "
            "Where a case has several numbers of workers, a rival counts with each of them and Vela only with its default.", "",
            f"A win needs a median CPU time at least {100 * verdict.MARGIN:.0f}% lower and a paired sign test that holds after dividing "
            f"{report['rule']['alpha']} by {report['family']} comparisons, in both passes. A loss is the reverse. A tie is a gap below "
            f"{100 * verdict.MARGIN:.0f}% in both. Passes that disagree leave a row undecided, and the rest is inconclusive.", "",
            "CPU time belongs to the whole process and its children, startup included. Ratios are Vela's time over the rival's, for pass 1 "
            "and pass 2, so lower is better. Load is the median load average of the whole Mac during each pass. Parallel programs trade CPU time for wall time, so read both.", "",
            *(["## Findings", "", "Written by hand from the tables below, mostly with the numbers of pass 1.", "", *[line for text in noted["findings"] for line in (text, "")]]
              if noted.get("findings") else []),
            "## By section", "", "CPU time only. A case is won if one Vela program beats every native rival, and lost if every Vela program loses to at least one.", "",
            "| Section | Cases won | Cases lost | " + " | ".join(KINDS.values()) + " |", "| --- | --- | --- |" + " --- |" * len(KINDS)]
    for section, (title, _, _) in SECTIONS.items():
        cells = [tally([e for e in by_kind[k] if e["section"] == section]) for k in KINDS]
        here = standing([e for e in entries if e["section"] == section], ["native"])
        out.append(f"| {title} | {here[0]} of {here[2]} | {here[1]} of {here[2]} | " + " | ".join(cells) + " |")
    losses = [e for e in entries if e["cpu"]["verdict"] in ("loss", "undecided")]
    losses.sort(key=lambda e: -statistics.mean(e["cpu"]["ratios"]))
    out += ["", "## Losses and undecided rows", ""]
    out += table(losses) if losses else ["None."]
    out += ["", "## What is missing", ""]
    out += [f"- **{name}** is not on this Mac. {effect}" for name, effect in missing]
    out += ["- Every input had been read before the clocks started, so files came from the page cache. Nothing here describes a cold disk.",
            "- Blood's rows for regular expressions, source search and the homepage tasks run its own command-line tools, such as bgrep, and not programs written for the task.",
            "- These results say nothing about Linux or other processors.", ""]
    power = host["power"] or "unknown power source"
    if "'" in power:
        power = power.split("'")[1]
    out += ["## Machine and versions", "", f"- {tree['vela']}, commit {tree['commit']}",
            f"- Compiler driver: {tree['driver']['setting']}, which is {'the standalone compiler, written in Vela' if harness.standalone(tree['driver']) else tree['driver']['help']}. The raw files have the hashes of its programs.",
            f"- {host['cpu']}, {host['cores']} cores of which {host['fast_cores']} are performance cores, macOS {host['macos']}, on {power}",
            "- Priority of the harness and every program: " + ", ".join(f"{k} {'yes' if v is True else 'no' if v is False else v}" for k, v in host["priority"].items()),
            *[f"- {name}: {version}" for name, version in host["tools"].items() if version],
            f"- Load average in {len(loads):,} rounds: median {statistics.median(loads):.1f}, highest {max(loads):.1f}. The raw files have it for each round.",
            f"- The timing lock was held {len(holds):,} times, for at most {max(holds.values()):.1f} s. Holds over the agreed {HOLD} s: {sum(h > HOLD for h in holds.values())}.",
            f"- {sum(bool(r['noise']) for r in report['rows'])} of {len(report['rows'])} rows were noisy: samples that spread widely, time on "
            "efficiency cores or a load above the number of cores. The mark never changes a verdict.", ""]
    if noted.get("conditions"):
        out += ["## Conditions during the run", "", "Noted by hand.", "", *[f"- {text}" for text in noted["conditions"]], ""]
    for section, (title, _, _) in SECTIONS.items():
        chosen = [e for e in entries if e["section"] == section]
        if not chosen:
            continue
        out += [f"## {title}", ""]
        for k, name in KINDS.items():
            if any(e["kind"] == k for e in chosen):
                out += [f"### {name}, {section}", "", *table([e for e in chosen if e["kind"] == k]), ""]
    return "\n".join(out).rstrip() + "\n"


def write_report(out, work, scale):
    report, wrong = gathered(out)
    path = out / "README.md"
    missing = out / "raw/missing.json"
    if not missing.exists():
        raise Stop(f"{missing} is gone, so the report could not say what was not measured")
    harness.store(path, summary(report, wrong, json.loads(missing.read_text()), notes(out)).encode())
    print(f"wrote {path}")
    for problem in wrong:
        print("WRONG", problem)
    for k, name in KINDS.items():
        print(f"{name}, CPU: {tally([e for e in comparisons(report) if e['kind'] == k])}")
    return 1 if wrong else 0


def note_missing(out, work, scale):
    ctx = harness.Context(work, scale)
    harness.store(out / "raw/missing.json", (json.dumps([[n, effect] for n, probe, effect in MISSING if not probe(ctx)], indent=1) + "\n").encode())


def check(work, scale, sections, answers_only=False):
    """Every answer, and how long a round of each case would hold the lock."""
    plans, bad, total = plan(work, scale, sections), 0, 0
    checked = 0
    for section, (ctx, cases) in plans.items():
        for case in cases:
            harness.quiet()
            run = harness.Runner(ctx, case)
            try:
                run.verify()
            except (OSError, ValueError) as error:
                bad += 1
                print("FAIL", section, error, flush=True)
                continue
            checked += 1
            if answers_only:
                print(f"ok {section}: {case.name}", flush=True)
                continue
            quiet = sum(run.each.values())  # without the wait for a busy machine
            hold = quiet * run.warming(harness.BUDGET)
            total += quiet * len(verdict.orders(run.names)) * -(-ROUNDS // len(verdict.orders(run.names))) * PASSES * 1.15
            slow = "  TOO LONG" if hold > HOLD else ""
            print(f"ok {section}: {case.name}   round {quiet:.2f} s{slow}   " +
                  ", ".join(f"{n} {t:.2f}" for n, t in sorted(run.each.items(), key=lambda p: -p[1])), flush=True)
    if answers_only:
        print(f"{checked} cases passed across {len(plans)} sections, {bad} failed")
        return 1 if bad else 0
    print(f"about {total / 60:.0f} minutes of clock time for {PASSES} passes of {ROUNDS} rounds. {bad} failed")
    return 1 if bad else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=("run", "dry", "check", "report", "audit"))
    parser.add_argument("sections", nargs="*", help="only these, for dry and check")
    parser.add_argument("--answers-only", action="store_true", help="for check, omit timing estimates on shared runners")
    parser.add_argument("--scale", choices=("small", "full"), help="for check")
    parser.add_argument("--rounds", type=int, default=2, help="for dry")
    parser.add_argument("--group", type=int, default=100, help="cases timed together, for dry")
    parser.add_argument("--out", type=Path, help="folder of the raw files and the summary")
    args = parser.parse_args()
    scale = "full" if args.action == "run" else args.scale or ("small" if args.action == "dry" else "full")
    if args.answers_only and args.action != "check":
        parser.error("--answers-only is for check")
    if args.action == "run" and args.sections:
        parser.error("a run covers every section, or its summary would be partial")
    unknown = set(args.sections) - set(SECTIONS)
    if unknown:
        parser.error(f"no section named {', '.join(sorted(unknown))}. There are {', '.join(SECTIONS)}")
    out = (args.out or (DRY if args.action == "dry" else OUT)).resolve()
    work = ROOT / ".build/io-compare" / ("pinned" if os.environ.get("IO_CHECK_SIZES") == "1" else "") / scale
    sections = [s for s in SECTIONS if not args.sections or s in args.sections]
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # Unwind, which ends the program being timed.
    try:
        if args.action == "audit":
            report, wrong = gathered(out)
            missing = json.loads((out / "raw/missing.json").read_text())
            if (out / "README.md").read_text() != summary(report, wrong, missing, notes(out)):
                wrong.append("the summary does not follow from the raw files")
            print("\n".join(wrong) or "consistent")
            return 1 if wrong else 0
        if args.action == "report":
            return write_report(out, work, scale)
        if reason := harness.held_back():
            if args.action == "run":
                raise Stop("not timing anything: " + reason)
            print("warning: " + reason, file=sys.stderr, flush=True)
        work.mkdir(parents=True, exist_ok=True)
        with open(work / "running", "a") as mine:
            try:
                fcntl.flock(mine, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Stop("another run is using this folder") from None
            if args.action == "check":
                return check(work, scale, sections, args.answers_only)
            note_missing(out, work, scale)
            # A dry run takes the lock from others for nothing, so it packs a
            # whole section into as few holds as possible.
            dry = args.action == "dry"
            time_all(out, work, scale, args.rounds if dry else ROUNDS, sections, args.group if dry else GROUP)
        return write_report(out, work, scale)
    except FileNotFoundError as error:
        hint = ""
        if args.action in ("check", "run") and error.filename in ("cargo", "rustc", "blood", "rg"):
            hint = ". On Apple Silicon, ./tools/measure-io.sh --check prepares the dependencies"
        print(f"stopped: missing {error.filename}{hint}", file=sys.stderr)
        return 3
    except Stop as reason:
        print(f"stopped: {reason}", file=sys.stderr)
        return 3


if __name__ == "__main__":
    sys.exit(main())
