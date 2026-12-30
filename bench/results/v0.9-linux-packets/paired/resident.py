"""Measure checked Packet calls in long-lived, alternating Vela processes.

Run at the Vela repository root. OLD and NEW are pair.py build directories,
or use this script's 'build DIR' subcommand once in each checkout. Both
workers remain alive but only the worker sent the round number does work.
No process startup time enters the kernel CPU samples.
"""
from pathlib import Path
import hashlib
import json
import statistics
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path("bench").resolve()))
import run as kernel


HEADER = r"""
#define _POSIX_C_SOURCE 200809L
#include <stdio.h>
#include <stdint.h>
#include <inttypes.h>
#include <stdlib.h>
#include <time.h>
#include <sys/resource.h>
typedef uint64_t u64;
extern u64 packets(u64, u64) __asm__("vx_user.vela_packets");
"""
MAIN = r"""
static u64 ticks(void) {
    struct timespec t;
    if (clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t)) exit(2);
    return 1000000000ull*t.tv_sec + t.tv_nsec;
}
int main(void) {
    int r;
    while (scanf("%d", &r) == 1) {
        if (r < -1 || r >= 24) return 2;
        const u64 n = 1048576 + (r < 0 ? 0 : (r * 11 + 1) % 64);
        const u64 seed = 0x82ad92c7ull + (r + 1) * 0x100008007ull;
        const u64 expected = ref_packets(n, seed);
        struct rusage before, after;
        if (getrusage(RUSAGE_SELF, &before)) return 3;
        const u64 start = ticks();
        for (int i = 0; i < (r < 0 ? 1 : 3); i++) {
            if (packets(n, seed) != expected) {
                fprintf(stderr, "Packet result mismatch in round %d, call %d\n", r, i);
                return 4;
            }
        }
        const u64 elapsed = ticks() - start;
        if (getrusage(RUSAGE_SELF, &after)) return 5;
        printf("%" PRIu64 " %ld %" PRIu64 "\n", elapsed,
               after.ru_minflt-before.ru_minflt, expected);
        fflush(stdout);
    }
    return 0;
}
"""


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def build(path):
    path.mkdir()
    kernel.standalone_object(Path('bench/kernels.vel').resolve(), path/'vela.o',
                             ['vela_'+n+':uu' for n in kernel.KERNELS])
    info = dict(compiler=kernel.compiler_info(), assembly=digest(path/'vela.s'))
    (path/'inputs.json').write_text(json.dumps(info, indent=2))


def prepare(path, source, exe):
    inputs = json.loads((path/'inputs.json').read_text())
    assembly = digest(path/'vela.s')
    if assembly != inputs['assembly']:
        raise ValueError(f'assembly changed in {path}')
    obj, script = path/'vela.o', path/'vela.o.ld'
    subprocess.run(['cc', *kernel.CPU, '-std=c11', source, obj, '-Xlinker', '-T',
                    '-Xlinker', script, *kernel.LINK, '-ldl', '-pthread', '-o', exe],
                   check=True)
    return dict(compiler=inputs['compiler'], assembly=assembly, obj=digest(obj),
                ld=digest(script), executable=digest(exe))


def session(executables, number):
    samples = []
    workers = []
    try:
        for exe in executables:
            workers.append(subprocess.Popen([exe], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                            text=True))
        for r in range(-1, 24):
            first = (r + number) % 2
            row = dict(session=number, round=r, first=first, calls=1 if r < 0 else 3,
                       cpu_ns=[0, 0], minor_faults=[0, 0])
            answers = []
            for j in (first, 1-first):
                worker = workers[j]
                print(r, file=worker.stdin, flush=True)
                reply = worker.stdout.readline().split()
                if len(reply) != 3:
                    raise RuntimeError(f'worker {j} failed in round {r}')
                elapsed, faults, answer = map(int, reply)
                if elapsed <= 0 or faults < 0:
                    raise ValueError(reply)
                row['cpu_ns'][j] = elapsed / row['calls']
                row['minor_faults'][j] = faults
                answers.append(answer)
            if answers[0] != answers[1]:
                raise ValueError('reference answers differ')
            row['result_u64'] = str(answers[0])
            samples.append(row)
    finally:
        for worker in workers:
            worker.stdin.close()
        for worker in workers:
            worker.wait()
    if any(w.returncode for w in workers):
        raise RuntimeError('worker exited with an error')
    return samples


def compare(old, new):
    driver = Path('bench/driver.c').read_text()
    start = driver.index('static u64 ref_packets(')
    end = driver.index('\n}', start) + 2
    with tempfile.TemporaryDirectory() as work:
        source = Path(work)/'resident.c'
        source.write_text(HEADER + driver[start:end] + MAIN)
        exes = [Path(work)/name for name in ('old', 'new')]
        builds = [prepare(path, source, exe) for path, exe in zip((old, new), exes)]
        samples = []
        for number in range(4):
            samples.extend(session(exes, number))
        measured = [row for row in samples if row['round'] >= 0]
        a, b = zip(*(row['cpu_ns'] for row in measured))
        print('CPU ms', *(statistics.median(c)/1e6 for c in (a, b)),
              'faster pairs', sum(y < x for x, y in zip(a, b)), '/', len(a), file=sys.stderr)
        for group in range(4):
            row = [s for s in measured if s['session'] == group]
            print('session', group, 'ms/call', *(round(statistics.median(v)/1e6, 4)
                  for v in zip(*(s['cpu_ns'] for s in row))), file=sys.stderr)
        report = dict(builds=builds, harness=digest(source),
                      source=digest(Path('bench/kernels.vel')),
                      description='[previous, candidate] CPU ns per call, minor faults per batch. '
                                  'Round -1 is an excluded warm-up. First 0 means previous first. '
                                  'Repeated rounds share arena state within each session.',
                      samples=samples)
        print(json.dumps(report, indent=2))


if __name__ == '__main__':
    {'build': build, 'compare': compare}[sys.argv[1]](*(Path(p).resolve() for p in sys.argv[2:]))
