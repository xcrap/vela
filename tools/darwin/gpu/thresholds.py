#!/usr/bin/env python3
"""Measure the numbers that decide whether the bridge runs a loop on the GPU.

    python3 -B tools/darwin/gpu/thresholds.py [single] [batch] [wait]

single  the least work of one loop, worth() in bridge.m
batch   the least work of a step loop, worth_batch()
wait    how long a loop waits for its shader, patience()

Each part runs the same binary on the CPU and on the device in random order.
It holds the machine's timing lock for one kind of loop at a time, less than a
minute with the usual number of rounds, and builds outside of it.

The clock of the device changes with its load, on an M4 Pro between 338 and
1,578 MHz. A program that offers a loop now and then meets a low one. So every
table is there twice, for a device time that one sample in ten stays below, and
for one that one in ten exceeds. The two mean something only if the run met
both ends. bench/gpu/clock.py can read the clock.

For each candidate value a table shows how much slower the resulting choice is
than the better of CPU and device, over all sizes. The value with the smallest
loss is the best one, but a busy machine moves it. Repeat the run before you
change a number.

All loops here have a known length. The estimate of a `while` can be wrong in
both directions: a Mandelbrot counts 242 operations for each pixel, whether it
may take 40 steps or 40,000. No threshold makes up for that.
"""
import argparse
import collections
import contextlib
import fcntl
import json
import math
import os
from pathlib import Path
import random
import re
import statistics
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
LOCK = Path("/tmp/vela-benchmark.lock")
SINGLE = ("add", "roots", "blend", "mix", "lookup", "divide")
STEPPED = ("walk", "hash")
Point = collections.namedtuple("Point", "kind steps work cpu fast slow")
STATES = ("fast", "slow")


@contextlib.contextmanager
def quiet():
    with LOCK.open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def build(folder, name, salt=0):
    """A test build, which reports the estimate of each offered loop. A salt
    changes every shader, so that no cache of the system knows them."""
    source = folder / f"{name}.vel"
    text = (HERE / "thresholds.vel").read_text()
    source.write_text(text.replace("1013904223", str(1013904223 + salt)).replace("f32(1.5)", f"f32({1.5 + salt / 2**20})")
                      .replace("f32(1.0)", f"f32({1 + salt / 2**20})").replace("f32(0.99)", f"f32({0.99 - salt / 2**20})"))
    subprocess.run(["./vela", "build", source, "-o", folder / name, "--with-gpu"], cwd=ROOT, check=True,
                   capture_output=True, env={**os.environ, "VELA_GPU_TEST": "1"})
    return folder / name


def run(program, mode, kind, size, steps, reps):
    env = {k: v for k, v in os.environ.items() if not k.startswith("VELA_GPU")}
    env |= {"VELA_GPU": mode, "VELA_GPU_TRACE": "1", "VELA_GPU_WORK": "1"}
    done = subprocess.run([program, kind, str(size), str(steps), str(reps)], env=env, text=True,
                          capture_output=True, check=True)
    samples = [int(x) for x in re.findall(r"^sample (\d+)", done.stdout, re.M)]
    offers = [int(x) for x in re.findall(rf"offer place={kind} work=(\d+)", done.stderr)]
    setup = int(re.search(r"^setup (\d+)", done.stdout, re.M)[1])
    return samples, offers[:1], setup, done.stdout.splitlines()[-1]


def measure(program, kinds, totals, steps, rounds, reps=6):
    points = []
    for kind in kinds:
        for count in steps:
            # The estimate of a step loop is the sum over its steps.
            each = run(program, "force", kind, 100000, count, 1)[1][0] / 100000
            # A Vela array cannot be longer than this.
            sizes = [size for size in (max(int(total / each), 64) for total in totals) if size < 1 << 24]
            times = {(size, mode): [] for size in sizes for mode in ("off", "force")}
            results = {size: set() for size in sizes}
            with quiet():
                for _ in range(rounds):
                    for size, mode in random.sample(list(times), len(times)):
                        samples, _, _, result = run(program, mode, kind, size, count, reps)
                        times[size, mode] += samples[1:]
                        results[size].add(result)
            for size in sizes:
                if len(results[size]) != 1:
                    raise SystemExit(f"{kind} {size}: the results differ")
                # Other programs interrupt a long loop on the CPU, which says
                # nothing about the loop.
                cpu = sorted(times[size, "off"])[len(times[size, "off"]) // 10]
                device = sorted(times[size, "force"])
                tenth = len(device) // 10
                point = Point(kind, count, each * size, cpu, device[tenth], device[-1 - tenth])
                points.append(point)
                print(f"{kind:7} steps {count:5} n {size:8} work {point.work / 1e6:6.1f}M  cpu {cpu / 1e3:9.1f} us"
                      f"  device {point.fast / 1e3:9.1f} to {point.slow / 1e3:9.1f} us"
                      f"  {cpu / point.fast:6.2f}x to {cpu / point.slow:6.2f}x", flush=True)
    return points


def table(title, candidates, losses):
    """losses(candidate, state) lists how many times slower a choice is than
    the better one, for each case."""
    print(f"\n{title:24}" + "".join(f"  {state:>5}: mean loss  worst" for state in STATES))
    for candidate in candidates:
        line = f"{str(candidate):24}"
        for state in STATES:
            found = losses(candidate, state)
            line += f"  {math.exp(statistics.mean(map(math.log, found))) - 1:16.1%} {max(found):5.2f}x"
        print(line)
    print(flush=True)


def choice(points, accept):
    def losses(candidate, state):
        return [(getattr(p, state) if accept(candidate, p) else p.cpu) / min(p.cpu, getattr(p, state)) for p in points]
    return losses


def waiting(folder, program, rounds):
    """Time of the first run with a shader nobody has compiled yet, and with
    one that the system remembers, against the time of the loop on the CPU."""
    fresh = [build(folder, f"fresh{turn}", random.randrange(1, 1000)) for turn in range(rounds)]
    with quiet():
        setups = {name: [run(one, "force", "mix", 100000, 1, 1)[2] for one in fresh] for name in ("new", "known")}
    for name, times in setups.items():
        print(f"{name} shaders ready after {min(times) / 1e6:.1f} to {max(times) / 1e6:.1f} ms, median {statistics.median(times) / 1e6:.1f}")
    # Waiting only pays for loops that take longer than the setup. Most kinds
    # reach the longest array before that, so the large sizes are few.
    points = measure(program, SINGLE, (8e6, 24e6, 72e6, 216e6, 648e6), (1,), 2, reps=3)
    for kind in SINGLE:
        print(f"{kind:7} {statistics.median(p.cpu / p.work for p in points if p.kind == kind):.3f} ns per operation on the CPU")

    # The program runs each loop once: it waits, then uses the device or the CPU.
    def losses(patience, state):
        found = []
        for p in some:
            for setup in setups["new"] + setups["known"]:
                wait, device = patience * p.work, setup + getattr(p, state)
                found.append((device if setup <= wait else wait + p.cpu) / min(device, p.cpu))
        return found
    for least, most in ((0, 1e8), (1e8, math.inf)):
        some = [p for p in points if least <= p.work < most]
        if some:
            table(f"wait, {'over' if least else 'under'} 100M", (0, 0.05, 0.1, 0.25, 0.5, 1, 2), losses)
    return setups, points


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("parts", nargs="*", help="single, batch and wait, all by default")
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--json", type=Path, help="a new file for the medians")
    options = parser.parse_args()
    parts = options.parts or ["single", "batch", "wait"]
    if set(parts) - {"single", "batch", "wait"}:
        parser.error("the parts are single, batch and wait")
    if options.json and options.json.exists():
        parser.error(f"{options.json} exists")
    kept = {"load": os.getloadavg()}
    print("load %.0f %.0f %.0f" % os.getloadavg())
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        program = build(folder, "thresholds")
        if "single" in parts:
            sizes = [2**k * 1e6 for k in range(-1, 6)]
            points = kept["single"] = measure(program, SINGLE, sizes, (1,), options.rounds)
            table("single loop from", sizes, choice(points, lambda least, p: p.work >= least))
        if "batch" in parts:
            points = kept["batch"] = measure(program, STEPPED, [2**k * 1e6 for k in range(1, 7)], (10, 100, 1000), options.rounds)
            table("batch from, per step", [(a, b) for a in (2e6, 4e6, 8e6, 16e6) for b in (8192, 16384, 32768, 65536)],
                  choice(points, lambda least, p: p.work >= least[0] + p.steps * least[1]))
        if "wait" in parts:
            kept["wait"] = waiting(folder, program, options.rounds)
    print("load %.0f %.0f %.0f" % os.getloadavg())
    if options.json:
        options.json.write_text(json.dumps(kept, indent=1) + "\n")


if __name__ == "__main__":
    main()
