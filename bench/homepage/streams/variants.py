"""Look for the fastest build of each rival on this Mac.

Every variant uses the same pinned source as the published comparison. Trials
alternate through all variants of one language. One setting per rival has to
serve every file, so the ranking is the geometric mean of the median cycles.
Use the result to choose the flags in build.py, never to pick a slower rival.
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import statistics
import subprocess

import build
import corpora
import run
import verdict
from run import DRIVERS, ROWS, lock

BREW = "/opt/homebrew/opt/llvm@22/bin/clang++"


def cxx(level, *lto, compiler="clang++"):
    return {**build.DARWIN, "compiler": compiler, "cxx": ["-O" + level, "-mcpu=native", *lto, "-std=c++17", "-DSIMDJSON_EXCEPTIONS=0"]}


def cargo(**profile):
    extra = [x for key, value in profile.items()
             for x in ("--config", f"profile.release.{key.replace('_', '-')}={json.dumps(value)}")]
    return {**build.DARWIN, "cargo": extra}


SIMDJSON = {
    "apple-O3-thin": cxx("3", "-flto=thin"),
    "apple-O2-thin": cxx("2", "-flto=thin"),
    "apple-O3": cxx("3"),
    "apple-O3-full": cxx("3", "-flto"),
    "llvm22-O3-thin": cxx("3", "-flto=thin", "-fuse-ld=lld", compiler=BREW),
    "llvm22-O3-full": cxx("3", "-flto", "-fuse-ld=lld", compiler=BREW),
    "llvm22-O2-thin": cxx("2", "-flto=thin", "-fuse-ld=lld", compiler=BREW),
    "llvm22-O3": cxx("3", compiler=BREW),
}
RUST = {
    "thin": cargo(),
    "fat": cargo(lto="fat"),
    "off": cargo(lto="off"),
    "thin-O2": cargo(opt_level=2),
    "fat-O2": cargo(lto="fat", opt_level=2),
}
BLOOD = {name: {**build.DARWIN, "blood_cpu": "native", "blood": ["--release", *flags]} for name, flags in {
    "thin": ["--lto", "thin"],
    "full": ["--lto", "full"],
    "off": ["--lto", "off"],
    "O3-thin": ["--opt", "3", "--lto", "thin"],
    "O3-full": ["--opt", "3", "--lto", "full"],
    "O2-thin": ["--opt", "2", "--lto", "thin"],
    "O2-full": ["--opt", "2", "--lto", "full"],
}.items()}
# Blood passes the features of the native processor as one string that its LLVM
# ignores with a warning. Named processors show whether that costs anything.
BLOOD.update({f"O3-full-{cpu}": {**BLOOD["O3-full"], "blood_cpu": cpu}
              for cpu in ("generic", "apple-m1", "apple-m4")})


def build_all(out, languages, wanted=None, make=True):
    """Build the chosen variants and return each command by language and name."""
    built = {}
    for lang in languages:
        made = built[lang] = {}
        for name, flags in {"simdjson": SIMDJSON, "rust": RUST, "blood": BLOOD}[lang].items():
            exe = f"variant-{lang}-{name}"
            if wanted and name not in wanted:
                continue
            made[name] = [out / exe, *DRIVERS[lang][1:]]
            if not make:
                if not (out / exe).exists():
                    del made[name]
                continue
            if lang == "simdjson":
                if not shutil.which(flags["compiler"]):
                    print("skipped", name, "without", flags["compiler"])
                    del made[name]
                    continue
                build.build_simdjson(out, flags, name=exe)
            elif lang == "rust":
                build.build_rust(out, flags=flags, name=exe)
            else:
                build.build_blood(out, flags, name=exe)
    return built


def code(path):
    """Hash the machine code alone. Builds with the same code can only differ by noise."""
    return hashlib.sha256(subprocess.check_output(["otool", "-X", "-t", str(path)])).hexdigest()


def compare(out, commands, files, trials, report=None, save=None, whole=None):
    """Measure every variant in alternating trials. Return {file: {variant: [cycles]}}."""
    report = {} if report is None else report
    report["rows"] = {file: {"passes": passes} for file, passes in files.items()}
    want = {file: run.expected((out / file).read_bytes(), passes) for file, passes in files.items()}
    run.sweep(report, {file: {name: ([*command, out / file, str(passes)], want[file]) for name, command in commands.items()}
                       for file, passes in files.items()}, trials, save, whole=whole)
    return cycles(report)


def cycles(report):
    return {file: {name: samples["cycles"] for name, samples in row["counters"].items()} for file, row in report["rows"].items()}


def ranking(rows):
    """Order variants by the geometric mean of their medians over all files.

    Every file counts the same. Values are relative to the best on each file.
    """
    names = list(next(iter(rows.values())))
    medians = {file: {n: statistics.median(c[n]) for n in names} for file, c in rows.items()}
    score = {n: statistics.geometric_mean(m[n] / min(m.values()) for m in medians.values()) for n in names}
    return sorted(names, key=score.get), score, medians



def lead(rows, first, second):
    """Compare two variants trial by trial, by their geometric mean over the files."""
    ours, theirs = ([statistics.geometric_mean(trial) for trial in zip(*(row[name] for row in rows.values()))]
                    for name in (first, second))
    found = verdict.native().compare(ours, theirs, 0.05)
    return {"first": first, "second": second, "ahead": found["paired_faster"], "behind": found["paired_slower"],
            "p": found["sign_test_p"], "settled": found["sign_test_p"] <= 0.05 and found["paired_faster"] > found["paired_slower"]}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path, help="directory that already has the pinned files")
    ap.add_argument("languages", nargs="*", default=["simdjson", "rust", "blood"])
    ap.add_argument("--only", help="comma-separated variant names")
    ap.add_argument("--extended", action="store_true", help="add the pinned extended documents")
    ap.add_argument("--no-build", action="store_true", help="reuse the variant binaries")
    ap.add_argument("--trials", type=int, default=48)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    if args.json and args.json.exists() or args.trials < 2:
        ap.error("use a fresh report path and at least two trials")
    lock.refuse_held_back()
    out = args.out.resolve()
    build.dependencies(out)
    files = {**ROWS, **corpora.extended(out)} if args.extended else ROWS
    wanted = args.only.split(",") if args.only else None
    report = {}
    for lang, commands in build_all(out, args.languages, wanted, not args.no_build).items():
        print(f"\n{lang}, {args.trials} trials", flush=True)
        part = report[lang] = {"priority": lock.priority(), "binaries_sha256": {name: build.digest(command[0]) for name, command in commands.items()}}
        part["code_sha256"] = {name: code(command[0]) for name, command in commands.items()}
        rows = compare(out, commands, files, args.trials, part, args.json, report)
        order, score, _ = ranking(rows)
        flags = {"simdjson": SIMDJSON, "rust": RUST, "blood": BLOOD}[lang]
        part.update(order_by_speed=order, relative=score,
                    flags={name: flags[name] for name in order})
        print("  geometric mean of the median cycles against the best per file")
        for name in order:
            print(f"    {name:20}{score[name]:9.4f}", flush=True)
        if len(order) > 1:
            part["lead"] = lead(rows, *order[:2])
            print("  {first} was ahead of {second} in {ahead} trials and behind in {behind}, p = {p:.3g}".format(**part["lead"]))
    if args.json:
        args.json.write_text(json.dumps(report, indent=1) + "\n")
