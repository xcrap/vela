"""Look for the fastest build of each rival on this Mac.

Every variant uses the same pinned source as the published comparison. Trials
alternate through all variants of one language. One setting per rival has to
serve every file, so the ranking is the geometric mean of the median cycles.
Use the result to choose the flags in build.py, never to pick a slower rival.
"""
import argparse
import json
from pathlib import Path
import statistics
import sys

import build
import corpora
from run import DRIVERS, ROWS, expected

sys.path.append(str(build.ROOT / "bench"))
import counters
import lock

BREW = "/opt/homebrew/opt/llvm@22/bin/clang++"


def cxx(level, *lto):
    return {**build.DARWIN, "cxx": ["-O" + level, "-mcpu=native", *lto, "-std=c++17", "-DSIMDJSON_EXCEPTIONS=0"]}


def cargo(**profile):
    extra = [x for key, value in profile.items()
             for x in ("--config", f"profile.release.{key.replace('_', '-')}={json.dumps(value)}")]
    return {**build.DARWIN, "cargo": extra}


SIMDJSON = {
    "apple-O3-thin": (None, cxx("3", "-flto=thin")),
    "apple-O2-thin": (None, cxx("2", "-flto=thin")),
    "apple-O3": (None, cxx("3")),
    "apple-O3-full": (None, cxx("3", "-flto")),
    "llvm22-O3-thin": (BREW, cxx("3", "-flto=thin", "-fuse-ld=lld")),
    "llvm22-O3-full": (BREW, cxx("3", "-flto", "-fuse-ld=lld")),
    "llvm22-O2-thin": (BREW, cxx("2", "-flto=thin", "-fuse-ld=lld")),
    "llvm22-O3": (BREW, cxx("3")),
}
RUST = {
    "thin": cargo(),
    "fat": cargo(lto="fat"),
    "off": cargo(lto="off"),
    "thin-O2": cargo(opt_level=2),
    "fat-O2": cargo(lto="fat", opt_level=2),
}
BLOOD = {name: {**build.DARWIN, "blood": ["--release", *flags]} for name, flags in {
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
                compiler, flags = flags
                if compiler and not Path(compiler).exists():
                    print("skipped", name, "without", compiler)
                    del made[name]
                    continue
                build.build_simdjson(out, flags, name=exe, compiler=compiler)
            elif lang == "rust":
                build.build_rust(out, flags=flags, name=exe)
            else:
                build.build_blood(out, flags, name=exe)
    return built


def compare(out, commands, files, trials):
    """Return {file: {variant: [cycles per trial]}}."""
    rows = {}
    names = list(commands)
    for file, passes in files.items():
        want = expected((out / file).read_bytes(), passes)
        cycles = rows[file] = {name: [] for name in names}
        for trial in lock.turns(range(trials)):
            shift = trial % len(names)
            for name in names[shift:] + names[:shift]:
                status, stdout, _, sample = counters.measure([*commands[name], out / file, passes])
                if status or stdout != want:
                    raise ValueError(f"{name} gave a wrong answer for {file}")
                cycles[name].append(sample["cycles"])
    return rows


def ranking(rows):
    """Order variants by the geometric mean of their medians over all files.

    Every file counts the same. Values are relative to the best on each file.
    """
    names = list(next(iter(rows.values())))
    medians = {file: {n: statistics.median(c[n]) for n in names} for file, c in rows.items()}
    score = {n: statistics.geometric_mean(m[n] / min(m.values()) for m in medians.values()) for n in names}
    return sorted(names, key=score.get), score, medians


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path, help="directory that already has the pinned files")
    ap.add_argument("languages", nargs="*", default=["simdjson", "rust", "blood"])
    ap.add_argument("--only", help="comma-separated variant names")
    ap.add_argument("--extended", action="store_true", help="add the pinned extended documents")
    ap.add_argument("--no-build", action="store_true", help="reuse the variant binaries")
    ap.add_argument("--trials", type=int, default=9)
    ap.add_argument("--json", type=Path)
    args = ap.parse_args()
    out = args.out.resolve()
    build.dependencies(out)
    files = {**ROWS, **corpora.extended(out)} if args.extended else ROWS
    wanted = args.only.split(",") if args.only else None
    report = {}
    for lang, commands in build_all(out, args.languages, wanted, not args.no_build).items():
        rows = compare(out, commands, files, args.trials)
        order, score, medians = ranking(rows)
        flags = {"simdjson": SIMDJSON, "rust": RUST, "blood": BLOOD}[lang]
        report[lang] = {"order": order, "relative": score, "cycles": rows,
                        "flags": {name: flags[name] if lang == "simdjson" else [None, flags[name]] for name in order}}
        print(f"\n{lang}: median cycles in millions over {args.trials} trials, lowest in brackets")
        for file, cycles in rows.items():
            print(f"  {file}")
            for name in order:
                print(f"    {name:20}{medians[file][name] / 1e6:9.1f} [{min(cycles[name]) / 1e6:.1f}]")
        print("  geometric mean against the best per file")
        for name in order:
            print(f"    {name:20}{score[name]:9.4f}", flush=True)
    if args.json:
        with args.json.open("x") as f:
            json.dump(report, f, indent=2)
            f.write("\n")
