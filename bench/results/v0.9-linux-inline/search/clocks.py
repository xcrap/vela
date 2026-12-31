"""Repeat the two directory scans on one CPU and replay both clocks."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
from statistics import median
import sys
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))
from bench.homepage import run

ROWS = ("source", "folder")
ORDER = [("baseline", "vela-cli"), ("vela-cli", "baseline")] * 10


def require(ok, label):
    if not ok:
        raise ValueError(label)


def child_us():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((usage.ru_utime + usage.ru_stime) * 1_000_000)


def measure(path, work, name, want):
    command = run.commands(name, str(path), lambda f: "data/" + f)
    start_cpu = child_us()
    start = perf_counter_ns()
    result = run.run_cmd(command, work)
    wall = perf_counter_ns() - start
    cpu = child_us() - start_cpu
    result.check_returncode()
    require(run.matches(name, result.stdout.decode(), want), name + " output")
    return {"child_us": cpu, "elapsed_ns": wall}


def collect(work, baseline, checks):
    paths = {"baseline": baseline, "vela-cli": work / "vela-cli"}
    for key, path in paths.items():
        require(sha256(path.read_bytes()).hexdigest() == checks["binaries_sha256"][key], key)
    require(run.fixtures(work / "data") == checks["fixtures"], "fixtures")
    require(run.ENV == checks["environment"], "environment")
    previous = Path.cwd()
    try:
        os.chdir(work)
        answers = run.expected(work / "data", lambda f: "data/" + f)
    finally:
        os.chdir(previous)
    cpu = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {cpu})
    samples = {}
    for name in ROWS:
        want = answers[name]
        require(sha256(want.encode()).hexdigest() == checks["rows"][name]["expected_sha256"], name)
        for path in paths.values():
            measure(path, work, name, want)
        samples[name] = [{key: measure(paths[key], work, name, want) for key in pair}
                         for pair in ORDER]
    return {"cpu": cpu, "samples": samples}


def replay(report, digest):
    require(report["wall_sha256"] == digest, "original timings")
    require(type(report["cpu"]) is int and report["cpu"] >= 0, "CPU")
    require(tuple(report["samples"]) == ROWS, "workloads")
    print("workload,clock,before_ms,after_ms,change,quicker_pairs")
    for name, pairs in report["samples"].items():
        require([tuple(pair) for pair in pairs] == ORDER, "order")
        for clock, scale in (("child_us", 1000), ("elapsed_ns", 1_000_000)):
            old, new = [[pair[key][clock] for pair in pairs] for key in ORDER[0]]
            require(all(type(t) is int and t > 0 for t in old + new), clock)
            a, b = median(old) / scale, median(new) / scale
            count = sum(x > y for x, y in zip(old, new))
            print(f"{name},{clock},{a:.3f},{b:.3f},{b/a - 1:+.1%},{count}/{len(pairs)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wall", type=Path, default=HERE / "wall.json")
    parser.add_argument("--report", type=Path, default=HERE / "clocks.json")
    parser.add_argument("--run", type=Path, help="directory with the current Vela CLI and data")
    parser.add_argument("--baseline", type=Path, help="previous Vela CLI executable")
    args = parser.parse_args()
    if bool(args.run) != bool(args.baseline):
        parser.error("supply --run and --baseline together")
    source = args.wall.read_bytes()
    digest = sha256(source).hexdigest()
    if args.run:
        require(not args.report.exists(), "use a fresh report path")
        data = collect(args.run.resolve(), args.baseline.resolve(), json.loads(source)["checks"])
        data["wall_sha256"] = digest
        replay(data, digest)
        with args.report.open("x") as out:
            json.dump(data, out, indent=2)
            out.write("\n")
    else:
        replay(json.loads(args.report.read_bytes()), digest)


if __name__ == "__main__":
    main()
