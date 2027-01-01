"""Run workers under the benchmark lock and keep every raw result."""
import fcntl
import os
from pathlib import Path
import random
import threading
import time

import build
from protocol import Rejected, launch

LOCK = "/tmp/vela-benchmark.lock"
SEED = 27


class Busy(RuntimeError):
    """Another benchmark kept the lock for too long."""


class Turn:
    """The machine-wide benchmark lock, entered once per round.

    Waiting for a turn can take minutes on a shared Mac, so consecutive rounds
    share one. After BUDGET seconds the next benchmark gets its chance. Never
    build or test while holding it. `close` ends the turn early.
    """

    BUDGET = 20

    def __init__(self, path=LOCK, timeout=1800, held=None):
        self.path, self.timeout, self.held = path, timeout, held
        self.lock = None

    def wait(self, lock, result):
        # Waiting in the kernel keeps our place in the queue. Polling would
        # lose every time against programs that do.
        fcntl.flock(lock, fcntl.LOCK_EX)
        with result["guard"]:
            if result["abandoned"]:
                lock.close()
            else:
                result["mine"] = True

    def __enter__(self):
        if self.lock:
            return self
        lock = open(self.path, "a")
        result = {"guard": threading.Lock(), "abandoned": False, "mine": False}
        waiter = threading.Thread(target=self.wait, args=(lock, result), daemon=True)
        waiter.start()
        waiter.join(self.timeout)
        with result["guard"]:
            if not result["mine"]:
                result["abandoned"] = True
                raise Busy(f"{self.path} is held by another benchmark")
        self.lock, self.begun = lock, time.monotonic()
        return self

    def __exit__(self, kind, *_):
        if kind or time.monotonic() - self.begun > self.BUDGET:
            self.close()

    def close(self):
        if self.lock:
            self.lock.close()
            self.lock = None
            if self.held is not None:
                self.held.append(time.monotonic() - self.begun)


class Agreement:
    """The checksum that all programs of one workload and size must return."""

    def __init__(self):
        self.first = None

    def run(self, program, workload, size, reps):
        result = launch(program, workload, size, reps)
        found = result["checksum"]
        if self.first is None:
            self.first = program.name, found
        if found != self.first[1]:
            raise Rejected(f"checksums differ: {self.first[0]} {self.first[1]}, {program.name} {found}")
        return result


def rounds(programs, workload, size, reps, count, agreement, turn, rng):
    """Run every program once per round. Return the raw runs.

    Every second round reverses the random order of the one before, so each
    program runs before every other one as often as after it.
    """
    runs, order = [], []
    for number in range(count):
        order = order[::-1] if number % 2 else rng.sample(programs, len(programs))
        with turn:
            for position, program in enumerate(order):
                load = os.getloadavg()[0]
                result = agreement.run(program, workload, size, reps)
                runs.append({"program": program.name, "round": number, "position": position,
                             "load": load, **result})
    turn.close()
    return runs


def prime(program):
    """Let the system inspect a new executable before its first timed launch.

    An unknown workload has to fail before any work or dispatch.
    """
    try:
        launch(program, "no-such-workload", 8, 1)
    except Rejected:
        return
    raise Rejected(f"{program.name} accepted an unknown workload")


def cold_starts(programs, workload, size, count, agreement, turn, rng, work):
    """Start fresh copies of each device program with unseen kernel names."""
    runs = []
    devices = [p for p in programs if p.evidence in build.KERNELS]
    for number in range(count):
        copies = []
        for program in rng.sample(devices, len(devices)):
            path = build.salted(program.command[0], work / f"cold-{program.name}-{number}",
                                build.KERNELS[program.evidence])
            copies.append(type(program)(program.name, [path, *program.command[1:]], program.evidence,
                                        program.env, program.extra))
            prime(copies[-1])
        with turn:
            for position, fresh in enumerate(copies):
                for cache in ("cleared", "filled"):
                    load = os.getloadavg()[0]
                    result = agreement.run(fresh, workload, size, 1)
                    runs.append({"program": fresh.name, "round": number, "position": position,
                                 "cache": cache, "load": load, **result})
        # Preparing the next copies is not a measurement.
        turn.close()
        for fresh in copies:
            Path(fresh.command[0]).unlink()
    return runs


def chosen(programs, omitted):
    """Split off the programs that workloads.json leaves out at this size."""
    left = {p.name: omitted[p.family] for p in programs if p.family in omitted}
    return [p for p in programs if p.name not in left], left


def measure(programs, workload, size, plan, options, turn, work):
    """Measure one size. Return its raw runs, or the reason to reject it."""
    rng = random.Random(f"{SEED} {workload} {size}")
    agreement = Agreement()
    programs, left = chosen(programs, plan.get("omit", {}).get(str(size), {}))
    large = size in plan.get("large", [])
    count = options.large_rounds if large else options.rounds
    row = {"size": size, "large": large, "omitted": left}
    try:
        if options.cold and size == min(plan["sizes"]):
            row["cold"] = cold_starts(programs, workload, size, options.cold, agreement, turn, rng, work)
        row["complete"] = rounds(programs, workload, size, 1, count, agreement, turn, rng)
        # A large size answers one question, whether a whole process gains.
        if not large:
            row["warm"] = rounds(programs, workload, size, options.reps or plan["reps"], count,
                                 agreement, turn, rng)
    except Rejected as error:
        turn.close()
        return {"size": size, "rejected": str(error)}
    return {**row, "checksum": agreement.first[1]}


def check(programs, workload, size, plan, turn=None):
    """Run every program once. Under a turn the times serve as an estimate."""
    agreement = Agreement()
    programs, left = chosen(programs, plan.get("omit", {}).get(str(size), {}))
    runs = []
    try:
        for program in programs:
            if turn:
                with turn:
                    result = agreement.run(program, workload, size, 1)
            else:
                result = agreement.run(program, workload, size, 1)
            runs.append({"program": program.name, "round": 0, **result})
    except Rejected as error:
        if turn:
            turn.close()
        return {"size": size, "rejected": str(error)}
    return {"size": size, "omitted": left, "complete": runs, "checksum": agreement.first[1]}
