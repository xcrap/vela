"""Repeat the archived stream comparison on one Linux CPU with both clocks."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
from statistics import median
import subprocess
from time import perf_counter_ns


HERE = Path(__file__).resolve().parent
ARMS = {"before": "baseline", "after": "vela-json"}
TRIALS = [["before", "after"], ["after", "before"]] * 6
CLOCKS = ("child_cpu_us", "elapsed_ns")
PASSES = {"gsoc-2018.json": 20, "canada.json": 20, "citm_catalog.json": 30}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def cpu_us():
    # One child per invocation, no other workers in this process.
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((usage.ru_utime + usage.ru_stime) * 1_000_000)


def measure(cmd, expected):
    cpu = cpu_us()
    start = perf_counter_ns()
    run = subprocess.run(cmd, check=True, capture_output=True, timeout=120)
    wall = perf_counter_ns() - start
    cpu = cpu_us() - cpu
    require(run.stdout == expected, "stream answer")
    return dict(child_cpu_us=cpu, elapsed_ns=wall)


def collect(work, source):
    def digest(name):
        return sha256((work / name).read_bytes()).hexdigest()

    for arm, binary in ARMS.items():
        require(digest(binary) == source["binaries_sha256"][arm], arm)
    core = min(os.sched_getaffinity(0))
    os.sched_setaffinity(0, {core})
    result = dict(cpu=core, samples={})
    for name, count in PASSES.items():
        require(digest(name) == source["inputs_sha256"][name], name)
        expected = source["rows"][name]["stdout"].encode("ascii")
        commands = {arm: [work / binary, work / name, str(count)] for arm, binary in ARMS.items()}
        for command in commands.values():
            measure(command, expected)
        result["samples"][name] = [{arm: measure(commands[arm], expected) for arm in order}
                                  for order in TRIALS]
    return result


def replay(data):
    require(type(data["cpu"]) is int and data["cpu"] >= 0, "CPU")
    require(data["samples"].keys() == PASSES.keys(), "inputs")
    print("stream,clock,before_ms,after_ms,change,quicker_pairs")
    for name, count in PASSES.items():
        pairs = data["samples"][name]
        require([list(pair) for pair in pairs] == TRIALS, "order")
        for clock, scale in zip(CLOCKS, (1000, 1000000)):
            old, new = [[pair[arm][clock] for pair in pairs] for arm in ARMS]
            require(all(type(t) is int and t > 0 for t in old + new), clock)
            a, b = [median(series) / count / scale for series in (old, new)]
            wins = sum(x > y for x, y in zip(old, new))
            print(f"{name},{clock},{a:.4f},{b:.4f},{b/a - 1:+.1%},{wins}/{len(pairs)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--paired", type=Path, default=HERE / "paired.json")
    parser.add_argument("--run", type=Path, help="directory with the original two workers and corpus")
    parser.add_argument("--report", type=Path, default=HERE / "clocks.json")
    args = parser.parse_args()
    source = json.loads(args.paired.read_bytes())
    require(source["order"] == TRIALS, "original order")
    require({k: r["passes"] for k, r in source["rows"].items()} == PASSES, "passes")
    original = sha256(args.paired.read_bytes()).hexdigest()
    if args.run:
        require(not args.report.exists(), "use a fresh report path")
        data = collect(args.run.resolve(), source)
        data["paired_sha256"] = original
        replay(data)
        with args.report.open("x") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    else:
        data = json.loads(args.report.read_bytes())
        require(data["paired_sha256"] == original, "original report")
        replay(data)
