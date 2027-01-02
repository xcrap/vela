#!/usr/bin/env python3
"""Decide with real step loops whether a batch needs 4 or 8 million operations.

    python3 -B tools/darwin/gpu/batches.py FOLDER [--trial]

thresholds.py measured the base of worth_batch() in bridge.m with two loops of
its own and found 4 million better than 8. The gain is small, so these loops of
the examples have to confirm it: tumble, drift and bodies from
examples/gpu/particles and three steps of the image pipeline.

Each kind runs in 10 and in 100 steps, at four sizes. They are the loops that
would just qualify if the base were 4, 5.7, 8 or 14 million. An older
measurement on a busy Mac had tumble level at 14 million. A process gives one
time after the GPU has rested for half a second and the median of four
repetitions, and the worse ratio of device to CPU counts.

This rule was fixed before the first run. The base becomes 4 million only if

- the loops at 5.7 million, in the middle of the gap, get at least 10% faster in
  10 of 12 rounds, as the geometric mean over all kinds and steps,
- none of them takes more than 1.5 times as long, by its median, and
- the loops at 4 million, which would then just qualify, take at most 1.1 times
  as long in the geometric mean.

Otherwise it stays at 8 million. No other value is possible, and no round and
no kind is left out afterwards. The sizes 8 and 14 million decide nothing. They
show whether the present value is already too low.
"""
import argparse
import math
from pathlib import Path
import shutil
import statistics
import sys
import time

import rules
import thresholds
from thresholds import ROOT, first, measure, warm

# Each kind with the function that holds its step loop, as the trace names it.
PLACES = {"tumble": "particles_tumble", "drift": "fall", "bodies": "orbit", "layers": "layers"}
MODULES = ("particles/particles.vel", "particles/scene.vel", "image/pixels.vel")
LEVELS = (4e6, 5.7e6, 8e6, 14e6)
EDGE, GAP = LEVELS[:2]
STEPS = (10, 100)
EACH_STEP = 32768  # in worth_batch()
PROBE = 512
NEAR = 0.05  # how far the work of a loop may be from its level

thresholds.PLACES.update(PLACES)
thresholds.BATCHES.update(PLACES)


def sources(folder):
    """Modules are found next to the program, so copy them together."""
    target = folder / "source"
    target.mkdir(parents=True, exist_ok=True)
    for source in (thresholds.HERE / "batches.vel", *(ROOT / "examples/gpu" / name for name in MODULES)):
        shutil.copy(source, target)
    return target / "batches.vel"


def size(small, large, wanted):
    """The size with the wanted work in one step, from the work at PROBE and at
    2 * PROBE. The work of bodies grows with the square."""
    square = max(large - 2 * small, 0) / (2 * PROBE**2)
    line = small / PROBE - square * PROBE
    if square * PROBE < 1e-3 * line:
        return round(wanted / line)
    return round((math.sqrt(line**2 + 4 * square * wanted) - line) / (2 * square))


def sized(runs, kind, wanted):
    with runs.turn:
        small, large = (runs.keep(("estimate", kind, n), runs.program, kind, n, 1, 1, 0, VELA_GPU="force")["work"]
                        for n in (PROBE, 2 * PROBE))
    return size(small, large, wanted)


def spread(times):
    low, middle, high = statistics.quantiles([time / 1e6 for time in times], n=4)
    return f"{middle:6.2f} ({low:.2f}-{high:.2f})"


def measured(runs, level, rounds):
    """The worse ratio of device to CPU for each loop of a level and round."""
    loops = [(kind, sized(runs, kind, level / steps + EACH_STEP), steps) for kind in PLACES for steps in STEPS]
    found = thresholds.sides(runs, f"base {thresholds.shown(level)}", rounds, loops)
    rows = {}
    for (kind, n, steps), (cpu, device) in found.items():
        work, wanted = device[0]["work"], level + steps * EACH_STEP
        if abs(work / wanted - 1) > NEAR:
            raise thresholds.Stopped(f"{kind} {n} in {steps} steps has {work} operations instead of {wanted:.0f}")
        rows[f"{kind}, {steps} steps"] = [max(time(d) / time(c) for time in (first, warm)) for c, d in zip(cpu, device)]
        print(f"    {kind:7} {n:7,} in {steps:3} steps, ms  rested: CPU {spread(map(first, cpu))}, device {spread(map(first, device))}"
              f"  repeated: CPU {spread(map(warm, cpu))}, device {spread(map(warm, device))}")
    return rows


def decide(rows):
    """rows maps each level to the ratios of its loops."""
    gap, edge = rules.step(rows[GAP], 0.1), rules.step(rows[EDGE], 0.1)
    return gap["passes"] and edge["ratio"] <= 1.1


def judge(runs, rounds):
    rows = {}
    for level in LEVELS:
        rows[level] = measured(runs, level, rounds)
        step = rules.step(rows[level], 0.1)
        print(f"base {thresholds.shown(level)}: {step['ratio']:.2f} times as long on the device, 10% faster in {step['wins']} of "
              f"{step['rounds']} rounds, slowest {step['slowest'][0]} with {step['slowest'][1]:.2f}\n", flush=True)
    print("RESULT batch base: 8,000,000 " + ("becomes 4,000,000" if decide(rows) else "stays"), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("--minutes", type=float, default=12)
    parser.add_argument("--trial", action="store_true", help="two rounds that decide nothing, in a file of their own")
    options = parser.parse_args()
    folder = options.folder.resolve()
    runs = None
    try:
        thresholds.prepare(folder, sources(folder))
        measure.Turn.UNTIL = time.time() + 60 * options.minutes
        if options.trial:
            (folder / "trial.jsonl").unlink(missing_ok=True)
        runs = thresholds.Runs(folder, name="trial.jsonl" if options.trial else "runs.jsonl")
        thresholds.own_shaders(runs, "tumble")
        judge(runs, 2 if options.trial else 12)
    except (thresholds.Stopped, measure.Busy, measure.Rejected) as error:
        print(f"{error}. The finished runs are kept, and the same command goes on.", file=sys.stderr)
        return 1
    finally:
        if runs:
            runs.turn.close()
            print(f"held the timing lock for {sum(runs.turn.held):.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
