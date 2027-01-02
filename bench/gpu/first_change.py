#!/usr/bin/env python3
"""Show which first runs of a loop a change made slower.

    python3 -B bench/gpu/first_change.py hub/main . --json .build/change.json

The bridge cuts the first run of a loop in a process without knowing its speed.
A change of these rules does not show in compare.py, which looks at warm
repetitions. Here every process starts after a rest of the GPU, runs the loop
once and ends, and two revisions take turns.

The question is whether a first run got longer by more than --limit, 10%. So
the sign test over the rounds compares with that limit and not with an equal
time. If it cannot decide, the output names the spread and no verdict. A user
pays for a lower clock as well, so nothing here is corrected for it.
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import sys
import tempfile

import build
import compare
import first_run
import measure
import report
from protocol import Rejected

# Worker, workload and sizes. The planner cannot bound the length of a test
# card, which divides by its width, and of a Mandelbrot. It can for a
# convolution.
CASES = [("image/first", "card", (1000, 2048, 4095)), ("image/first", "mandelbrot", (1000, 2048, 4095)),
         ("image/first", "convolve", (512, 1000, 2048))]
CASES += [("first/main", shape, turns) for shape, turns in first_run.CASES.items()]


def ordinary():
    """Every other workload of the benchmark at its largest usual size."""
    for domain in ("matrix", "image", "particles"):
        for name, plan in json.loads((build.HERE / domain / "workloads.json").read_text()).items():
            if (domain, name) not in (("image", "convolve"), ("image", "mandelbrot")):
                yield f"{domain}/main", name, (max(plan["sizes"]),)


def judged(old, new, limit):
    """Is the new time longer than the old one by more than the limit?"""
    ratios = [b / a for a, b in zip(old, new)]
    found = report.decided([r / (1 + limit) for r in ratios], 1)
    words = "UNDECIDED"
    if found["p"] <= report.ALPHA:
        words = "MORE" if found["slower"] > found["faster"] else "LESS"
    low, middle, high = statistics.quantiles(ratios, n=4)
    return {"verdict": words, "ratio": middle, "low": low, "high": high, "over": found["slower"], "rounds": len(ratios),
            "p": found["p"]}


def summary(title, runs, old, new, limit):
    sides = report.by_program(runs, lambda run: run["samples"][0])
    sides, loads = (sides[old], sides[new]), [run["load"] for run in runs]
    times = [[s["loop_ns"] for s in side] for side in sides]
    found = judged(*times, limit)
    before, after = (statistics.median(side) / 1e6 for side in times)
    cut = [" to ".join(map(str, sorted({min(s["pieces"] for s in side), max(s["pieces"] for s in side)}))) for side in sides]
    lines = [f"{title}: {found['verdict']}" + (f" than {limit:.0%} longer" if found["verdict"] != "UNDECIDED" else ""),
             f"  elapsed {before:.4g} to {after:.4g} ms, {found['ratio']:.2f} times as long, middle half of the rounds "
             f"{found['low']:.2f} to {found['high']:.2f}, over the limit in {found['over']} of {found['rounds']} "
             f"(p = {found['p']:.2g})",
             f"  {cut[0]} pieces before and {cut[1]} after, load average {min(loads):.1f} to {max(loads):.1f}"]
    if all("mhz" in s for side in sides for s in side):
        clocks = [statistics.median(s["mhz"] for s in side) for side in sides]
        cycles = [[s["gpu_ns"] * s["mhz"] for s in side] for side in sides]
        lines.append(f"  clock {clocks[0]:.0f} to {clocks[1]:.0f} MHz, device time x clock "
                     f"{statistics.median(b / a for a, b in zip(*cycles)):.2f} times as much")
    else:
        lines.append("  the GPU clock was not read in every run")
    return found, lines


def measured(programs, name, size, rounds, turn):
    agreement = measure.Agreement()
    with turn:
        for program in programs:
            # Fill the shader cache. Compiling the shader is not in question.
            agreement.run(program, name, size, 1)
    return measure.rounds(programs, name, size, 1, range(rounds), agreement, turn)


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("old", help="a revision such as hub/main")
    parser.add_argument("new", help="a revision, or . for the current checkout with its changes")
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--limit", type=float, default=0.1)
    parser.add_argument("--all", action="store_true", help="also measure every other workload at its largest usual size")
    parser.add_argument("--only", action="append", metavar="NAME", help="measure only these workloads")
    parser.add_argument("--size", type=int, action="append", help="measure only these sizes of them")
    parser.add_argument("--json", type=Path, help="a new file for every sample")
    parser.add_argument("--until", type=measure.moment, metavar="HH:MM", help="start nothing under the lock after this time")
    options = parser.parse_args(arguments)
    measure.Turn.UNTIL = options.until
    if options.json and options.json.exists():
        parser.error(f"{options.json} exists, use a fresh path")
    if options.rounds < report.ROUNDS:
        parser.error(f"use at least {report.ROUNDS} rounds")
    cases = [case for case in CASES + (list(ordinary()) if options.all else [])
             if not options.only or case[1] in options.only]
    if options.size:
        cases = [(worker, name, [size for size in sizes if size in options.size]) for worker, name, sizes in cases]
        cases = [case for case in cases if case[2]]
    if not cases:
        parser.error("no such workload or size")
    turn, found, names, late = measure.Turn(measure.LOCK, held=[]), {}, [], False
    try:
        compare.KEPT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="change-", dir=compare.KEPT) as folder:
            made = {}
            for worker in dict.fromkeys(case[0] for case in cases):
                made[worker] = Path(folder) / worker.replace("/", "-")
                made[worker].mkdir()
                with compare.building():
                    made[worker] = [compare.worker(revision, worker, side, made[worker])
                                    for side, revision in (("old", options.old), ("new", options.new))]
            names = [program.name for program in made[cases[0][0]]]
            for worker, name, sizes in cases:
                for size in sizes:
                    title = f"{name} {size}"
                    runs = measured(made[worker], name, size, options.rounds, turn)
                    verdict, lines = summary(title, runs, *names, options.limit)
                    found[f"{worker} {title}"] = {**verdict, "runs": runs}
                    print("\n".join(lines), flush=True)
    except measure.Busy as error:
        # Keep the finished cases, but under a name that says so.
        print(f"{error}, {len(found)} cases are done", file=sys.stderr)
        late = True
    except (Rejected, FileNotFoundError) as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        turn.close()
    over = [name for name, case in found.items() if case["verdict"] == "MORE"]
    open_ = [name for name, case in found.items() if case["verdict"] == "UNDECIDED"]
    print(f"{len(found)} first runs, {len(over)} more than {options.limit:.0%} longer, {len(open_)} undecided, "
          f"lock held for {sum(turn.held):.0f} s")
    if options.json:
        target = options.json.with_suffix(".partial.json") if late else options.json
        target.write_text(json.dumps({"kind": "vela-gpu-first-run-change", "machine": build.machine(),
                                            "programs": names, "limit": options.limit, "load_after": os.getloadavg(),
                                            "cases": found}, indent=1) + "\n")
    return int(late)


if __name__ == "__main__":
    sys.exit(main())
