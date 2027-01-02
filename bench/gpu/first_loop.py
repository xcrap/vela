#!/usr/bin/env python3
"""Show how long the first loop of a process takes without VELA_GPU.

    python3 -B bench/gpu/first_loop.py 50e20b7c . --json .build/loop.json

In the default mode a loop can come before its shader is ready. Then it waits
or runs on the CPU, and a short loop must not pay for that. Three programs take
turns: the default mode of two revisions and the ordinary build of the new one.
Every process starts in the same way, runs the loop once and ends. The compiled
shaders are in the cache of macOS, as in every start of a program but the first.
"""
import argparse
import json
import os
from pathlib import Path
import statistics
import sys

import build
import compare
import measure
import report
from protocol import Program, Rejected

WORKER = "image/main"
# From loops that the CPU ends long before a shader is ready to one that is
# worth waiting for.
CASES = {"mandelbrot": (64, 128, 256, 512), "premultiply": (256, 1024)}


def programs(old, new, folder):
    made = []
    with compare.building():
        for side, revision in (("old", old), ("new", new)):
            root, name = compare.compiler(revision)
            target = build.bundle(folder, side)
            compare.compile_worker(root, WORKER, target)
            made.append(Program(f"vela-auto {name}", [target], "auto", {"VELA_GPU_TRACE": "1"}))
        compare.compile_worker(root, WORKER, folder / "vela", gpu=False)
    return [*made, Program("vela", [folder / "vela"])]


def fill(made, name, size, turn):
    """A short program ends before its shader is compiled and then leaves
    nothing in the cache. So use the device once for certain."""
    sure = [Program(p.name, p.command, "vela-gpu", {**p.env, "VELA_GPU": "require"}) for p in made if p.evidence]
    measure.fill(sure, name, size, measure.Agreement(), turn)
    for program in sure:
        if not build.has_shaders(program.command[0]):
            raise Rejected(f"{program.name} left no shader in its cache")


def measured(made, name, size, rounds, turn):
    """Return the runs of every attempt and why the last one cannot be used.
    The limits are those of the comparison, and so is the one repeat."""
    fill(made, name, size, turn)
    attempts = []
    for _ in range(2):
        runs = measure.rounds(made, name, size, 1, range(rounds), measure.Agreement(), turn)
        reason = report.unequal(runs, "complete")
        attempts.append({"unequal": reason, "runs": runs})
        if not reason:
            break
    return attempts


def line(name, size, attempts, sides):
    """One row of the table: times, ratios to the ordinary build, and how often the loop used the GPU."""
    if attempts[-1]["unequal"]:
        return [name, size, "not usable, see below"] + [""] * 6
    first = report.by_program(attempts[-1]["runs"], lambda run: run["samples"][0])
    old, new, plain = ([s["wall_ns"] for s in first[side]] for side in sides)
    middle = [statistics.median(times) for times in (old, new, plain)]
    gain = report.compare(new, old)
    used = " and ".join(str(sum(s["gpu_ns"] > 0 for s in first[side])) for side in sides[:2])
    return [name, size, *map(report.milliseconds, middle), *(report.ratio(t / middle[2]) for t in middle[:2]),
            f"{report.ratio(middle[0] / middle[1])} {report.MARKS[gain['verdict']]}", f"{used} of {len(new)}"]


def table(cases, sides):
    head = ["workload", "size", *(f"{side} ms" for side in sides), "old / vela", "new / vela", "old / new", "on the GPU, old and new"]
    lines = report.markdown(head, [line(*title.split(), attempts, sides) for title, attempts in cases.items()])
    notes = [f"- {title}, {'measured once more' if number == 0 else 'NOT USABLE'}: {attempt['unequal']}"
             for title, attempts in cases.items() for number, attempt in enumerate(attempts) if attempt["unequal"]]
    return lines + ([""] + notes if notes else [])


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("old", help="a revision such as hub/main")
    parser.add_argument("new", help="a revision, or . for the current checkout with its changes")
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--only", action="append", choices=CASES)
    parser.add_argument("--size", type=int, action="append", help="measure only these sizes")
    parser.add_argument("--work-before", type=int, default=50, metavar="MS", help="see run.py")
    parser.add_argument("--json", type=Path, help="a new file for every sample")
    parser.add_argument("--until", type=measure.moment, metavar="HH:MM", help="start nothing under the lock after this time")
    options = parser.parse_args(arguments)
    measure.Turn.UNTIL, measure.Ready.WARM = options.until, options.work_before / 1000
    if options.json and options.json.exists():
        parser.error(f"{options.json} exists, use a fresh path")
    if options.rounds < report.ROUNDS:
        parser.error(f"use at least {report.ROUNDS} rounds")
    turn, found = measure.Turn(measure.LOCK, held=[]), {}
    try:
        compare.KEPT.mkdir(parents=True, exist_ok=True)
        with build.workspace("loop-", compare.KEPT) as folder:
            made = programs(options.old, options.new, folder)
            sides = [program.name for program in made]
            for name in options.only or CASES:
                for size in options.size or CASES[name]:
                    found[f"{name} {size}"] = measured(made, name, size, options.rounds, turn)
    except (Rejected, measure.Busy, FileNotFoundError) as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        turn.close()
    print("\n".join(table(found, sides)))
    print(f"lock held for {sum(turn.held):.0f} s, load average {os.getloadavg()[0]:.1f}")
    if options.json:
        options.json.write_text(json.dumps({"kind": "vela-gpu-first-loop", "machine": build.machine(), "programs": sides,
                                            "work_before_ms": options.work_before, "cases": found}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(line_buffering=True)
    sys.exit(main())
