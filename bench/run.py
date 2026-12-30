#!/usr/bin/env python3
"""Build all three implementations, check their answers and compare runtimes."""
import argparse
from collections import Counter
import datetime
import hashlib
from itertools import permutations
import json
import math
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import sys
import tempfile

if __package__:
    from .native_host import (CPU, LINUX_X86, LINK, RUNTIME_FLAGS, cpu_name, reference_env,
                              runtime_object, standalone, standalone_object, compiler_info)
else:
    from native_host import (CPU, LINUX_X86, LINK, RUNTIME_FLAGS, cpu_name, reference_env,
                             runtime_object, standalone, standalone_object, compiler_info)

BENCH = Path(__file__).resolve().parent
ROOT = BENCH.parent
LANGS = ("vela", "blood", "rust")
KERNELS = ("fib", "lcg", "remainder", "hailstone", "strings", "structs", "heap", "modules",
           "signed", "smooth", "window", "counts", "packets")
PREFLIGHT = 9 * 7 * len(KERNELS)
ROUNDS = 24
MARGIN = 0.03
ALPHA = 0.05 / (2 * len(KERNELS))
RUST_FLAGS = ["--edition=2021", "--crate-type=staticlib", "-C", "panic=abort",
              "-C", "opt-level=3", "-C", "target-cpu=native"]
BLOOD_FLAGS = ["--release", "--opt", "3", "--emit", "staticlib"]


def run(*args, cwd=ROOT, capture=False, **variables):
    env = reference_env() if args[0] == "./vela" and not standalone() else os.environ
    result = subprocess.run(args, cwd=cwd, env={**env, **variables}, check=True,
                            stdout=subprocess.PIPE if capture else None, text=True)
    return result.stdout.strip() if capture else None


def build(tmp):
    # Blood can write package-local metadata. Keep it alongside temporary objects.
    package = tmp / "blood"
    package.mkdir()
    for path in (BENCH / "blood").glob("*.blood"):
        shutil.copy2(path, package)
    if standalone():
        exports = ["vela_" + name + ":uu" for name in KERNELS]
        inputs = standalone_object(BENCH / "kernels.vel", tmp / "vela.o", exports)
    else:
        run("./vela", "asm", "bench/kernels.vel", "-o", tmp / "vela.s")
        inputs = [tmp / "vela.s"]
    run("rustc", *RUST_FLAGS, "bench/kernels.rs", "-o", tmp / "librust.a")
    run("blood", "build", "races", *BLOOD_FLAGS, "-o", tmp / "libblood.a",
        "--emit-header", tmp / "blood.h", cwd=package, BLOOD_CPU="native")
    host = [*LINK, "-ldl", "-pthread"] if LINUX_X86 else []
    if LINUX_X86 and not standalone():
        host.insert(0, runtime_object(tmp, library=True))
    run("cc" if LINUX_X86 else "clang", *CPU, "-std=c11", "-I", tmp, "bench/driver.c",
        *inputs, tmp / "librust.a", tmp / "libblood.a", *host, "-o", tmp / "race")


def environment(tmp):
    # Fingerprint source inputs so results can be matched to the exact workloads.
    sources = [BENCH / name for name in (
        "driver.c", "run.py", "kernels.vel", "rates.vel", "kernels.rs", "rates.rs"
    )] + sorted((BENCH / "blood").glob("*.blood"))
    host = compiler_info()
    if LINUX_X86:
        sources.append(BENCH / "native_host.py")
        host.update(cc=run("cc", "--version", capture=True).splitlines()[0],
                    cc_flags=CPU, runtime_flags=[] if standalone() else [*RUNTIME_FLAGS, "-DVX_NO_MAIN"],
                    binary_sha256=hashlib.sha256((tmp / "race").read_bytes()).hexdigest())
    return {
        **host,
        "source_sha256": {str(src.relative_to(BENCH)): hashlib.sha256(src.read_bytes()).hexdigest()
                          for src in sources},
        "os": platform.platform() if LINUX_X86 else "macOS " + run("sw_vers", "-productVersion", capture=True),
        "architecture": platform.machine(),
        "cpu": cpu_name(),
        "vela": run("./vela", "--version", capture=True),
        "vela_assembly_sha256": hashlib.sha256((tmp / "vela.s").read_bytes()).hexdigest(),
        "rust": run("rustc", "--version", capture=True),
        "blood": run("blood", "--version", capture=True),
        "clang": run("clang", "--version", capture=True).splitlines()[0],
        "rust_flags": RUST_FLAGS, "blood_flags": BLOOD_FLAGS, "BLOOD_CPU": "native",
    }


def stats(values):
    q1, median, q3 = statistics.quantiles(values, n=4, method="inclusive")
    return {"median": median, "p25": q1, "p75": q3}


def compare(ours, theirs, alpha=ALPHA):
    # Two-sided exact sign test on pairs, dropping exact ties. The p-value is
    # a repeatability screen. Scheduling can make consecutive timings dependent.
    faster = sum(a < b for a, b in zip(ours, theirs))
    slower = sum(a > b for a, b in zip(ours, theirs))
    n = faster + slower
    tail = sum(math.comb(n, k) for k in range(min(faster, slower) + 1))
    p = min(1.0, 2 * tail / (2 ** n))
    ratio = statistics.median(ours) / statistics.median(theirs)
    verdict = "inconclusive"
    if p <= alpha and faster > slower and ratio <= 1 - MARGIN:
        verdict = "win"
    if p <= alpha and slower > faster and ratio >= 1 + MARGIN:
        verdict = "loss"
    return {"verdict": verdict, "vela_time_over_rival": ratio,
            "paired_faster": faster, "paired_slower": slower, "sign_test_p": p}


def summarize(output):
    lines = output.splitlines()
    if not lines or lines[0] != f"verified,{PREFLIGHT}":
        raise ValueError("the driver did not finish its correctness checks")
    grouped = {name: [] for name in KERNELS}
    for line in lines[1:]:
        name, index, steps, seed, answer, order, *times = line.split(",")
        if name not in grouped or int(index) != len(grouped[name]):
            raise ValueError("missing or duplicate timing sample")
        if len(times) != 9 or min(map(int, times)) <= 0:
            raise ValueError("missing or nonpositive clock reading")
        grouped[name].append({
            "round": int(index), "steps": int(steps), "seed": int(seed),
            "result_u64": answer, "order": order.split("/"),
            "calls": dict(zip(LANGS, map(int, times[:3]))),
            "cpu_ns": dict(zip(LANGS, map(int, times[3:6]))),
            "wall_ns": dict(zip(LANGS, map(int, times[6:]))),
        })

    cases = {}
    for name, samples in grouped.items():
        if len(samples) != ROUNDS:
            raise ValueError(f"{name} has only {len(samples)} samples")
        orders = Counter(tuple(s["order"]) for s in samples)
        if orders != {order: ROUNDS // 6 for order in permutations(LANGS)}:
            raise ValueError(f"{name} has unbalanced call orders")
        lengths = [s["steps"] for s in samples]
        summary = {"min_steps": min(lengths), "max_steps": max(lengths)}
        for clock in ("cpu_ns", "wall_ns"):
            times = {lang: [s[clock][lang] / s["calls"][lang] for s in samples] for lang in LANGS}
            summary[clock] = {lang: stats(times[lang]) for lang in LANGS}
            if clock == "cpu_ns":
                summary["vs"] = {lang: compare(times["vela"], times[lang]) for lang in LANGS[1:]}
        summary["samples"] = samples
        cases[name] = summary
    return cases


def display(report):
    print(f"All {PREFLIGHT} edge cases and every timed result matched the reference.")
    print("Thread CPU per call in ms, median [p25, p75]. Lower is faster. Verdicts are for Vela.")
    print(f"{'Kernel':<12}" + "".join(f"{lang.title():<23}" for lang in LANGS)
          + "vs Blood       vs Rust")
    for name, data in report["cases"].items():
        cells = []
        for lang in LANGS:
            t = data["cpu_ns"][lang]
            cells.append("{:.3f} [{:.3f}, {:.3f}]".format(
                *(t[k] / 1e6 for k in ("median", "p25", "p75"))))
        print(f"{name:<12}" + "".join(f"{v:<23}" for v in cells)
              + "  ".join(f"{r['verdict']:<13}" for r in data["vs"].values()).rstrip())
    print("Strict performance gate", "PASS" if report["strict_pass"] else "FAIL")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", type=Path, help="save full results including every raw sample")
    parser.add_argument("--strict", action="store_true", help="exit 2 unless Vela wins all comparisons")
    parser.add_argument("--check", action="store_true", help="check edge cases only, without collecting timings")
    args = parser.parse_args()
    if args.check and (args.json or args.strict):
        parser.error("--check cannot be combined with --json or --strict")
    if args.json and args.json.exists():
        parser.error("Use a fresh output path")
    os.environ["PATH"] += os.pathsep + os.pathsep.join([
        os.path.expanduser("~/.cargo/bin"), os.path.expanduser("~/Library/Developer/Blood/bin"),
        "/opt/homebrew/opt/lld@22/bin",
    ])
    with tempfile.TemporaryDirectory(prefix="vela-race-") as directory:
        tmp = Path(directory)
        build(tmp)
        if args.check:
            if run(tmp / "race", "--check", capture=True) != f"verified,{PREFLIGHT}":
                raise ValueError("the driver did not finish its correctness checks")
            print(f"All {PREFLIGHT} edge cases matched in all three languages.")
            return 0
        env = environment(tmp)
        cases = summarize(run(tmp / "race", capture=True))
    passed = all(r["verdict"] == "win" for case in cases.values() for r in case["vs"].values())
    report = {
        "time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "environment": env, "rounds": ROUNDS, "preflight_cases": PREFLIGHT, "primary_clock": "cpu_ns",
        "minimum_fraction": MARGIN, "per_comparison_alpha": ALPHA, "strict_pass": passed,
        "cases": cases,
    }
    display(report)
    if args.json:
        with args.json.open("x", encoding="utf-8") as file:
            file.write(json.dumps(report, indent=2) + "\n")
    return 2 if args.strict and not passed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"Benchmark failed: {error}")
