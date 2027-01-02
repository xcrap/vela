#!/usr/bin/env python3
"""Show whether a change made the generated kernels faster.

    python3 -B bench/gpu/compare.py hub/main . matrix/product 512

Builds the Vela worker with the compiler, planner and bridge of two revisions
and alternates them in one run, so that other load on the machine meets both.
A dot is the current checkout with its local changes. Both sides compile the
worker source of the current checkout.

The clock of the GPU changes with its load by a factor of up to five, and a
faster kernel can stay at a lower clock because it is shorter. So only
repetitions at the same clock are compared, and too few of them give no
verdict.

Runs may overlap. Each one builds into a folder of its own and removes only
that folder. The checkouts of old revisions are shared and stay.
"""
import argparse
import contextlib
import fcntl
import json
from pathlib import Path
import statistics
import subprocess
import sys

import build
import clock
import measure
import report
from protocol import Program, Rejected, environment

KEPT = build.ROOT / ".build/gpu-revisions"


def git(*arguments):
    done = subprocess.run(["git", "-C", str(build.ROOT), *map(str, arguments)], capture_output=True, text=True)
    if done.returncode:
        raise Rejected(done.stderr.strip())
    return done.stdout.strip()


def compiler(revision):
    """A checkout of the revision, with a name for the tables."""
    if revision == ".":
        return build.ROOT, "." if git("status", "--porcelain") else git("rev-parse", "--short=10", "HEAD")
    commit = git("rev-parse", "--short=10", revision + "^{commit}")
    folder = KEPT / commit
    if not folder.exists():
        KEPT.mkdir(parents=True, exist_ok=True)
        git("worktree", "add", "--detach", folder, commit)
    return folder, commit


@contextlib.contextmanager
def building():
    """Let one run build at a time. Another one may need the same checkout."""
    KEPT.mkdir(parents=True, exist_ok=True)
    with open(KEPT / "build.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def compile_worker(root, worker, target, gpu=True):
    """Build the worker of a domain, or another program beside it as in image/first."""
    domain, _, file = worker.partition("/")
    source = build.HERE / domain / "vela" / f"{file or 'main'}.vel"
    done = subprocess.run(["./vela", "build", str(source), *["--with-gpu"] * gpu,
                           "-o", str(target)], cwd=root,
                          env=environment({"VELA_DRIVER": "self-hosted", "VELA_GPU_PLANNER": "require"}),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if done.returncode or build.links_metal(target) != gpu:
        raise Rejected(f"no {'device' if gpu else 'ordinary'} program from {root}: " + " / ".join(done.stdout.strip().splitlines()[-3:]))


def worker(revision, domain, side, folder):
    root, name = compiler(revision)
    target = build.bundle(folder, side)
    compile_worker(root, domain, target)
    return Program(f"{side} {name}", [target], "vela-gpu", {"VELA_GPU": "require", "VELA_GPU_TRACE": "1"})


def compared(options, domain, name, reps, folder):
    """Build both programs in the folder and alternate them."""
    with building():
        programs = [worker(options.old, domain, "old", folder), worker(options.new, domain, "new", folder)]
    hashes = [build.digest(program.command[0]) for program in programs]
    turn, agreement = measure.Turn(measure.LOCK, held=[]), measure.Agreement()
    try:
        measure.fill(programs, name, options.size, agreement, turn)
        runs = measure.rounds(programs, name, options.size, reps, range(options.rounds), agreement, turn)
    finally:
        turn.close()
    if [build.digest(program.command[0]) for program in programs] != hashes:
        raise Rejected("the programs changed while they were measured")
    return programs, hashes, runs, sum(turn.held)


WORDS = {"win": "FASTER", "loss": "SLOWER", "inconclusive": "no clear change"}


def states(name, runs):
    """What the clock of the GPU did in the warm repetitions of one side."""
    count, shares = len(report.clocks(runs)), ["unknown"]
    if count:
        steady = {mhz: len(times) for mhz, times in sorted(report.at_each_clock(runs, "gpu_ns").items())}
        shares = [f"{mhz} MHz in {number / count:.0%}" for mhz, number in steady.items()]
        if sum(steady.values()) < count:
            shares.append(f"changing in {1 - sum(steady.values()) / count:.0%}")
    text = f"  {name}: GPU clock " + ", ".join(shares)
    found = clock.groups([s["gpu_ns"] for run in runs for s in report.on_device(run)])
    if found:
        fast, slow = found
        text += (f"; two groups of device times, {len(fast)} around {report.milliseconds(statistics.median(fast))} ms "
                 f"and {len(slow)} around {report.milliseconds(statistics.median(slow))} ms")
    return text


FIELDS = (("gpu_ns", "device time"), ("wall_ns", "elapsed time"))


def at_common_clocks(old, new):
    """The times of both sides at every clock that both had."""
    lines = []
    sides = {field: (report.at_each_clock(old, field), report.at_each_clock(new, field)) for field, _ in FIELDS}
    for mhz in sorted(sides["gpu_ns"][0].keys() & sides["gpu_ns"][1].keys()):
        times = "; ".join(f"{text} old {report.milliseconds(statistics.median(sides[field][0][mhz]))} ms, "
                          f"new {report.milliseconds(statistics.median(sides[field][1][mhz]))} ms" for field, text in FIELDS)
        lines.append(f"  at {mhz} MHz: {times} ({len(sides['gpu_ns'][0][mhz])} and {len(sides['gpu_ns'][1][mhz])} "
                     f"repetitions)")
    return lines


def summary(title, runs, old, new):
    sides = report.by_program(runs, lambda run: run)
    old, new, names = sides[old], sides[new], (old, new)
    lines = [f"{title}, {len(new)} rounds, load average {min(r['load'] for r in runs):.1f} to "
             f"{max(r['load'] for r in runs):.1f}", states(names[0], old), states(names[1], new), *report.cpu_lines(runs)]
    lines += at_common_clocks(old, new)
    for field, text in FIELDS:
        found = report.compare_devices(new, old, field)
        if found["verdict"] == "clock":
            reason = f"both sides had the same GPU clock in only {found['rounds']} of {len(new)} rounds" \
                if report.clocks(new) else "the sides did not meet the two groups equally often"
            lines.append(f"  {text}: NO VERDICT, {reason}")
        else:
            lines.append(f"  {text}: {1 / found['time_over_rival']:.2f} times as fast, {WORDS[found['verdict']]} "
                         f"({found['faster']} of {found['rounds']} rounds faster)")
    return lines


def main(arguments=None):
    parser = argparse.ArgumentParser(description="Compare generated kernels of two revisions.")
    parser.add_argument("old", help="a revision such as hub/main")
    parser.add_argument("new", help="a revision, or . for the current checkout with its changes")
    parser.add_argument("workload", help="DOMAIN/WORKLOAD from workloads.json")
    parser.add_argument("size", type=int)
    parser.add_argument("--rounds", type=int, default=12)
    parser.add_argument("--reps", type=int, help="repetitions in each process")
    parser.add_argument("--json", type=Path, help="a new file for every sample")
    options = parser.parse_args(arguments)
    domain, _, name = options.workload.partition("/")
    if options.json and options.json.exists():
        parser.error(f"{options.json} exists, use a fresh path")
    try:
        plan = json.loads((build.HERE / domain / "workloads.json").read_text())[name]
    except (OSError, KeyError):
        parser.error(f"unknown workload {options.workload}")
    reps = options.reps or plan["reps"]
    if options.rounds < 6 or reps < 2:
        parser.error("use at least 6 rounds and 2 repetitions")
    try:
        KEPT.mkdir(parents=True, exist_ok=True)
        with build.workspace("run-", KEPT) as folder:
            programs, hashes, runs, held = compared(options, domain, name, reps, folder)
    except (Rejected, FileNotFoundError) as error:
        print(error, file=sys.stderr)
        return 1
    print("\n".join(summary(f"{options.workload} at {options.size}", runs, *(p.name for p in programs))))
    print(f"  lock held for {held:.0f} s")
    if options.json:
        options.json.write_text(json.dumps({"kind": "vela-gpu-revisions", "workload": options.workload,
                                            "size": options.size, "sha256": hashes, "runs": runs}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
