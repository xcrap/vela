"""Check that compile time follows the size of a program with many live names.

Every pattern grows the number of names and the number of lookups together, so
a search through all live names would take 64 times as long for the larger one.
"""
import os
import subprocess
import sys

SMALL = 4_000
FACTOR = 8
# Eight times the program may take three times the linear cost. Processor time
# does not depend on what else runs, and a stalled compiler is stopped.
LIMIT = 3 * FACTOR
SECONDS = 10


def reads(n):
    """Expressions that read the oldest names and the newest one."""
    lines = "".join(f" v{i} = a\n" for i in range(n))
    return f"fn f(a: u64) {{\n{lines}" + f" v0 = v1 + v2 * v3 + v{n - 1}\n" * n + "}\nfn main() {}\n"


def loans(n):
    """Loops that lend and return an owner declared before all other names."""
    lines = "".join(f" v{i} = a\n" for i in range(n))
    return f"fn f(a: u64) {{\n b = heap(3)\n{lines}" + " for x in b { print(x) }\n" * n + "}\nfn main() {}\n"


def records(n):
    """One local of every struct type."""
    types = "".join(f"struct S{i} {{ a: u64 }}\n" for i in range(n))
    return types + "fn main() {\n" + "".join(f" v{i} = S{i}(1)\n" for i in range(n)) + "}\n"


def seconds(driver, path):
    """Processor time of one check. The lowest of three has the least noise."""
    def once():
        process = subprocess.Popen(["/bin/sh", "-c", f'ulimit -t {SECONDS}; exec "$0" check "$1"', driver, path],
                                   stdout=subprocess.DEVNULL)
        _, status, usage = os.wait4(process.pid, 0)
        process.returncode = os.waitstatus_to_exitcode(status)
        if process.returncode:
            raise ValueError(f"checking {path.name} ended with {process.returncode}")
        # A short check can finish between two accounting ticks on Linux.
        # The split can then charge all its CPU time to the kernel.
        elapsed = usage.ru_utime
        if sys.platform.startswith("linux"):
            elapsed += usage.ru_stime
        if elapsed <= 0:
            raise ValueError(f"no processor time recorded for {path.name} in {driver}")
        return elapsed
    return min(once() for _ in range(3))


def check(folder, *drivers):
    for pattern in (reads, loans, records):
        paths = []
        for n in (SMALL, SMALL * FACTOR):
            paths.append(folder / f"scale_{pattern.__name__}_{n}.vel")
            paths[-1].write_text(pattern(n))
        for driver in drivers:
            small, large = (seconds(driver, path) for path in paths)
            if large > LIMIT * small:
                raise ValueError(f"{FACTOR} times as many {pattern.__name__} took {large / small:.0f} times as long "
                                 f"in {driver}, {small:.3f} s and {large:.3f} s")
    print(f"Compile time follows {SMALL * FACTOR:,} live names, loans and records")
