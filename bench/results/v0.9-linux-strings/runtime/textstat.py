"""Replay or collect a matched Textstat comparison using the native app clock."""
import argparse
import json
from pathlib import Path
import statistics
import sys
import tempfile

HERE = Path(__file__).resolve().parent
REPORTS = {"before": HERE.parents[1] / "v0.9-linux-collect/apps.json", "after": HERE.parent / "apps.json"}
ORDER = (("before", "after"), ("after", "before")) * 20


def require(condition, label):
    if not condition:
        raise ValueError(label)


def identity():
    workers = {}
    fixtures = []
    for arm, path in REPORTS.items():
        case = json.loads(path.read_bytes())["cases"]["textstat"]
        workers[arm] = case["builds"]["vela"]["sha256"]
        fixtures.append({key: case[key] for key in ("input_sha256", "input_bytes", "output", "preflight_cases")})
    require(fixtures[0] == fixtures[1], "the two app reports used different fixtures")
    return {"workers": workers, "fixture": fixtures[0]}


def collect(before, after):
    sys.path.insert(0, str(HERE.parents[3]))
    from apps import bench
    data = identity()
    programs = {"before": before.resolve(), "after": after.resolve()}
    for arm, exe in programs.items():
        require(bench.sha(exe) == data["workers"][arm], arm + " executable hash")
    samples = []
    with tempfile.TemporaryDirectory(dir=HERE.parents[3] / ".build") as tmp:
        work = Path(tmp)
        for count, (args, answer) in enumerate(bench.edges("textstat", work), 1):
            for arm, exe in programs.items():
                bench.validate(exe, args, answer, arm)
        path = work / "fixture"
        answer = bench.fixture("textstat", path)
        require(data["fixture"] == {"input_sha256": bench.sha(path), "input_bytes": path.stat().st_size,
                                   "output": answer.decode(), "preflight_cases": count + 1}, "app fixture")
        for arm, exe in programs.items():
            bench.validate(exe, [path], answer, arm)
        for order in ORDER:
            samples.append({arm: bench.measure(programs[arm], path, answer, process_clock=True) for arm in order})
    return dict(data, samples=samples)


def replay(data):
    require({k: data[k] for k in ("workers", "fixture")} == identity(), "workers or fixture")
    samples = data["samples"]
    require(len(samples) == len(ORDER), "sample count")
    for pair, order in zip(samples, ORDER):
        require(tuple(pair) == order, "pair order")
        for reading in pair.values():
            require(reading.keys() == {"cpu_ns", "wait4_cpu_ns", "wall_ns", "peak_rss_bytes"}, "units")
            require(all(type(v) is int and v > 0 for v in reading.values()), "invalid sample")
    times = [[pair[arm]["cpu_ns"] for pair in samples] for arm in ("before", "after")]
    before, after = map(statistics.median, times)
    quicker = sum(y < x for x, y in zip(*times))
    print(f"Textstat CPU ms, {before / 1e6:.3f} to {after / 1e6:.3f}, "
          f"{after / before - 1:+.1%}, {quicker}/{len(samples)} quicker pairs")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--run", type=Path, nargs=3, metavar=("BEFORE", "AFTER", "OUTPUT"))
    group.add_argument("--replay", type=Path, default=HERE / "textstat.json")
    args = parser.parse_args()
    if args.run:
        first, second, path = args.run
        require(not path.exists(), "use a fresh report path")
        result = collect(first, second)
        replay(result)
        with path.open("x") as f:
            json.dump(result, f, indent=2)
            f.write("\n")
    else:
        replay(json.loads(args.replay.read_bytes()))
