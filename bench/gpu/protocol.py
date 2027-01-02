"""Start a worker and check its output against PROTOCOL.md."""
import contextlib
import ctypes
import functools
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

# Last, because this folder has modules with the same names as that one.
sys.path.append(str(Path(__file__).resolve().parents[1]))
import counters

PREFIXES = ("vela-gpu", "metal")
NUMBER = re.compile(r"[0-9]+")


class Rejected(ValueError):
    """A result that must not be used for any comparison."""


class Program:
    """One implementation. `evidence` is what its trace has to prove.

    None    a CPU program, which must not print a trace at all
    "auto"  a program that may choose between the CPU and the device
    other   the prefix of the trace lines required in every repetition
    """

    def __init__(self, name, command, evidence=None, env=None, extra=(), workload=None):
        self.name = name
        self.command = [str(part) for part in command]
        self.evidence = evidence
        self.env = env or {}
        self.extra = tuple(extra)
        self.workload = workload  # replaces the name of the measured workload
        # The same program with any number of threads, for workloads.json.
        self.family = re.sub(r"^rust-[0-9]+", "rust", name)

    def arguments(self, workload, size, reps):
        return [self.workload or workload, str(size), str(reps), *map(str, self.extra)]


def environment(extra):
    # A caller's GPU settings or Metal debugging layers would change the
    # measurement without leaving a mark in the report.
    clean = {k: v for k, v in os.environ.items() if not k.startswith(("VELA_", "MTL_", "METAL_"))}
    return {**clean, **extra}


def fields(line):
    values = {}
    for part in line.split()[2:]:
        key, mark, value = part.partition("=")
        if not mark or not key or key in values:
            raise Rejected(f"malformed trace line: {line}")
        values[key] = value
    return values


def whole(values, key, line):
    if not NUMBER.fullmatch(values.get(key, "")):
        raise Rejected(f"trace line without a whole {key}: {line}")
    return int(values[key])


def parse(output, reps, evidence):
    """Return the repetitions, checksum and trace summary of one process."""
    samples, checksum, summary, current, refused = [], None, None, None, set()
    for line in output.splitlines():
        word, _, rest = line.partition(" ")
        if checksum is not None and word.rstrip(":") not in PREFIXES:
            raise Rejected(f"output after the checksum: {line!r}")
        if word.rstrip(":") in PREFIXES and word.endswith(":"):
            if evidence is None:
                raise Rejected(f"a CPU program printed a device trace: {line}")
            if evidence not in ("auto", word[:-1]):
                raise Rejected(f"expected {evidence} trace lines, got: {line}")
            kind = rest.partition(" ")[0]
            if kind == "summary":
                summary = rest.partition(" ")[2]
            if kind == "fallback":
                refused.add(fields(line).get("reason", "unknown"))
            # After a fault the CPU repeats what the device has begun. No time
            # of such a program means anything, in any mode.
            if kind == "fallback" and fields(line).get("reason") == "fault":
                raise Rejected(f"a loop failed on the device and ran again on the CPU: {line}")
            # Input preparation may use the device too. Only work between
            # `begin` and `sample` belongs to a repetition.
            if current is None or kind not in ("dispatch", "batch", "fallback"):
                continue
            if kind == "fallback":
                current["fallbacks"].append(fields(line).get("reason", "unknown"))
                continue
            values = fields(line)
            gpu = whole(values, "gpu_ns", line)
            # A batch is one command buffer with the loops of several steps.
            count = whole(values, "dispatches", line) if kind == "batch" else 1
            if gpu == 0 or count == 0:
                raise Rejected(f"{kind} without device time: {line}")
            current["dispatches"] += count
            # One small loop on the device does not mean that the main loop
            # ran there. Keep the names so that a reader can tell.
            size = "steps" if kind == "batch" else "n"
            place = f"{values.get('place', '?')} {size}={values.get(size, '?')}"
            current["places"][place] = current["places"].get(place, 0) + 1
            current["gpu_ns"] += gpu
            # The time of the loops without opening the device, and into how
            # many pieces the bridge cut them.
            current["loop_ns"] += whole(values, "wall_ns", line)
            current["pieces"] += whole({"pieces": "1", **values}, "pieces", line)
            current["copied_bytes"] += whole(values, "copied_bytes", line)
        elif line == "begin" and current is None:
            current = {"wall_ns": 0, "gpu_ns": 0, "loop_ns": 0, "dispatches": 0, "pieces": 0, "copied_bytes": 0,
                       "places": {}, "fallbacks": []}
        elif word == "sample" and current is not None and NUMBER.fullmatch(rest) and int(rest) > 0:
            current["wall_ns"] = int(rest)
            samples.append(current)
            current = None
        elif word == "checksum" and current is None and NUMBER.fullmatch(rest) and int(rest) < 2 ** 64:
            checksum = int(rest)
        else:
            raise Rejected(f"unexpected output: {line!r}")
    if checksum is None:
        raise Rejected("no checksum")
    if len(samples) != reps:
        raise Rejected(f"expected {reps} samples, got {len(samples)}")
    for number, sample in enumerate(samples, 1):
        if evidence in PREFIXES:
            if sample["fallbacks"]:
                raise Rejected(f"repetition {number} fell back to the CPU: {sample['fallbacks'][0]}")
            if not sample["dispatches"]:
                raise Rejected(f"repetition {number} has no trace line that proves a dispatch")
        # The device cannot have worked longer than the whole repetition took.
        if sample["gpu_ns"] > sample["wall_ns"]:
            raise Rejected(f"repetition {number} reports more device time than elapsed time")
    return {"samples": samples, "checksum": checksum, "trace_summary": summary, "refused": sorted(refused)}


@functools.lru_cache(maxsize=None)
def library():
    """The system calls of bench/counters.py and the length of a tick in
    nanoseconds, or None where they are missing."""
    try:
        found, base = counters._library(), counters.Timebase()
        found.mach_timebase_info(ctypes.byref(base))
        return found, base.numer / base.denom
    except (OSError, AttributeError):
        return None


def effort(usage, tick):
    """The clock of the CPU during one process, and the part of its CPU time
    on performance cores. Cycles and time are counted by the kernel."""
    total, fast = usage.user_time + usage.system_time, usage.user_ptime + usage.system_ptime
    if not total or not fast:
        return {}
    return {"ghz": round(usage.cycles / (total * tick), 3), "fast_ghz": round(usage.pcycles / (fast * tick), 3),
            "fast_share": round(fast / total, 3), "instructions": usage.instructions}


class Ready:
    """The same work on one core before every start.

    A pause lets the clock of the CPU fall, and a program that starts after
    one runs slowly at first. WARM seconds of work lift it again. The clock
    of the last part shows whether that was enough.
    """

    WARM = 0.05
    LAST = 0.01

    def read(self):
        system, usage = library(), counters.Usage()
        if not system or system[0].proc_pid_rusage(os.getpid(), counters.FLAVOR, ctypes.byref(usage)):
            return None
        return usage.cycles, (usage.user_time + usage.system_time) * system[1]

    def __call__(self):
        """Return the clock in GHz that this process reached."""
        before = None
        for seconds in (self.WARM - self.LAST, self.LAST):
            before, end = self.read(), time.perf_counter() + seconds
            while time.perf_counter() < end:
                pass
        after = self.read()
        if not before or not after or after[1] == before[1]:
            return None
        return round((after[0] - before[0]) / (after[1] - before[1]), 3)


def launch(program, workload, size, reps, timeout=300, readings=None):
    """Run one fresh process. Its time covers start, inputs, work and output.

    `readings` adds the clock of the GPU to each repetition. It is read when
    the line that ends the repetition arrives, outside the timed part.
    """
    command = [*program.command, *program.arguments(workload, size, reps)]
    env = environment(program.env)
    start = time.monotonic_ns()
    child = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, env=env)
    late = threading.Event()
    guard = threading.Timer(timeout, lambda: (late.set(), child.kill()))
    guard.start()
    try:
        with child.stdout:
            lines, marks = [], []
            for line in child.stdout:
                if readings and (line.startswith(b"sample ") or line == b"begin\n" and not marks):
                    marks.append(readings.mark())
                lines.append(line)
        # Wait for the end, read the counters, and only then collect the child.
        # The program has ended by then, so the reading costs it nothing.
        system, counted = library(), None
        if system:
            with contextlib.suppress(OSError):
                counted = counters._usage(system[0], child.pid)
            elapsed = time.monotonic_ns() - start
        _, status, usage = os.wait4(child.pid, 0)
        if not system:
            elapsed = time.monotonic_ns() - start
        child.returncode = os.waitstatus_to_exitcode(status)
    finally:
        guard.cancel()
    clocks = readings.between(marks) if readings else []
    text = b"".join(lines).decode("utf-8", "replace")
    if late.is_set():
        raise Rejected(f"{program.name} took longer than {timeout} s")
    if child.returncode:
        tail = " / ".join(text.splitlines()[-3:])
        raise Rejected(f"{program.name} exited with {child.returncode}: {tail}")
    try:
        result = parse(text, reps, program.evidence)
    except Rejected as error:
        raise Rejected(f"{program.name}: {error}") from None
    for sample, found in zip(result["samples"], clocks):
        sample.update(found)
    result["process_ns"] = elapsed
    result["process_cpu_ns"] = round((usage.ru_utime + usage.ru_stime) * 1e9)
    result["cpu"] = effort(counted, system[1]) if counted else {}
    return result
