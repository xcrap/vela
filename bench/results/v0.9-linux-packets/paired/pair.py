"""Alternate two Vela builds. Run build PATH in each checkout, then compare OLD NEW."""
from pathlib import Path
import os
import hashlib
import json
import re
import statistics
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path.cwd()))
from apps import bench as app
import run as kernel


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(path):
    path.mkdir()
    driver = Path('bench/driver.c').read_text()
    refs = '\n'.join(re.search('static u64 ref_' + name + r'\(.*?\n}', driver, re.S)[0]
                     for name in ('smooth', 'packets'))
    code = r"""
#define _POSIX_C_SOURCE 200809L
#include <stdlib.h>
#include <stdio.h>
#include <time.h>
#include <stdint.h>
typedef uint64_t u64;
extern u64 smooth(u64, u64) __asm__("vx_user.vela_smooth");
extern u64 packets(u64, u64) __asm__("vx_user.vela_packets");
""" + refs + r"""
static u64 cpu(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t)) exit(2);
    return 1000000000ull*t.tv_sec + t.tv_nsec;
}
int main(int argc, char **argv) {
    if (argc != 3) return 1;
    const int packet = argv[1][0] == 'p';
    u64 (*f)(u64,u64) = packet ? packets : smooth;
    const int round = atoi(argv[2]);
    const u64 n = (packet ? 1048576 : 1000000) + (round * 11 + 1) % 64;
    const u64 seed = 0x82ad92c7ull + (round + 1) * 0x100008007ull;
    const u64 answer = (packet ? ref_packets : ref_smooth)(n, seed);
    if (f(n,seed) != answer) return 2;
    const u64 start = cpu();
    for (int i = 0; i < 4; ++i) if (f(n,seed) != answer) return 3;
    printf("%llu\n", (unsigned long long)(cpu()-start));
}
"""
    (path/'pair.c').write_text(code)
    obj = kernel.standalone_object(Path('bench/kernels.vel').resolve(), path/'vela.o',
                                   ['vela_'+n+':uu' for n in kernel.KERNELS])
    subprocess.run(['cc', *kernel.CPU, '-std=c11', path/'pair.c', *obj,
                    *kernel.LINK, '-ldl', '-pthread', '-o', path/'pair'], check=True)
    app.build('ledger', 'vela', path)
    info = dict(compiler=kernel.compiler_info(), kernels=sha(path/'pair'), ledger=sha(path/'vela'),
                assembly=sha(path/'vela.s'), harness=sha(path/'pair.c'))
    (path/'inputs.json').write_text(json.dumps(info, indent=2))


def compare(old, new):
    builds = [old, new]
    info = [json.loads((x/'inputs.json').read_text()) for x in builds]
    assert info[0]['harness'] == info[1]['harness']
    for path, meta in zip(builds, info):
        assert meta['kernels'] == sha(path/'pair') and meta['ledger'] == sha(path/'vela')
    rounds = int(os.environ.get('PAIRS', '30'))
    assert rounds in (30,120)
    report = {'builds': info, 'rounds': rounds, 'cpu_ns': {}}
    with tempfile.TemporaryDirectory() as work:
        source = Path(work)/'fixture'
        answer = app.fixture('ledger', source)
        report['input_sha256'] = sha(source)
        for name in ('smooth', 'packets', 'ledger'):
            samples = []
            for i in range(-2, rounds):
                row = [0, 0]
                for pos in (i % 2, 1 - i % 2):
                    path = builds[pos]
                    if name == 'ledger':
                        row[pos] = app.measure(path/'vela', source, answer, process_clock=True)['cpu_ns']
                    else:
                        row[pos] = int(subprocess.check_output([path/'pair', name, str(i % rounds)])) / 4
                if i >= 0:
                    samples.append(row)
            report['cpu_ns'][name] = samples
            a, b = zip(*samples)
            print(name, *(statistics.median(c)/1e6 for c in (a,b)), sum(y<x for x,y in samples),
                  kernel.compare(b, a, .05/3), file=sys.stderr)
    print(json.dumps(report,indent=2))


if __name__ == '__main__':
    {'build':build,'compare':compare}[sys.argv[1]](*(Path(p).resolve() for p in sys.argv[2:]))
