#!/usr/bin/env python3
"""Show whether a change made the generated kernels faster.

    python3 -B bench/gpu/compare.py hub/main . matrix/product 512

Builds the Vela worker with the compiler, planner and bridge of two revisions
and alternates them in one run, so that other load on the machine meets both.
A dot is the current checkout with its local changes. Both sides compile the
worker source of the current checkout.
"""
import argparse
import json
from pathlib import Path
import random
import statistics
import subprocess
import sys

import build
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


def worker(revision, domain, side):
    root, name = compiler(revision)
    target = KEPT / f"{side}-{domain}"
    if target.exists():
        target.unlink()
    done = subprocess.run(["./vela", "build", str(build.HERE / domain / "vela/main.vel"), "--with-gpu",
                           "-o", str(target)], cwd=root, env=environment({"VELA_DRIVER": "self-hosted"}),
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if done.returncode or not build.links_metal(target):
        raise Rejected(f"no device program from {revision}: " + " / ".join(done.stdout.strip().splitlines()[-3:]))
    return Program(f"{side} {name}", [target], "vela-gpu", {"VELA_GPU": "require", "VELA_GPU_TRACE": "1"})


def warm(runs, field):
    return report.by_program(runs, lambda run: statistics.median(s[field] for s in run["samples"][1:]))


WORDS = {"win": "FASTER", "loss": "SLOWER", "inconclusive": "no clear change"}


def summary(title, runs, old, new):
    lines = [f"{title}, {len(runs) // 2} rounds, load average {min(r['load'] for r in runs):.1f} to "
             f"{max(r['load'] for r in runs):.1f}"]
    for field, text in (("gpu_ns", "device time"), ("wall_ns", "elapsed time")):
        times = warm(runs, field)
        found = report.compare(times[new], times[old])
        lines.append(f"  {text}: old {report.milliseconds(statistics.median(times[old]))} ms, "
                     f"new {report.milliseconds(statistics.median(times[new]))} ms, "
                     f"{1 / found['time_over_rival']:.2f} times as fast, {WORDS[found['verdict']]} "
                     f"({found['faster']} of {len(times[new])} rounds faster)")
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
        programs = [worker(options.old, domain, "old"), worker(options.new, domain, "new")]
        for program in programs:
            measure.prime(program)
        turn = measure.Turn(measure.LOCK, held=[])
        runs = measure.rounds(programs, name, options.size, reps, options.rounds, measure.Agreement(), turn,
                              random.Random(measure.SEED))
        turn.close()
    except Rejected as error:
        print(error, file=sys.stderr)
        return 1
    print("\n".join(summary(f"{options.workload} at {options.size}", runs, *(p.name for p in programs))))
    print(f"  lock held for {sum(turn.held):.0f} s")
    if options.json:
        options.json.write_text(json.dumps({"kind": "vela-gpu-revisions", "workload": options.workload,
                                            "size": options.size, "runs": runs}, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
