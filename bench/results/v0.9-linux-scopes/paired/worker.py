"""Compare Vela workers built from two checkouts of the upstream suite."""
import hashlib
import json
import os
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path.cwd()))
from bench.upstream.full.run import run_one
from bench.upstream.full.build import build_vela

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def compare(old, new, rows):
    sums = Path("bench/upstream/full/sums.tsv")
    expected = dict(line.split() for line in sums.read_text().splitlines() if not line.startswith("#"))
    cpus = sorted(os.sched_getaffinity(0))
    builds = [old, new]
    report = dict(cpus=cpus, builds=[sha(d / "vx") for d in builds], golden=sha(sums), elapsed_ns={})
    for name in rows:
        for folder in builds:
            run_one(folder, "vela", name, expected[name], check=True)
        samples = []
        for i in range(10):
            os.sched_setaffinity(0, [cpus[i//2 % len(cpus)]])
            row = [0, 0]
            for j in (i % 2, 1 - i % 2):
                row[j] = run_one(builds[j], "vela", name, expected[name])
            samples.append(row)
        report["elapsed_ns"][name] = samples
        print(name, *(statistics.median(c)/1e6 for c in zip(*samples)), file=sys.stderr)
    print(json.dumps(report,indent=2))

if __name__ == "__main__":
    if sys.argv[1] == "build":
        folder = Path(sys.argv[2]).resolve()
        folder.mkdir()
        build_vela(folder)
    else:
        compare(Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:])
