"""Find the size from which the device should save an array instead of the CPU.

    python3 -B tools/darwin/gpu/snapshot_cost.py [--rounds N] [--out FILE]

This is DEVICE_SNAPSHOT in memory.m. Each sample is one whole loop that updates
its array in place, with the snapshot made by the CPU or by the device. The
clock of the device decides much of the time, so there are two situations:

    first  the device has rested for 0.6 s, as in a program with one loop
    warm   it has worked without a gap for 0.3 s just before, which raises the clock

The clock is read around every sample. The script holds the benchmark lock for
about six seconds at a time and lets others in between. Run it on a quiet Mac.
"""
import argparse
import fcntl
import json
import os
from pathlib import Path
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "bench/gpu"))
import clock  # noqa: E402

LOCK = "/tmp/vela-benchmark.lock"
MIB = 1 << 20
SIZES = [1, 2, 4, 8, 12, 16, 24, 32, 48, 64, 96, 128]
WAYS = ["cpu", "device"]
HELD = {"first": 8, "warm": 12}  # samples while the lock is held once
FLAGS = ["-arch", "arm64", "-O2", "-fobjc-arc", "-Wall", "-Wextra", "-Werror", "-mmacosx-version-min=11.0",
         "-DVELA_GPU_TEST", "-DVELA_GPU_MEASURE"]


class Program:
    def __init__(self, path, state):
        self.child = subprocess.Popen([path, state], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        self.expect("ready")

    def line(self):
        text = self.child.stdout.readline().strip()
        if not text:
            raise SystemExit(f"the program ended with status {self.child.wait()}")
        return text

    def expect(self, *texts):
        text = self.line()
        if text not in texts:
            raise SystemExit(f"unexpected answer: {text}")
        return text

    def sample(self, size, way):
        """The time in ms and the clock, or None for the first use of a size."""
        readings = clock.shared()
        before = readings.mark()
        self.child.stdin.write(f"{size * MIB} {WAYS.index(way)}\n")
        self.child.stdin.flush()
        new = self.expect("new", "known") == "new"
        wall = int(self.line()) / 1e6
        found = (readings.between([before, readings.mark()]) or [{}])[0]
        self.expect("ready")
        return None if new else {"size": size, "way": way, "ms": wall, **found}

    def end(self):
        self.child.stdin.close()
        self.child.wait()


def measure(path, rounds, sizes):
    samples = []
    for state, most in HELD.items():
        program = Program(path, state)
        for size in sizes:
            program.sample(size, "cpu")
        for number in range(rounds):
            work = [(size, way) for size in sizes for way in WAYS]
            random.Random(number).shuffle(work)
            while work:
                with open(LOCK, "a") as lock:
                    fcntl.flock(lock, fcntl.LOCK_EX)
                    load = os.getloadavg()[0]
                    # Others may have used the device while this one waited.
                    program.sample(sizes[0], "cpu")
                    for size, way in work[:most]:
                        samples.append({"state": state, "round": number, "load": load, **program.sample(size, way)})
                work = work[most:]
                time.sleep(0.2)
            print(f"{state}: round {number + 1} of {rounds}", file=sys.stderr)
        program.end()
    return samples


def chosen(samples, state, size, way):
    return [s for s in samples if (s["state"], s["size"], s["way"]) == (state, size, way)]


def report(samples, sizes):
    for state in HELD:
        print(f"\n{state}: MiB, then the median ms and MHz with a snapshot by the CPU and by the device")
        wins = []
        for size in sizes:
            sides = [chosen(samples, state, size, way) for way in WAYS]
            times = [statistics.median(s["ms"] for s in side) for side in sides]
            clocks = [[s["mhz"] for s in side if "mhz" in s] for side in sides]
            clocks = [f"{statistics.median(found):.0f}" if found else "?" for found in clocks]
            # Compare at one clock as well, if both sides had it often enough.
            steady = [{} for _ in sides]
            for groups, side in zip(steady, sides):
                for s in side:
                    if s.get("steady"):
                        groups.setdefault(s["mhz"], []).append(s["ms"])
            shared = [f"{mhz} MHz: {statistics.median(steady[1][mhz]) / statistics.median(steady[0][mhz]):.2f}"
                      for mhz in sorted(steady[0]) if min(len(groups.get(mhz, [])) for groups in steady) >= 3]
            wins.append(times[1] < times[0])
            print(f"{size:5} {times[0]:8.2f} {clocks[0]:>5} {times[1]:8.2f} {clocks[1]:>5}   "
                  f"device/cpu {times[1] / times[0]:.2f}   {', '.join(shared) or 'no common clock'}")
        late = [size for at, size in enumerate(sizes) if all(wins[at:])]
        print(f"the device is faster from {late[0]} MiB on" if late else "the device is not faster at the largest size")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--sizes", type=lambda text: [int(x) for x in text.split(",")], default=SIZES)
    parser.add_argument("--out", type=Path, default=ROOT / ".build/snapshot-cost.json")
    options = parser.parse_args()
    if clock.shared().reader is None:
        raise SystemExit("the clock of the GPU cannot be read here")
    with tempfile.TemporaryDirectory() as work:
        program = Path(work) / "snapshot_cost"
        subprocess.run(["/usr/bin/clang", *FLAGS, HERE / "snapshot_cost.m", HERE / "memory.m", HERE / "buffers.m",
                        "-framework", "Metal", "-framework", "Foundation", "-o", program], check=True)
        samples = measure(program, options.rounds, options.sizes)
    options.out.parent.mkdir(parents=True, exist_ok=True)
    options.out.write_text(json.dumps({"mac": platform.platform(), "samples": samples}, indent=1))
    report(samples, options.sizes)
    loads = [s["load"] for s in samples]
    print(f"\nload of the Mac {min(loads):.0f} to {max(loads):.0f}, all samples in {options.out}")


if __name__ == "__main__":
    main()
