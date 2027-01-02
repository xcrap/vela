#!/usr/bin/env python3
"""Measure the numbers that decide whether the bridge runs a loop on the GPU.

    python3 -B tools/darwin/gpu/thresholds.py FOLDER [PART...]

single  the least work of one loop, not_worth() in bridge.m
base    the least work of a step loop, worth_batch(). batches.py decides it.
step    how much each step adds to that
wait    how long a loop waits for its shader, patience()
idle    the least work of a loop that counts, like a histogram. An image in
        one color makes all threads meet at three counters.
groups  the most threads in a group, in encode.m

rules.py says how a value follows from the times. Each part starts with the two
neighbours of the present value and goes on only in a direction that passed.

Each process runs one loop on the CPU or the device. Its first time counts for
a program that runs a loop once: the GPU rested for half a second and has its
lowest clock. The median of the others counts for a program that repeats it.
single, base and step need a gain in both cases, so the worse of the two ratios
counts. wait and idle look at the first time only. groups compares the device
time of the repetitions, multiplied by the clock.

The CPU computes before each timed run, because its clock is low after a pause.
The shaders go to a cache of their own, which metal.py removes at the end.

The FOLDER keeps the program and every process as one line of runs.jsonl. The
same command goes on after an interruption. Nothing starts under the timing
lock once --minutes are over. All loops here have a known length. The estimate
of a `while` can be wrong in both directions, and no threshold makes up for it.
"""
import argparse
import functools
import json
import math
import os
from pathlib import Path
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time

import rules

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(ROOT / "bench/gpu"), str(ROOT / "packages/vela/bootstrap/gpu")]
import build as workers  # noqa: E402
import measure  # noqa: E402
import metal  # noqa: E402

LONGEST = 20  # seconds for one process, which usually needs less than one
REST = 500  # milliseconds after which the GPU is back at its lowest clock
REPS = 4
PLACES = {"one": "count", "many": "count"}
SINGLE = ("add", "roots", "blend", "mix", "lookup", "divide")
STEPPED = ("walk", "hash")
BATCHES = set(STEPPED)  # the kinds that run as one batch, batches.py adds more
LONG = (*SINGLE, "series")
WAITING = [5.7e6 * 2**k for k in range(7)]  # the work of the loops that wait
GROUPED = {"mix": 1000000, "lookup": 8000000, "turn": 4000000, "dust": 262144}
MOST = 1 << 24  # no Vela array is longer

# The ladders with the place of the present value, and the gain of a step. The
# bridge has no value of its own for idle. If that one moves, the estimate of an
# update in cost.vel is too low. wait is no ladder: each choice has the wait for
# one operation and the least wait, in nanoseconds.
LADDERS = {
    "single": ([1e6, 2e6, 4e6, 8e6, 16e6], 2, 0.1),
    "batch base": ([2e6, 4e6, 8e6, 16e6, 32e6], 2, 0.1),
    "batch step": ([8192, 16384, 32768, 65536, 131072], 2, 0.1),
    "wait": ([*((rate, 20e6) for rate in (0.0625, 0.125, 0.25, 0.5, 1.0)), (0.25, 10e6), (0.25, 40e6)], 2, 0.05),
    "idle": ([4e6, 8e6, 16e6, 32e6], 0, 0.1),
    "groups": ([64, 128, 256, 512, 1024], 2, 0.05),
}
# The same values in the sources. Another one there makes the ladders wrong.
PRESENT = {"bridge.m": ("if (work < 4000000 ", "work >= 8000000 + steps * 32768", "return work / 4.0;", "return cpu < 20e6 ? 0 :"),
           "encode.m": ("return 256;",)}


def shown(value):
    return f"{value:,.0f}" if value >= 10 else f"{value:g}"


class Stopped(RuntimeError):
    """A run that says nothing about a threshold."""


def launch(program, kind, size, steps, reps, rest, **settings):
    """One process with the clock of the GPU in every repetition."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("VELA_GPU")}
    env |= settings
    if settings["VELA_GPU"] != "off":
        # The bridge prints a line for each offer, about 1.4 us. On the CPU a
        # step loop would pay for that in every step.
        env |= {"VELA_GPU_TRACE": "1", "VELA_GPU_WORK": "1"}
    clock = measure.clock.shared()
    lines, marks = [], []
    with tempfile.TemporaryFile() as trace:
        child = subprocess.Popen([program, kind, *map(str, (size, steps, reps, rest))], env=env,
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=trace)
        late = threading.Event()
        guard = threading.Timer(LONGEST, lambda: (late.set(), child.kill()))
        guard.start()
        try:
            with child.stdout:
                for line in child.stdout:
                    if clock.reader and line.startswith((b"setup ", b"sample ")):
                        marks.append(clock.mark())
                    lines.append(line.decode())
            status = child.wait()
        finally:
            guard.cancel()
            if child.poll() is None:
                child.kill()
                child.wait()
        trace.seek(0)
        said = trace.read().decode("utf-8", "replace")
    name = f"{kind} {size} {settings}"
    if late.is_set():
        raise Stopped(f"{name} took longer than {LONGEST} s")
    if status:
        raise Stopped(f"{name} ended with {status}: {said[-300:]}")
    if settings["VELA_GPU"] != "off" and " fallback " in said:
        raise Stopped(f"{name} did not stay on the device: {re.search('.* fallback .*', said)[0]}")
    place = PLACES.get(kind, kind)
    offers = re.findall(rf"offer place={place} work=(\d+)", said)
    if settings["VELA_GPU"] != "off" and not offers:
        raise Stopped(f"the compiler did not offer the loop of {name}")
    # A batch that never opened would run its loops one by one, without a word.
    what = "batch" if kind in BATCHES else r"dispatch kernel=\S+"
    device = re.findall(rf"^vela-gpu: {what} place={place} .*?\bgpu_ns=(\d+)", said, re.M)
    if settings["VELA_GPU"] != "off" and len(device) != reps + 1:
        raise Stopped(f"{name} ran {reps + 1} times, but {len(device)} times on the device")
    return {"setup": int(lines[0].split()[1]), "samples": [int(x.split()[1]) for x in lines if x.startswith("sample ")],
            "result": lines[-1].strip(), "work": int(offers[0]) if offers else None, "gpu": [int(x) for x in device][-reps:],
            "clock": clock.between(marks)}


class Runs:
    """Every process of a measurement, in a file that only grows."""

    def __init__(self, folder, launch=launch, turn=None, name="runs.jsonl"):
        self.folder, self.path, self.launch = folder, folder / name, launch
        self.program = folder / "thresholds"
        self.turn = turn or measure.Turn(measure.LOCK, held=[])
        self.done = {}
        if self.path.exists():
            whole = [line for line in self.path.read_text().splitlines(True) if line.endswith("\n")]
            self.path.write_text("".join(whole))  # without a line that an interruption cut off
            self.done = {tuple(run["key"]): run for run in map(json.loads, whole)}

    def keep(self, key, *arguments, **settings):
        """Run one process, unless the file has it already."""
        if key not in self.done:
            facts = {"key": key, "started": round(time.time(), 1), "load": os.getloadavg()[0]}
            self.store(facts | self.launch(*arguments, **settings))
        return self.done[key]

    def store(self, *runs):
        # One write, so that runs which belong together stay together.
        with self.path.open("a") as file:
            file.write("".join(json.dumps(run) + "\n" for run in runs))
        self.done |= {tuple(run["key"]): run for run in runs}

    def each(self, kind):
        """The estimated work of one iteration, or of one in a single step."""
        with self.turn:
            run = self.keep(("estimate", kind), self.program, kind, 100000, 1, 1, 0, VELA_GPU="force")
        return run["work"] / 100000

    def rounds(self, label, count, cases, reps=REPS, rest=REST):
        """cases maps a name to (kind, size, steps, settings). Return the runs
        of each name in the order of the rounds."""
        def key(number, name):
            return (label, number, *name)
        for number in range(count):
            names = [name for name in random.Random(f"{label} {number}").sample(list(cases), len(cases))
                     if key(number, name) not in self.done]
            if not names:
                continue
            with self.turn:
                began = time.time()
                for name in names:
                    kind, size, steps, settings = cases[name]
                    self.keep(key(number, name), self.program, kind, size, steps, reps, rest, **settings)
            # During a run on the CPU only the desktop uses the GPU.
            clocks = [self.done[key(number, name)]["clock"] for name in names if cases[name][3]["VELA_GPU"] != "off"]
            print(f"  {time.strftime('%H:%M:%S', time.localtime(began))} {label}, round {number + 1} of {count}, "
                  f"{time.time() - began:.1f} s, load {os.getloadavg()[0]:.1f}, GPU clock "
                  f"{span(c[:1] for c in clocks)} first, {span(c[1:] for c in clocks)} repeated", flush=True)
        found = {name: [self.done[key(number, name)] for number in range(count)] for name in cases}
        results = {}
        for name, runs in found.items():
            kind, size, steps, _ = cases[name]
            results.setdefault((kind, size, steps), set()).update(run["result"] for run in runs)
        wrong = [case for case, values in results.items() if len(values) > 1]
        if wrong:
            raise Stopped(f"the results differ: {wrong}")
        return found


def span(readings):
    """The lowest and the highest clock in some lists of readings."""
    found = [clock["mhz"] for some in readings for clock in some if clock]
    return f"{min(found)} to {max(found)} MHz" if found else "not read"


def first(run):
    return run["samples"][0]


def warm(run):
    return statistics.median(run["samples"][1:])


def sides(runs, label, rounds, loops, reps=REPS):
    """The runs of each (kind, size, steps) on the CPU and on the device."""
    cases = {(*map(str, loop), mode): (*loop, {"VELA_GPU": mode}) for loop in loops for mode in ("off", "force")}
    found = runs.rounds(label, rounds, cases, reps)
    return {loop: [found[(*map(str, loop), mode)] for mode in ("off", "force")] for loop in loops}


def least_work(runs, part, kinds, steps, total, times, rounds, low, high, up):
    """A step of a least work. Loops between the two values change sides."""
    middle = math.sqrt(total(low) * total(high))
    loops = [(kind, min(round(middle / runs.each(kind) / steps), MOST - 1), steps) for kind in kinds]
    found = sides(runs, f"{part} {shown(low)} to {shown(high)}", rounds, loops)
    return {loop[0]: [max(time(c) / time(d) if up else time(d) / time(c) for time in times) for c, d in zip(cpu, device)]
            for loop, (cpu, device) in found.items()}


def shaders():
    """The folder of the compiled shaders that only this process and its
    programs use, see metal.py."""
    return metal.caches() / os.environ[metal.CACHE] / "com.apple.metal"


def forget_shaders():
    """Make all shaders new again. The folder com.apple.metalfe beside them
    stays. It holds the standard library of Metal, which every user has."""
    if not os.environ[metal.CACHE].startswith("local.vela.tests."):
        raise RuntimeError("This is not the shader cache of a test. Nothing was deleted.")
    if shaders().exists():
        shutil.rmtree(shaders())


def setups(runs, rounds):
    """How long each round waited for a shader that nobody compiled before,
    and for one that the system remembers."""
    found = {"new": [], "known": []}
    for number in range(rounds):
        keys = {state: ("setup", number, state) for state in found}
        if not all(key in runs.done for key in keys.values()):
            with runs.turn:
                forget_shaders()
                facts = {"started": round(time.time(), 1), "load": os.getloadavg()[0]}
                # Without a filled cache, "known" would be new as well.
                pair = [runs.launch(runs.program, "mix", 100000, 1, 1, 0, VELA_GPU="force") for _ in found]
            runs.store(*({"key": key, **facts, **run} for key, run in zip(keys.values(), pair)))
        for state, key in keys.items():
            run = runs.done[key]
            found[state].append(max(run["setup"] - first(run), 0))
    return found


def waits(runs, ready, rounds):
    """The work, setup, CPU and device time of many loops in every round. Each
    kind runs with little and with much work, and both times of the loops
    between them lie on a line."""
    ends = {kind: [(kind, min(round(work / runs.each(kind)), MOST - 1), 1) for work in (WAITING[0], WAITING[-1])]
            for kind in LONG}
    found = sides(runs, "wait", rounds, [loop for pair in ends.values() for loop in pair], 1)

    def between(work, side, number, pair):
        (w0, t0), (w1, t1) = ((found[loop][1][number]["work"], first(found[loop][side][number])) for loop in pair)
        return t0 + (t1 - t0) * (work - w0) / (w1 - w0)
    return {(state, kind, work): [(work, times[r], between(work, 0, r, pair), between(work, 1, r, pair)) for r in range(rounds)]
            for state, times in ready.items() for kind, pair in ends.items() for work in WAITING
            if work <= 1.01 * found[pair[1]][1][0]["work"]}


def cycles(run):
    """Device time times clock in the repetitions, or None without a clock."""
    found = [time * clock["mhz"] for time, clock in list(zip(run["gpu"], run["clock"]))[1:] if clock]
    return statistics.median(found) if found else None


def against(run, other):
    """Device cycles of one run over those of another. These loops are so short
    that the clock makes more difference than the group. A pair without
    readings counts as equal, which never helps a change."""
    a, b = cycles(run), cycles(other)
    return a / b if a and b else 1.0


def group_sizes(runs, rounds, low, high, up):
    cases = {(kind, str(most)): (kind, size, 1, {"VELA_GPU": "force", "VELA_GPU_GROUP": str(most)})
             for kind, size in GROUPED.items() for most in (low, high)}
    found = runs.rounds(f"groups {shown(low)} to {shown(high)}", rounds, cases, rest=0)
    now, then = (str(low), str(high)) if up else (str(high), str(low))

    return {kind: [against(b, a) for a, b in zip(found[kind, now], found[kind, then])] for kind in GROUPED}


def ladder(name, times):
    """Walk from the present value while the steps pass. times(low, high, up)
    gives the ratios of one step."""
    values, now, gain = LADDERS[name]

    def steps(direction):
        found, at = [], now
        while 0 <= at + direction < len(values):
            low, high = sorted((values[at], values[at + direction]))
            rows = times(low, high, direction > 0)
            if not rows:
                print(f"{name} {shown(values[at])} to {shown(values[at + direction])}: no loop lies between them")
                break
            step = rules.step(rows, gain)
            print(f"{name} {shown(values[at])} to {shown(values[at + direction])}: {step['ratio']:.2f} times as long, a gain of "
                  f"{gain:.0%} in {step['wins']} of {step['rounds']} rounds and {step['needed']} needed, slowest "
                  f"{step['slowest'][0]} with {step['slowest'][1]:.2f}, {'PASSES' if step['passes'] else 'fails'}")
            for kind, ratios in rows.items():
                low_, middle, high_ = statistics.quantiles(ratios, n=4)
                print(f"    {kind:20} {middle:.2f}, middle half {low_:.2f} to {high_:.2f}")
            found.append(step)
            if not step["passes"]:
                break
            at += direction
        return found
    new = rules.walk(values, now, steps(-1), steps(1))
    print(f"RESULT {name}: {shown(values[now])} " + ("stays" if new == values[now] else f"becomes {shown(new)}"), flush=True)
    return new


def parts(runs, rounds):
    both = (first, warm)

    def wait():
        choices, place, _ = LADDERS["wait"]
        names = {(rate, least): f"{rate:g} from {least / 1e6:g} ms" for rate, least in choices}
        now = choices[place]
        ready = setups(runs, rounds)
        for state, times in ready.items():
            print(f"{state} shaders after {min(times) / 1e6:.1f} to {max(times) / 1e6:.1f} ms, "
                  f"median {statistics.median(times) / 1e6:.1f}")
        chosen, rows = rules.patience(waits(runs, ready, rounds), choices, now)
        for choice, row in rows.items():
            print(f"wait {names[choice]}: {row['ratio']:.2f} times as long as with {names[now]}, a gain of 5% in {row['wins']} of {rounds} "
                  f"rounds, worst loop {row['worst']:.2f} times its better choice, {'PASSES' if row['passes'] else 'fails'}")
        print(f"RESULT wait: {names[now]} " + ("stays" if chosen == now else f"becomes {names[chosen]}"), flush=True)

    def base():
        ladder("batch base", functools.partial(least_work, runs, "batch base", STEPPED, 10, lambda base: base + 10 * 32768,
                                               both, rounds))

    def step():
        ladder("batch step", functools.partial(least_work, runs, "batch step", STEPPED, 1000, lambda each: 8e6 + 1000 * each,
                                               both, rounds))
    return {
        "single": lambda: ladder("single", functools.partial(least_work, runs, "single", SINGLE, 1, float, both, rounds)),
        "base": base,
        "step": step,
        "wait": wait,
        "idle": lambda: ladder("idle", functools.partial(least_work, runs, "idle", ("one", "many"), 1, float, (first,), rounds)),
        "groups": lambda: ladder("groups", functools.partial(group_sizes, runs, rounds)),
    }


def own_shaders(runs, kind):
    """Run a loop on the device and see that its shaders went to our cache."""
    with runs.turn:
        runs.launch(runs.program, kind, 64, 1, 1, 0, VELA_GPU="force")
    if not [*shaders().glob("*/*.data")]:
        raise Stopped(f"{shaders()} is empty, so the shaders went to the cache of all other programs")


def prepare(folder, text=HERE / "thresholds.vel"):
    """Build the program once. Later calls must meet the same one."""
    for name, texts in PRESENT.items():
        source = (HERE / name).read_text()
        if missing := [text for text in texts if text not in source]:
            raise Stopped(f"{name} has no {missing[0]!r}, adapt the ladders first")
    folder.mkdir(parents=True, exist_ok=True)
    program, kept = folder / "thresholds", folder / "program.json"
    if not kept.exists():
        if (folder / "runs.jsonl").exists():
            raise Stopped(f"{folder} has runs without their program, use a fresh folder")
        done = subprocess.run(["./vela", "build", text, "-o", program, "--with-gpu"], cwd=ROOT,
                              env={**os.environ, "VELA_GPU_TEST": "1"}, capture_output=True, text=True)
        if done.returncode:
            raise Stopped(f"the build failed: {done.stderr}")
        kept.write_text(json.dumps({"digest": workers.digest(program), "revision": workers.revision(),
                                    "machine": workers.machine()}, indent=1) + "\n")
    if json.loads(kept.read_text())["digest"] != workers.digest(program):
        raise Stopped(f"{program} changed since the first run")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("folder", type=Path)
    parser.add_argument("parts", nargs="*", help="all by default, in the order above")
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--minutes", type=float, default=25)
    parser.add_argument("--trial", action="store_true", help="two rounds that decide nothing, in a file of their own")
    options = parser.parse_args()
    if options.trial:
        options.rounds = 2
    elif options.rounds < rules.ROUNDS:
        parser.error(f"use at least {rules.ROUNDS} rounds")
    options.folder = options.folder.resolve()
    runs = None
    try:
        prepare(options.folder)
        measure.Turn.UNTIL = time.time() + 60 * options.minutes
        if options.trial:
            (options.folder / "trial.jsonl").unlink(missing_ok=True)
        runs = Runs(options.folder, name="trial.jsonl" if options.trial else "runs.jsonl")
        own_shaders(runs, "mix")
        every = parts(runs, options.rounds)
        if unknown := set(options.parts) - set(every):
            parser.error(f"no such part: {', '.join(sorted(unknown))}")
        for name in options.parts or every:
            began = time.time()
            every[name]()
            print(f"{name} took {time.time() - began:.0f} s\n", flush=True)
    except (Stopped, measure.Busy, measure.Rejected) as error:
        print(f"{error}. The finished runs are kept, and the same command goes on.", file=sys.stderr)
        return 1
    finally:
        if runs:
            runs.turn.close()
            print(f"held the timing lock for {sum(runs.turn.held):.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
