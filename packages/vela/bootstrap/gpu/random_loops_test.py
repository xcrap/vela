"""Random loops through the whole compiler, on the device and on the CPU.

    python3 -B packages/vela/bootstrap/gpu/random_loops_test.py                     a short run for the test suite
    python3 -B packages/vela/bootstrap/gpu/random_loops_test.py --seeds 5-40        more loops of every family
    python3 -B packages/vela/bootstrap/gpu/random_loops_test.py --seeds 7 shared    one family
    python3 -B packages/vela/bootstrap/gpu/random_loops_test.py --seeds 7 --show    print the loops and stop

differential_test.py mixes everything in whole programs. Here each loop is a
small one from random_loops.py, close to a mistake that was made before, and
there are many of them. Each appears twice in the first two families: once
as it is, mostly with a quick version, and once with a test of an f32. All
loops run three times. In the second pass the f32 are too small for a quick
version, so those loops use the checked one. The third pass puts a number among
them that the device cannot hold, so that the CPU has to repeat a loop half done.

To see whether the test still finds something, take one of these out of a copy
of the planner. The short run has to fail then:

    the addition for negative numbers in vela_shift_divide, see prelude.vel
    the sign in vela_shift_remainder
    ^ zero around the indices of the quick version, see values.vel
    ^ zero around the loads or the stores of the checked version, see position in expressions.vel
    vela_report for a fault after a store of the quick version, see test in quick.vel: return false instead
    the test for another store in an update, see updates.vel
    the test that the index of an update does not change in between
    the carry of a 64-bit update in scatter.vel
"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import unittest

from metal import environment, needs_device
import random_loops

ROOT = Path(__file__).resolve().parents[4]
FAMILIES = {"addresses": random_loops.ADDRESSES, "shared": random_loops.SHARED, "quotients": random_loops.QUOTIENTS}
# Rows times columns and the columns, or iterations and the elements that they share.
SIZES = {"addresses": ((9312, 96), (76800, 256), (120000, 2000)), "shared": ((3000, 1), (20000, 37), (70000, 5000))}
LONGEST = 20000  # elements of an array that a quotient reads, more than any of them asks for with small arguments
SMALL = (1, 1, 2, 3, 7, 10, 50, 299, 300, 1000)
LARGE = (2**30, 2**30 + 1, 2**31, 2**32 - 5, 2**32, 2**32 + 1, 2**63 + 5, 2**64 - 1, 2**64 - 2)


def built(work, source, name, *flags):
    (work / "loops.vel").write_text(source)
    done = subprocess.run([ROOT / "vela", "build", work / "loops.vel", *flags, "-o", work / name],
                          cwd=ROOT, capture_output=True, text=True, timeout=300, env=environment())
    if done.returncode:
        raise AssertionError(f"{name} build: {done.stdout}{done.stderr}")
    return work / name


def run(program, *arguments, **variables):
    """Return status, output and messages, and apart from them the lines of the trace."""
    done = subprocess.run([program, *map(str, arguments)], capture_output=True, text=True, timeout=300, env=environment(**variables))
    lines = done.stderr.splitlines(keepends=True)
    return ((done.returncode, done.stdout, "".join(line for line in lines if not line.startswith("vela-gpu: "))),
            [line for line in lines if line.startswith("vela-gpu: ")])


DEVICE = {"VELA_GPU": "force", "VELA_GPU_TRACE": "1"}


def drawn(family, seed, count):
    """Each loop as a name, its kind and its lines. The families with f32 numbers get a second one that tests them."""
    r, loops = random.Random(seed), []
    for at in range(count):
        state = r.getstate()
        for real in (False, True) if family is not random_loops.QUOTIENTS else (False,):
            r.setstate(state)
            loops.append((f"loop{at}{'f' if real else ''}", *family.loop(r, real)))
    return loops


def reached(trace):
    """The loops that the device completed."""
    return {found[1] for line in trace if (found := re.match(r"vela-gpu: (?:dispatch|batch) .*?place=(\w+)", line))}


def walk(family, seed, count, sizes):
    """Compare the arrays after every loop. Returns the wrong loops and what was tested."""
    loops, stats = drawn(family, seed, count), Counter()
    source = random_loops.program(family, loops, sizes)
    with tempfile.TemporaryDirectory() as work:
        (want, _), (got, trace) = run(built(Path(work), source, "cpu")), run(built(Path(work), source, "gpu", "--with-gpu"), **DEVICE)
    if want[0]:
        raise AssertionError(f"seed {seed} ends with status {want[0]} on the CPU after {want[1].splitlines()[-1:]}")
    device = reached(trace)
    for name, kind, _ in loops:
        stats[kind] += name in device
    stats["repeated on the CPU"] += sum("reason=fault" in line for line in trace)
    lines = list(zip(want[1].splitlines(), got[1].splitlines()))
    wrong = {first.split()[0] for first, second in lines if first != second}
    found = [f"seed {seed}:\n" + random_loops.function(family, name, text) for name, _, text in loops if name in wrong]
    if got[0] or got[2] or len(lines) != len(want[1].splitlines()) or (wrong and not found):
        found.append(f"seed {seed}: status {got[0]} after {len(lines)} loops {got[2]}")
    return found, stats


def quotients(seed, count, each):
    """Run every loop alone, because many of them end the program. Half of the runs give it the shortest array
    with which the CPU does not stop, and one element less. Those find a bound that is too low."""
    family, r = FAMILIES["quotients"], random.Random(seed)
    loops, found, stats = drawn(family, seed, count), [], Counter()
    with tempfile.TemporaryDirectory() as work:
        source = random_loops.chosen(family, loops)
        cpu, gpu = built(Path(work), source, "cpu"), built(Path(work), source, "gpu", "--with-gpu")

        def shortest(start):
            at, n, m, k, which = start
            def sized(length): return at, n, m, k, *((length, LONGEST) if which == 0 else (LONGEST, length))
            def passes(length): return run(cpu, *sized(length))[0][0] == 0
            low, high = 0, LONGEST
            if passes(low) or not passes(high): return []
            while high - low > 1:
                middle = (low + high) // 2
                if passes(middle): high = middle
                else: low = middle
            return [sized(high), sized(low)]

        def any_size(): return 0 if r.random() < 0.15 else r.choice(SMALL if r.random() < 0.8 else LARGE)
        starts = [(at, r.choice(SMALL[:-1]), r.choice(SMALL[:-1]), r.choice((0, 1, 2, 5)), which)
                  for at in range(count) for _ in range(each) for which in (0, 1)]
        jobs = [(at, any_size(), any_size(), r.choice((0, 1, 2, 5, 9)), r.choice((1, 5, 100, 300, 5000, LONGEST)), r.choice((1, 30, 300, 5000, LONGEST)))
                for at in range(count) for _ in range(2 * each)]
        with ThreadPoolExecutor(2) as pool:
            edges = [job for pair in pool.map(shortest, starts) for job in pair]
            results = pool.map(lambda job: (job, run(cpu, *job)[0], run(gpu, *job, **DEVICE)), edges + jobs)
            for job, want, (got, trace) in results:
                stats[loops[job[0]][1]] += bool(reached(trace))
                stats["stopped"] += want[0] == 70
                if got != want:
                    found.append(f"seed {seed}, arguments {job}: {want} on the CPU, {got} with the device\n"
                                 + random_loops.function(family, *loops[job[0]][::2]))
        stats["at the edge"] += len(edges)
    return found, stats


def sweep(name, seeds, count):
    found, stats = [], Counter()
    for seed in seeds:
        wrong, tested = quotients(seed, count, 2) if name == "quotients" else walk(FAMILIES[name], seed, count, SIZES[name])
        found += wrong
        stats += tested
    return found, stats


@needs_device()
class RandomLoops(unittest.TestCase):
    """The seeds find every mistake listed above. The least counts are about half of what they reach on an M4 Pro."""

    def check_family(self, name, seed, count, least):
        found, stats = sweep(name, [seed], count)
        self.assertEqual(found, [], f"{len(found)} wrong\n" + "\n".join(found[:3]))
        for kind, number in least.items():
            self.assertGreaterEqual(stats[kind], number, dict(stats))

    def test_addresses(self):
        self.check_family("addresses", 1, 20, {"load": 9, "store": 9, "update": 2, "repeated on the CPU": 22})

    def test_shared_elements(self):
        self.check_family("shared", 4, 60, {"update": 14, "repeated on the CPU": 15})

    def test_quotients(self):
        self.check_family("quotients", 1, 12, {"quotient": 34, "late": 12, "stopped": 27, "at the edge": 22})


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", required=True)
    parser.add_argument("--loops", type=int, default=40, help="loops of each family for one seed")
    parser.add_argument("--show", action="store_true", help="print the loops and stop")
    parser.add_argument("families", nargs="*", default=list(FAMILIES))
    options = parser.parse_args()
    first, _, last = options.seeds.partition("-")
    failed = 0
    for name in options.families:
        for seed in range(int(first), int(last or first) + 1):
            if options.show:
                print("\n".join(random_loops.function(FAMILIES[name], *loop[::2]) for loop in drawn(FAMILIES[name], seed, options.loops)))
                continue
            found, stats = sweep(name, [seed], options.loops)
            failed += len(found)
            print(name, seed, f"{len(found)} wrong", dict(stats), *found[:3], sep="\n" if found else " ", flush=True)
    return bool(failed)


if __name__ == "__main__":
    if "--seeds" in sys.argv:
        sys.exit(main())
    unittest.main()
