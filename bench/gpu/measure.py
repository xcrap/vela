"""Run workers under the benchmark lock and keep every raw result."""
import contextlib
import fcntl
import os
import random
import threading
import time

import build
import clock
import report
from protocol import Ready, Rejected, launch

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
    after the last work. Every program starts after a rest, so that this clock
    depends on its own work and not on the program before it. A rest lets the
    clock of the CPU fall as well. So the same work on one core follows every
    rest, and no program gets one without the other. A rest before the device
    programs alone once made their CPU code look two to six times slower.

    The GPU has nothing to do during that work, so it is a part of the rest and
    does not come on top of it.

    A program that never uses the GPU needs only the work and not the rest.
    With EVERY = False it starts without one, which saves much time. The
    clocks in the report show whether that made a difference.

    Nothing starts after UNTIL, if it is set. Others may have been promised a
    quiet machine from then on.
    """

    BUDGET = 20
    REST = 0.6
    EVERY = True
    UNTIL = None

    def __init__(self, path=LOCK, timeout=1800, held=None, readings=None):
        self.path, self.timeout, self.held = path, timeout, held
        self.ready = Ready()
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

    def rest(self, program):
        """Bring the machine into the state in which every program starts.
        Return the clock that the CPU reached."""
        if self.EVERY or program.evidence:
            time.sleep(max(0, self.used + self.REST - Ready.WARM - time.monotonic()))
        return self.ready()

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
    """One process with the load average just before it, the clock of the CPU
    and, for a device program, that of the GPU in every repetition."""
    reached = turn.rest(program)
    # The start in seconds since 1970. If something else used the machine, its
    # time decides which rounds to drop, and not their values.
    facts = {"program": program.name, **facts, "load": os.getloadavg()[0], "started": round(time.time(), 1),
             "ready_ghz": reached}
    result = agreement.run(program, workload, size, reps, turn.readings if program.evidence else None, LONGEST)
    if program.evidence or turn.EVERY:
        turn.used = time.monotonic()
    return {**facts, **result}


def rounds(programs, workload, size, reps, numbers, agreement, turn, fewer={}):
    """Run every program once per round. Return the raw runs.

    `fewer` names programs with fewer repetitions or only the first rounds."""
    runs = []
    for number in numbers:
        with turn:
            for position, program in enumerate(order(programs, f"{workload} {size} {reps}", number)):
                own = fewer.get(program.name, {})
                if number < own.get("rounds", number + 1):
                    runs.append(timed(turn, agreement, program, workload, size, own.get("reps", reps), round=number,
                                      position=position))
    return runs


# Most of the time of a comparison once went into CPU loops of 50 to 500 ms
# that were repeated 20 times in each of nine processes. Their median needs
# less. The rule looks at the time alone and only at CPU programs, and the plan
# applies it before anything is measured.
REPEATED = 0.3  # seconds of repetitions after the first one that are enough
LEAST = 5  # the fewest repetitions
SLOW = 0.5  # seconds. A longer CPU process runs in the fewest rounds that can prove a win


def fewer(reps, sample, process, count, kind):
    """What a CPU program may leave out, from the seconds of one repetition and
    of a process with one."""
    found = {}
    if kind == "warm" and sample * (reps - 1) > REPEATED and reps > LEAST:
        # One more than the time needs, since the first one is not counted.
        enough = min(reps, max(LEAST, 2 + int(REPEATED / sample)))
        if enough < reps:
            found["reps"] = enough
    if process + sample * (found.get("reps", reps) - 1) * (kind == "warm") > SLOW and count > report.ROUNDS:
        found["rounds"] = report.ROUNDS
    return found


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


def fill(programs, workload, size, agreement, turn):
    """Run each device program once without timing it. Its shaders are in the
    cache afterwards, and macOS has inspected a new executable."""
    for program in programs:
        if program.evidence:
            with turn:
                agreement.run(program, workload, size, 1, timeout=LONGEST)
                turn.used = time.monotonic()


def cold_starts(programs, workload, size, numbers, agreement, turn):
    """Start each device program without compiled shaders and then with them."""
    runs = []
    devices = [p for p in programs if p.evidence in build.BUNDLED]
    for number in numbers:
        with turn:
            for position, program in enumerate(order(devices, f"{workload} {size} cold", number)):
                build.forget_shaders(program.command[0])
                for cache in ("cleared", "filled"):
                    runs.append(timed(turn, agreement, program, workload, size, 1, round=number, position=position,
                                      cache=cache))
                if not build.has_shaders(program.command[0]):
                    raise Rejected(f"{program.name} left no shader in its own cache, so the cold start proves nothing")
    return runs


# The work before every start in milliseconds, tried in this order. The first
# one that is enough holds for the whole run.
LENGTHS = (50, 100, 200)


def rested(program, workload, size, turn, count=9):
    """Does the work before a start hide whether the machine rested before it?

    Alternate one CPU program with and without the rest. Return the runs, and
    why they are not equal. The limit is that of the comparison itself.
    """
    runs, agreement = [], Agreement()
    for number in range(count):
        with turn:
            for name in order(["rested", "direct"], f"rest {Ready.WARM}", number):
                if name == "rested":
                    time.sleep(turn.REST)
                reached = turn.ready()
                runs.append({"program": name, "round": number, "load": os.getloadavg()[0], "ready_ghz": reached,
                             **agreement.run(program, workload, size, 1, timeout=LONGEST)})
    if any(value is None for run in runs for value in (run["ready_ghz"], report.cpu_clock(run))):
        raise Rejected("the clock of the CPU cannot be read here")
    return runs, report.unequal(runs, "complete")


# The time without work after which the GPU counts as rested, in milliseconds.
RESTS = (500, 600)


def cooled(program, workload, large, small, turn, count=6):
    """Is the GPU back at its lowest clock after each of the RESTS?

    A long run lifts the clock. Then a short process starts after one of the
    rests or after 1.5 seconds. Its first repetition shows the clock. Return
    the clocks for each rest, and the first rest that is as good as the long
    one, or nothing."""
    found = {rest: [] for rest in (*RESTS, 1500)}
    for number in range(count):
        for rest in order(list(found), "cooled", number):
            agreement = Agreement()
            with turn:
                agreement.run(program, workload, large, 12, timeout=LONGEST)
                time.sleep(max(0, rest / 1000 - Ready.WARM))
                turn.ready()
                run = Agreement().run(program, workload, small, 2, turn.readings, LONGEST)
            found[rest].append(run["samples"][0].get("mhz"))
    # A short repetition sometimes ends between two readings.
    known = {rest: [mhz for mhz in clocks if mhz is not None] for rest, clocks in found.items()}
    if min(map(len, known.values())) < count // 2 + 1:
        return found, None
    high = {rest: max(clocks) for rest, clocks in known.items()}
    return found, next((rest for rest in RESTS if high[rest] <= high[1500]), None)


def chosen(programs, omitted):
    """Split off the programs that workloads.json leaves out at this size."""
    left = {p.name: omitted[p.family] for p in programs if p.family in omitted}
    return [p for p in programs if p.name not in left], left


def pieces(plan, size, options):
    """What to measure at one size as (kind, first round, number of rounds)."""
    large, small = size in plan.get("large", []), size in plan.get("small", [])
    count = options.large_rounds if large else options.rounds
    cold = [("cold", 0, options.cold)] if options.cold and plan.get("cold", True) and \
        size == min(plan["sizes"] + plan.get("small", [])) else []
    # A large size answers one question, whether a whole process gains. At a
    # small one it cannot, because the CPU is done before Metal has started.
    return cold + [("complete", 0, count)] * (not small) + [("warm", 0, count)] * (not large)


def takes_part(name, kind, options):
    """Does this program belong to a kind of measurement? In a whole process
    hand-written Metal prepares its input on the CPU and Vela partly on the
    GPU, so they say little about each other there."""
    return kind != "complete" or options.forced_process or not name.startswith(("vela-gpu", "metal"))


def measure(programs, workload, size, plan, options, turn, wanted=None):
    """Measure one size or some pieces of it. Return the raw runs, or the
    reason to reject it."""
    agreement = Agreement()
    programs, left = chosen(programs, plan.get("omit", {}).get(str(size), {}))
    row = {"size": size, "large": size in plan.get("large", []), "small": size in plan.get("small", []), "omitted": left}
    try:
        fill(programs, workload, size, agreement, turn)
        for kind, first, count in wanted or pieces(plan, size, options):
            numbers = range(first, first + count)
            if kind == "cold":
                runs = cold_starts(programs, workload, size, numbers, agreement, turn)
            else:
                reps = 1 if kind == "complete" else options.reps or plan["reps"]
                less = plan.get("fewer", {}).get(f"{size} {kind}", {})
                taking = [program for program in programs if takes_part(program.name, kind, options)]
                runs = rounds(taking, workload, size, reps, numbers, agreement, turn, less)
                if less:
                    row.setdefault("fewer", {})[kind] = less
            row.setdefault(kind, []).extend(runs)
    except Rejected as error:
        turn.close()
        return {"size": size, "rejected": str(error)}
    row["checksum"] = agreement.first[1]
    return report.judge(row)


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
