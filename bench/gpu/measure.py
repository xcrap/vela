"""Run workers under the benchmark lock and keep every raw result."""
import contextlib
import fcntl
import os
from pathlib import Path
import random
import threading
import time

import build
import clock
from protocol import Rejected, launch

LOCK = "/tmp/vela-benchmark.lock"
SEED = 27


class Busy(RuntimeError):
    """Another benchmark kept the lock for too long, or the time is over."""


def moment(text, now=None):
    """The next time at which a clock shows HH:MM, in seconds."""
    now = time.time() if now is None else now
    hour, minute = map(int, text.split(":"))
    day = time.localtime(now)
    found = [time.mktime((day.tm_year, day.tm_mon, day.tm_mday + more, hour, minute, 0, 0, 0, -1)) for more in (0, 1)]
    return found[0] if found[0] > now else found[1]


class Turn:
    """The machine-wide benchmark lock, entered once per round.

    Waiting for a turn can take minutes on a shared Mac, so consecutive rounds
    share one, also across sizes and workloads. After BUDGET seconds the next
    benchmark gets its chance. Call `close` before anything that is not a
    measurement, such as a build.

    The clock of the GPU falls back to its lowest state within 0.4 seconds
    after the last work. Every device program starts after a rest, so that
    its clock depends on its own work and not on the program before it.

    Nothing starts after UNTIL, if it is set. Others may have been promised a
    quiet machine from then on.
    """

    BUDGET = 20
    REST = 0.5
    UNTIL = None

    def __init__(self, path=LOCK, timeout=1800, held=None, readings=None):
        self.path, self.timeout, self.held = path, timeout, held
        self.readings = readings or clock.shared()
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

    @classmethod
    def left(cls):
        return float("inf") if cls.UNTIL is None else cls.UNTIL - time.time()

    def __enter__(self):
        if self.left() <= 0:
            self.close()
            raise Busy("the time for measurements is over")
        if self.lock:
            return self
        lock = open(self.path, "a")
        result = {"guard": threading.Lock(), "abandoned": False, "mine": False}
        waiter = threading.Thread(target=self.wait, args=(lock, result), daemon=True)
        waiter.start()
        waiter.join(min(self.timeout, self.left()))
        with result["guard"]:
            if not result["mine"]:
                result["abandoned"] = True
                raise Busy(f"{self.path} is held by another benchmark")
        # The benchmark before this one may have used the GPU until now.
        self.lock, self.begun = lock, time.monotonic()
        self.used = self.begun
        return self

    def __exit__(self, kind, *_):
        if kind or time.monotonic() - self.begun > self.BUDGET:
            self.close()

    def rest(self):
        time.sleep(max(0, self.used + self.REST - time.monotonic()))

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

    def run(self, program, workload, size, reps, readings=None, timeout=300):
        result = launch(program, workload, size, reps, timeout, readings)
        found = result["checksum"]
        if self.first is None:
            self.first = program.name, found
        if found != self.first[1]:
            raise Rejected(f"checksums differ: {self.first[0]} {self.first[1]}, {program.name} {found}")
        return result


def order(programs, key, number):
    """The order of the programs in one round.

    Every second round reverses the one before, so each program runs before
    every other one as often as after it. The order depends only on the number
    of the round, so that a plan can be measured in pieces.
    """
    found = random.Random(f"{SEED} {key} {number // 2}").sample(programs, len(programs))
    return found[::-1] if number % 2 else found


# The longest time for one process under the lock. The slowest in the plan for
# a free machine needs about 10 seconds.
LONGEST = 60


def timed(turn, agreement, program, workload, size, reps, **facts):
    """One process with the load average just before it and, for a device
    program, the clock of the GPU in every repetition."""
    if program.evidence:
        turn.rest()
    # The start in seconds since 1970. If something else used the machine, its
    # time decides which rounds to drop, and not their values.
    facts = {"program": program.name, **facts, "load": os.getloadavg()[0], "started": round(time.time(), 1)}
    if not program.evidence:
        return {**facts, **agreement.run(program, workload, size, reps, timeout=LONGEST)}
    result = agreement.run(program, workload, size, reps, turn.readings, LONGEST)
    turn.used = time.monotonic()
    return {**facts, **result}


def rounds(programs, workload, size, reps, numbers, agreement, turn):
    """Run every program once per round. Return the raw runs."""
    runs = []
    for number in numbers:
        with turn:
            for position, program in enumerate(order(programs, f"{workload} {size} {reps}", number)):
                runs.append(timed(turn, agreement, program, workload, size, reps, round=number, position=position))
    return runs


@contextlib.contextmanager
def device(program):
    """Keep a program that may use the GPU out of the measurements of others.

    Close an open turn first, since this waits for the lock like any other
    benchmark.
    """
    if not program.evidence:
        yield
        return
    turn = Turn(LOCK)
    with turn:
        try:
            yield
        finally:
            turn.close()


def prime(program):
    """Let the system inspect a new executable before its first timed launch.

    An unknown workload has to fail. Some workers prepare their inputs on the
    device before they notice.
    """
    try:
        with device(program):
            launch(program, "no-such-workload", 8, 1)
    except Rejected:
        return
    raise Rejected(f"{program.name} accepted an unknown workload")


def cold_starts(programs, workload, size, numbers, agreement, turn, work):
    """Start fresh copies of each device program with unseen kernel names."""
    runs = []
    devices = [p for p in programs if p.evidence in build.KERNELS]
    for number in numbers:
        turn.close()
        copies = []
        for program in order(devices, f"{workload} {size} cold", number):
            path = build.salted(program.command[0], work / f"cold-{program.name}-{number}",
                                build.KERNELS[program.evidence])
            copies.append(type(program)(program.name, [path, *program.command[1:]], program.evidence,
                                        program.env, program.extra))
            prime(copies[-1])
        with turn:
            for position, fresh in enumerate(copies):
                for cache in ("cleared", "filled"):
                    runs.append(timed(turn, agreement, fresh, workload, size, 1, round=number, position=position,
                                      cache=cache))
        for fresh in copies:
            Path(fresh.command[0]).unlink()
    return runs


def chosen(programs, omitted):
    """Split off the programs that workloads.json leaves out at this size."""
    left = {p.name: omitted[p.family] for p in programs if p.family in omitted}
    return [p for p in programs if p.name not in left], left


def pieces(plan, size, options):
    """What to measure at one size as (kind, first round, number of rounds)."""
    large = size in plan.get("large", [])
    count = options.large_rounds if large else options.rounds
    cold = [("cold", 0, options.cold)] if options.cold and size == min(plan["sizes"]) else []
    # A large size answers one question, whether a whole process gains.
    return cold + [("complete", 0, count)] + ([] if large else [("warm", 0, count)])


def measure(programs, workload, size, plan, options, turn, work, wanted=None):
    """Measure one size or some pieces of it. Return the raw runs, or the
    reason to reject it."""
    agreement = Agreement()
    programs, left = chosen(programs, plan.get("omit", {}).get(str(size), {}))
    row = {"size": size, "large": size in plan.get("large", []), "omitted": left}
    try:
        for kind, first, count in wanted or pieces(plan, size, options):
            numbers = range(first, first + count)
            if kind == "cold":
                runs = cold_starts(programs, workload, size, numbers, agreement, turn, work)
            else:
                reps = 1 if kind == "complete" else options.reps or plan["reps"]
                runs = rounds(programs, workload, size, reps, numbers, agreement, turn)
            row.setdefault(kind, []).extend(runs)
    except Rejected as error:
        turn.close()
        return {"size": size, "rejected": str(error)}
    return {**row, "checksum": agreement.first[1]}


def check(programs, workload, size, plan):
    """Run every program once to compare checksums. Nothing is timed, so only
    those that may use the GPU take the lock."""
    agreement = Agreement()
    programs, left = chosen(programs, plan.get("omit", {}).get(str(size), {}))
    runs = []
    try:
        for program in programs:
            with device(program):
                runs.append({"program": program.name, "round": 0, **agreement.run(program, workload, size, 1)})
    except Rejected as error:
        return {"size": size, "rejected": str(error)}
    return {"size": size, "omitted": left, "complete": runs, "checksum": agreement.first[1]}
