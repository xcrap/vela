"""Run from the root of Vela, passing two directories built with pair.py plus tokens/vela."""
from pathlib import Path
import hashlib
import json
import os
import statistics
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path.cwd()))
from apps import bench
import run


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compare(old, new):
    builds = [old, new]
    info = [json.loads((x/'inputs.json').read_text()) for x in builds]
    assert info[0]['harness'] == info[1]['harness']
    for path, meta in zip(builds, info):
        assert meta['kernels'] == sha(path/'pair') and meta['ledger'] == sha(path/'vela')
        meta['tokens'] = sha(path/'tokens/vela')
    cpus = sorted(os.sched_getaffinity(0))
    rounds = int(os.getenv('PAIRS', '120'))
    if rounds % 2:
        raise ValueError("use an even round count")
    report = dict(builds=info, rounds=rounds, cpus=cpus, cpu_ns={}, fixtures={})
    with tempfile.TemporaryDirectory() as work:
        source = Path(work)/'fixture'
        for name in ('packets', 'ledger', 'tokens', 'tokens-large'):
            if name != 'packets':
                answer = bench.fixture(name.split('-')[0], source,
                                       token_rows=30000 if name == 'tokens-large' else 1009)
                report['fixtures'][name] = sha(source)
            samples = []
            for i in range(-2, rounds):
                os.sched_setaffinity(0, [cpus[(i//2) % len(cpus)]])
                row = [0, 0]
                for pos in (i % 2, 1 - i % 2):
                    path = builds[pos]
                    if name == 'packets':
                        row[pos] = int(subprocess.check_output([path/'pair', name, str(i % rounds)])) / 4
                    else:
                        exe = path/'vela' if name == 'ledger' else path/'tokens/vela'
                        row[pos] = bench.measure(exe, source, answer, process_clock=name!='tokens-large')['cpu_ns']
                if i >= 0:
                    samples.append(row)
            report['cpu_ns'][name] = samples
            a, b = zip(*samples)
            print(name, *(statistics.median(c)/1e6 for c in (a, b)),
                  run.compare(b, a, .05/4), file=sys.stderr)
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    compare(*(Path(p).resolve() for p in sys.argv[1:]))
