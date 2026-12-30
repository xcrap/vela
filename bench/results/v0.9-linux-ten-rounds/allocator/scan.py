"""Paired process CPU for the native signed prefix parser on mixed digit lengths."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path.cwd() / 'apps'))
import bench


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def corpus(path):
    export = path.with_suffix('.json')
    bench.fixture('tokens', export, token_rows=30000)
    rows = json.loads(export.read_bytes(), parse_float=str, parse_int=str)['entries']
    numbers = []
    for row in rows:
        for name in ('input', 'output', 'cacheRead', 'cacheWrite', 'reasoning', 'messageCount'):
            numbers.append(row[name])
        numbers.extend(re.findall(r'[+-]?[0-9]+', row['cost']))
    for row in rows:
        if '.' in row['cost']:
            numbers.append(row['cost'].split('.')[1])
    path.write_text(','.join(numbers))
    return f"{8*len(numbers)}\n{8*sum(map(int, numbers)) % 2**64}\n".encode()


def run(binary, data, expected, measure):
    if not measure:
        if subprocess.check_output([binary, data]) != expected:
            raise ValueError(f"{binary} output")
        return
    with subprocess.Popen([binary, data], stdout=subprocess.PIPE) as p:
        _, status, usage = os.wait4(p.pid, 0)
        p.returncode = os.waitstatus_to_exitcode(status)
        if p.returncode or p.stdout.read() != expected:
            raise ValueError(f"{binary} output")
        return round(1e9*(usage.ru_utime+usage.ru_stime))


def compare(before, after, data, expected, pairs):
    cpus = sorted(os.sched_getaffinity(0))
    builds = [before, after]
    binaries = [root/'scan' for root in builds]
    for binary in binaries:
        run(binary, data, expected, False)
    samples = []
    for i in range(pairs):
        os.sched_setaffinity(0,[cpus[i//2%len(cpus)]])
        row = [0,0]
        for j in (i%2,1-i%2):
            row[j] = run(binaries[j],data,expected,True)
        samples.append(row)
    report = dict(cpus=cpus, builds=[sha(b) for b in binaries],
                  revisions=[(b/'revision').read_text().strip() for b in builds],
                  input_sha256=sha(data),output=expected.decode(),
                  order='old then new for even pairs; alternate; same CPU for both',
                  process='fresh process per sample including startup; process user + system CPU via wait4',
                  warmup='one checked invocation per binary, excluded; no filesystem cache flush',
                  cpu_ns={'scan':samples})
    print(json.dumps(report,indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument('--pairs', type=int)
    p.add_argument('paths', type=Path, nargs='+')
    options = p.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        data = Path(folder)/'input'
        expected = corpus(data)
        if options.pairs:
            compare(*options.paths, data, expected, options.pairs)
        else:
            for path in options.paths:
                run(path/'scan', data, expected, False)
                print(path, sha(path/'scan'), sha(data), expected)
