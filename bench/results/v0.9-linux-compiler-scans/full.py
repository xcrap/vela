"""Diagnostic single-invocation process CPU pairs. Run from repository root on Linux."""
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def measure(binary, name, expected):
    with subprocess.Popen([binary, name], stdout=subprocess.PIPE,
                          env=dict(os.environ, BVR_CHECK="1")) as p:
        _, status, usage = os.wait4(p.pid, 0)
        p.returncode = os.waitstatus_to_exitcode(status)
        data = p.stdout.read().decode().split()
        if p.returncode or data != ["ROW", name, expected, "0"]:
            raise ValueError((binary, name, p.returncode, data))
        return round(1e9 * (usage.ru_utime + usage.ru_stime))


def compare(old, new, pairs, rows):
    sums = Path("bench/upstream/full/sums.tsv")
    expected = dict(line.split() for line in sums.read_text().splitlines() if not line.startswith("#"))
    cpus = sorted(os.sched_getaffinity(0))
    builds = [old / "vx", new / "vx"]
    report = dict(cpus=cpus, builds=[sha(b) for b in builds], golden=sha(sums), cpu_ns={})
    report['revisions'] = [(r / 'revision').read_text().strip() for r in (old, new)]
    report['order'] = 'old then new for even pairs; alternate; same CPU for both'
    report['process'] = 'fresh process per sample including startup; process user + system CPU via wait4'
    report['warmup'] = 'one checked invocation per binary and workload, excluded from comparison; no filesystem cache flush'
    report['checksums'] = {name: expected[name] for name in rows}
    for name in rows:
        for b in builds:
            measure(b, name, expected[name])
        samples = []
        for i in range(pairs):
            os.sched_setaffinity(0, [cpus[i // 2 % len(cpus)]])
            row = [0, 0]
            for j in (i % 2, 1 - i % 2):
                row[j] = measure(builds[j], name, expected[name])
            samples.append(row)
        report["cpu_ns"][name] = samples
        print(name, *(statistics.median(c) / 1e6 for c in zip(*samples)), file=sys.stderr)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    compare(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4:])
