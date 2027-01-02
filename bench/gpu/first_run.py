#!/usr/bin/env python3
"""Show what the small pieces at the start of an unknown loop cost.

    python3 -B bench/gpu/first_run.py --json .build/first.json

The bridge cannot know how long a loop runs if the planner could not bound it.
The first run in a process therefore starts in small pieces. The same program
runs here twice: as it was built, and as a copy in which only the flag
VELA_GPU_BOUNDED is set for the loop, so that it runs whole. Every process
starts after a rest of the GPU, runs the loop once and ends.

Pieces can also keep the GPU at a lower clock. A user pays for both, so the
verdict is about the elapsed time of the loop, without opening the device and
loading the shader. Device time times clock shows the part that is more work.
"""
import argparse
import json
import os
from pathlib import Path
import re
import statistics
import struct
import subprocess
import sys
import tempfile

import build
import compare
import measure
import report
from protocol import Program, Rejected

BOUNDED = 16  # VELA_GPU_BOUNDED in tools/darwin/gpu/vela_gpu.h
# The longest inner loop for about 20, 80, 150 and 300 ms on an M4 Pro. The cost
# depends on the shape as well, so each time is reached in two ways: with few
# elements and long inner loops, and with three times as many elements.
CASES = {"deep": (5000, 40000, 80000, 190000), "wide": (1700, 17000, 36000, 75000)}


def position(path, symbol):
    """The place of a symbol in the file."""
    names = build.output("nm", path) or ""
    found = re.search(rf"^([0-9a-f]+) \w _{symbol}$", names, re.M)
    if not found:
        raise Rejected(f"{path.name} has no {symbol}")
    address = int(found[1], 16)
    for start, size, offset in re.findall(r"vmaddr (\w+)\n\s+vmsize (\w+)\n\s+fileoff (\d+)",
                                          build.output("otool", "-l", path) or ""):
        if int(start, 16) <= address < int(start, 16) + int(size, 16):
            return address - int(start, 16) + int(offset)
    raise Rejected(f"{symbol} is in no segment of {path.name}")


def whole(source, target):
    """Copy a program with one kernel and promise a bounded length for it."""
    data = bytearray(source.read_bytes())
    (count,) = struct.unpack_from("<Q", data, position(source, "vela_gpu_kernel_count"))
    # name, place, roles, count of roles, dims, flags
    place = position(source, "vela_gpu_kernels") + 32
    dims, flags = struct.unpack_from("<QQ", data, place)
    if count != 1 or dims != 2 or flags >= 2 * BOUNDED or flags & BOUNDED:
        raise Rejected(f"expected one unbounded loop with two dimensions, got {count} with flags {flags}")
    struct.pack_into("<Q", data, place + 8, flags | BOUNDED)
    target.write_bytes(data)
    target.chmod(0o755)
    subprocess.run(["codesign", "-f", "-s", "-", str(target)], check=True, capture_output=True)


def programs(folder):
    source, copy = folder / "pieces", folder / "whole"
    with compare.building():
        compare.compile_worker(build.ROOT, "first", source)
    whole(source, copy)
    env = {"VELA_GPU": "require", "VELA_GPU_TRACE": "1"}
    return [Program(path.name, [path], "vela-gpu", env) for path in (source, copy)]


def measured(made, shape, turns, rounds, turn):
    agreement = measure.Agreement()
    with turn:
        for program in made:
            # Fill the shader cache. The first run counts only with a cached shader.
            agreement.run(program, shape, turns, 1)
    runs = measure.rounds(made, shape, turns, 1, range(rounds), agreement, turn)
    for run in runs:
        pieces = run["samples"][0]["pieces"]
        if (pieces > 1) != (run["program"] == "pieces"):
            raise Rejected(f"{run['program']} ran in {pieces} pieces at {shape} {turns}")
    return runs


def summary(title, runs):
    sides = report.by_program(runs, lambda run: run["samples"][0])
    cut, one = sides["pieces"], sides["whole"]
    loads = [run["load"] for run in runs]
    lines = [f"{title} turns, {len(cut)} rounds, load average {min(loads):.1f} to {max(loads):.1f}, "
             f"{min(s['pieces'] for s in cut)} to {max(s['pieces'] for s in cut)} pieces"]
    values = [("elapsed", lambda s: s["loop_ns"] / 1e6, "ms"), ("device", lambda s: s["gpu_ns"] / 1e6, "ms")]
    if all("mhz" in s for s in cut + one):
        values += [("mean clock", lambda s: s["mhz"], "MHz"),
                   ("device time x clock", lambda s: s["gpu_ns"] * s["mhz"] / 1e9, "Mcycles")]
    else:
        lines.append("  the GPU clock was not read in every run")
    for text, value, unit in values:
        ours, theirs = list(map(value, cut)), list(map(value, one))
        found = report.compare(ours, theirs)
        lines.append(f"  {text}: whole {statistics.median(theirs):.4g} {unit}, in pieces {statistics.median(ours):.4g} "
                     f"{unit}, ratio {found['time_over_rival']:.3f}, higher in {found['slower']} of {len(ours)} rounds, "
                     f"p = {found['p']:.2g}")
    return lines


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--rounds", type=int, default=20)
    parser.add_argument("--shape", action="append", choices=CASES)
    parser.add_argument("--turns", type=int, action="append", help="the longest inner loop, instead of the listed ones")
    parser.add_argument("--json", type=Path, help="a new file for every sample")
    parser.add_argument("--until", type=measure.moment, metavar="HH:MM", help="start nothing under the lock after this time")
    options = parser.parse_args(arguments)
    measure.Turn.UNTIL = options.until
    if options.json and options.json.exists():
        parser.error(f"{options.json} exists, use a fresh path")
    if options.rounds < report.ROUNDS:
        parser.error(f"use at least {report.ROUNDS} rounds")
    turn, found, late = measure.Turn(measure.LOCK, held=[]), {}, False
    try:
        compare.KEPT.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="first-", dir=compare.KEPT) as folder:
            made = programs(Path(folder))
            for shape in options.shape or CASES:
                for turns in options.turns or CASES[shape]:
                    title = f"{shape} {turns}"
                    found[title] = measured(made, shape, turns, options.rounds, turn)
                    turn.close()
                    print("\n".join(summary(title, found[title])), flush=True)
    except measure.Busy as error:
        # Keep the finished cases, but under a name that says so.
        print(f"{error}, {len(found)} cases are done", file=sys.stderr)
        late = True
    except (Rejected, FileNotFoundError) as error:
        print(error, file=sys.stderr)
        return 1
    finally:
        turn.close()
    if options.json:
        target = options.json.with_suffix(".partial.json") if late else options.json
        target.write_text(json.dumps({"kind": "vela-gpu-first-runs", "machine": build.machine(),
                                            "revision": build.revision(), "load_after": os.getloadavg(),
                                            "runs": found}, indent=1) + "\n")
    return int(late)


if __name__ == "__main__":
    sys.exit(main())
