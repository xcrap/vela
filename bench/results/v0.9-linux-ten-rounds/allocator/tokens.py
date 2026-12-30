"""Run from a Vela checkout with Python -B, Linux x86-64, CPU slot reserved."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

ROOT = Path.cwd()
sys.path.insert(0, str(ROOT / 'apps'))
import bench as suite

NAMES = ('textstat', 'manifest', 'ledger', 'tokens')


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def one(binary, input_path, expected):
    with subprocess.Popen([binary, input_path], stdout=subprocess.PIPE) as p:
        _, status, usage = os.wait4(p.pid, 0)
        p.returncode = os.waitstatus_to_exitcode(status)
        data = p.stdout.read()
        if p.returncode or data != expected:
            raise ValueError((binary, p.returncode, data[:256], expected[:256]))
        return round(1e9 * (usage.ru_utime + usage.ru_stime))


def build(out):
    out.mkdir()
    for name in NAMES:
        src = ROOT / f"apps/vela-{name}/main.vel"
        for command, output in [('asm', name + '.s'), ('build', name)]:
            subprocess.run([ROOT / 'vela', command, src, '-o', out / output], check=True)


def trial(args):
    with tempfile.TemporaryDirectory() as work:
        cpus = sorted(os.sched_getaffinity(0))
        report = dict(cpus=cpus, pairs=args.pairs, cases={},
                      revisions=[(r / 'revision').read_text().strip() for r in (args.before, args.after)],
                      order='old then new for even pairs; alternate; same CPU for both',
                      process='fresh process per sample including startup; process user + system CPU via wait4',
                      warmup='one checked invocation per binary and workload, not timed in comparison; no filesystem cache flush')
        for n in (1009, 30000):
            name = 'tokens'
            source = Path(work) / name
            expected = suite.fixture(name, source, token_rows=n)
            binaries = [root / name for root in (args.before, args.after)]
            rows = []
            for i in range(-1, args.pairs):
                os.sched_setaffinity(0, [cpus[i // 2 % len(cpus)]])
                row = [0, 0]
                for j in (i % 2, 1 - i % 2):
                    row[j] = one(binaries[j], source, expected)
                if i >= 0:
                    rows.append(row)
            report['cases'][f'tokens-{n}'] = dict(input_sha256=sha(source), output=expected.decode(),
                                         binary_sha256=[sha(p) for p in binaries], cpu_ns=rows)
            print(name, n, *(statistics.median(c) / 1e6 for c in zip(*rows)), file=sys.stderr)
        print(json.dumps(report, indent=2))


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='command', required=True)
    b = sub.add_parser('build')
    b.add_argument('out', type=Path)
    t = sub.add_parser('trial')
    t.add_argument('before', type=Path)
    t.add_argument('after', type=Path)
    t.add_argument('pairs', type=int)

    opts = p.parse_args()
    if opts.command == 'build':
        build(opts.out)
    else:
        trial(opts)
