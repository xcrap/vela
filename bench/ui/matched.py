"""Checked four-way UI workloads on Apple Silicon. Keep the upstream suites separate."""
import argparse
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import shutil
import statistics
import subprocess
import tempfile

from report import PINS

ROOT = Path(__file__).resolve().parents[2]
UI = ROOT/'packages/vela-ui'
SRC = Path(__file__).with_name('matched')
FONT = 'IBMPlexSans-Regular.ttf'
ENGINES = ('Vela', 'BloodUI', 'GPUI', 'Rune')
ROWS = (30, 300, 3000)
KINDS = ('cold', 'warm')
WARMUP = 3
STEPS = 24
LABELS = 64
CASES = [f'resize_{n}' for n in ROWS]+[f'order_text_{mode}' for mode in KINDS]


def run(cwd, *args, **kw):
    return subprocess.run(args, cwd=cwd, check=True, **kw)


def output(cwd, *args):
    return run(cwd, *args, stdout=subprocess.PIPE, text=True).stdout.strip()


def stage(peers, temp, name):
    # Extract the pinned tree, excluding local build output and user files.
    dest = temp/name
    dest.mkdir()
    with tempfile.TemporaryFile() as archive:
        run(peers/name, 'git', 'archive', PINS[name], stdout=archive)
        archive.seek(0)
        run(dest, 'tar', '-xf', '-', stdin=archive)
    return dest


def cargo(cwd, target, verb, *params):
    result = run(cwd, 'cargo', '+1.101.0', verb, '--locked', '--message-format=json-render-diagnostics',
                 '--target-dir', target, *params, stdout=subprocess.PIPE, text=True)
    return {entry['target']['name']: Path(entry['executable'])
            for entry in map(json.loads, result.stdout.splitlines()) if entry.get('executable')}


def build(peers, temp):
    # The only changes to upstream are adding benchmark entry points and
    # declaring their dependencies. Build all binaries before timing begins.
    blood = stage(peers, temp, 'BloodUI')
    (blood/'workspace.blood').write_text('Workspace { members: ["."] }\n')
    manifest = blood/'package.blood'
    manifest.write_text(manifest.read_text().replace('"blood_ui_post_event"',
                        '"blood_ui_post_event", "clock_gettime_nsec_np"').replace('    ffi:',
                        '    entry: "bloodui.main"\n    caps: [.Stdio, .Fs]\n    ffi:'))
    run(blood, 'blood', 'pkg', 'fetch')
    gpui = stage(peers, temp, 'gpui')
    platform_dir = gpui/'crates/gpui_platform'
    shutil.copyfile(gpui/'assets/fonts/ibm-plex-sans'/FONT, temp/FONT)
    rune = stage(peers, temp, 'rune')
    commands = {name: [] for name in ENGINES}
    for case, module, suffix in [('resize', 'layout', ''), ('order_text','text','_text')]:
        name = 'resize_bench' if case == 'resize' else 'text_bench'
        exe = temp/('vela-'+case)
        run(ROOT, './vela', 'ui', 'build', UI/f'desktop/{name}.vel', '-o', exe)
        commands['Vela'].append([exe])
        exe = temp/('blood-'+case)
        shutil.copyfile(SRC/(case+'.blood'), blood/'sample.blood')
        run(blood, 'blood', 'build', '--release', '-o', exe)
        commands['BloodUI'].append([exe])
        examples = rune/f'crates/rune-{module}/examples'
        examples.mkdir(exist_ok=True)
        shutil.copyfile(SRC/f'rune{suffix}.rs', examples/f'{case}.rs')
        built = cargo(rune, peers/'rune/target', 'build', '--profile', 'perf',
                      '-p', 'rune-'+module, '--example', case)
        commands['Rune'].append([built[case]])
        shutil.copyfile(SRC/f'gpui{suffix}.rs', platform_dir/f'benches/{case}.rs')
        with (platform_dir/'Cargo.toml').open('a') as manifest:
            manifest.write(f'\n[[bench]]\nname = "{case}"\nharness = false\nrequired-features = ["bench-support"]\n')
    built = cargo(gpui, peers/'gpui/target', 'bench', '-p', 'gpui_platform', '--features', 'bench-support',
                  '--bench', 'resize', '--bench', 'order_text', '--no-run')
    commands['GPUI'] = [[built[case], '--test'] for case in ('resize', 'order_text')]
    return commands


def check_run(runs, mode, step, k):
    label = str(1234567890 if mode == 'warm' else 1000000000 + (step*LABELS+k)*7919)
    # Pinned IBM Plex Sans Regular cmap and 600/1000 em digit advances.
    glyphs = [59 if d == '0' else 61+int(d) for d in label]
    if len(runs) != 1 or runs[0]['family'] != 'IBM Plex Sans' or runs[0]['glyphs'] != glyphs:
        raise ValueError(f'wrong font or glyphs for {label}')
    positions = runs[0]['positions']
    if len(positions) != len(label) or any(not math.isfinite(y) or not abs(x-i*9.6) < 0.1
                                          for i, (x, y) in enumerate(positions)):
        raise ValueError(f'wrong glyph positions for {label}')


def parse(engine, lines):
    times = {key: [] for key in CASES}
    pending = []
    for line in lines:
        if line.startswith('RUN '):
            pending.append(json.loads(line[4:]))
            continue
        if not line.startswith(('TEXT ', 'SAMPLE ')):
            continue
        group, label, tick, work, elapsed = line.split()
        tick, work, elapsed = map(int, (tick, work, elapsed))
        if group == 'TEXT':
            name = 'order_text_'+label
            expected = LABELS if engine == 'Vela' else 0
            if len(pending) != expected or work != LABELS:
                raise ValueError('incomplete text batch')
            for k, runs in enumerate(pending):
                check_run(runs, label, tick, k)
            pending.clear()
        else:
            name = 'resize_'+label
            if work != 1100+tick*75 % 400:
                raise ValueError('different resize trace')
        if name not in times or len(times[name]) != tick or elapsed <= 0:
            raise ValueError(f'invalid {engine} sample {line}')
        times[name].append(elapsed)
    if pending or any(len(values) != STEPS for values in times.values()):
        raise ValueError(f'incomplete {engine} trial')
    return times


def verdict(vela, peer):
    if len(vela) != 2 or len(peer) != 2:
        raise ValueError('two independent passes required')
    scores = set()
    for v, p in zip(vela, peer):
        if not (math.isfinite(v) and math.isfinite(p) and v > 0 and p > 0):
            raise ValueError('invalid median')
        scores.add('win' if v <= p*0.97 else 'loss' if p <= v*0.97 else 'tie')
    return scores.pop() if len(scores) == 1 else 'mixed'


def summarize(trials):
    if len(trials) != 2:
        raise ValueError('two independent passes required')
    rows = []
    for name in CASES:
        count = LABELS if name.startswith('order_text') else 1
        medians = {engine: [statistics.median(t[engine][name][WARMUP:])/count for t in trials]
                   for engine in ENGINES}
        if any(not math.isfinite(n) or n <= 0 for pair in medians.values() for n in pair):
            raise ValueError('invalid median')
        rows.append(dict(case=name, ops=count, median_ns=medians,
                         verdict={k: verdict(medians['Vela'], medians[k]) for k in ENGINES[1:]}))
    return rows


def save(out, report):
    rows = summarize(report['trials'])
    strict = all(v == 'win' for row in rows for v in row['verdict'].values())
    report.update(rows=rows, strict=strict)
    (out/'results.json').write_text(json.dumps(report, indent=2)+'\n')
    lines = ['# Matched UI workloads', '', 'Median thread CPU nanoseconds per resize or per label, first pass / reverse pass. '
             'Results include three warm-up batches in the raw samples only. The last column compares Vela with BloodUI, GPUI and Rune in that order.', '',
             '| Workload | Vela | BloodUI | GPUI | Rune | Verdict |', '|---|---:|---:|---:|---:|---|']
    for row in rows:
        pairs = [' / '.join(f'{n:,.2f}' for n in pair) for pair in row['median_ns'].values()]
        lines.append('| '+' | '.join([row['case'], *pairs, ', '.join(row['verdict'].values())])+' |')
    lines.extend(['', 'Strict pass.' if strict else 'Strict threshold missed.',
                  'See the [workload definitions](../../ui/README.md) and [raw samples](results.json).', ''])
    (out/'README.md').write_text('\n'.join(lines))
    print('\n'.join(lines))
    return strict


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('peers', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--strict', action='store_true')
    args = parser.parse_args()
    peers, out = args.peers.resolve(), args.out.resolve()
    if platform.system() != 'Darwin' or platform.machine() != 'arm64':
        parser.error('requires Apple Silicon and the Darwin thread CPU clock')
    for name, revision in PINS.items():
        cwd = peers/name
        if output(cwd,'git','rev-parse','HEAD') != revision or output(cwd,'git','status','--porcelain'):
            parser.error(f'expected clean {name} at {revision}')
    if out.exists():
        parser.error('choose a new results directory')
    sources = [*sorted(SRC.glob('*.rs')), *sorted(SRC.glob('*.blood')), Path(__file__).resolve(),
               *sorted((UI/'desktop').glob('*.vel')), *sorted((UI/'native').glob('*.[hms]'))]
    report = dict(source_sha256={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
                  pins=PINS, clock='CLOCK_THREAD_CPUTIME_ID', warmup=WARMUP, steps=STEPS,
                  machine=output(ROOT,'sysctl','-n','machdep.cpu.brand_string'), macos=platform.mac_ver()[0],
                  blood=output(ROOT,'blood','--version'), rust=output(ROOT,'rustc','+1.101.0','--version'),
                  workspace=output(ROOT,'git','rev-parse','HEAD'), ui=output(UI,'git','rev-parse','HEAD'),
                  dirty=bool(output(ROOT,'git','status','--porcelain')), trials=[], order=[])
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/'.build') as temp:
        temp = Path(temp)
        commands = build(peers, temp)
        report['font_sha256'] = hashlib.sha256((temp/FONT).read_bytes()).hexdigest()
        for order in [ENGINES, ENGINES[::-1]]:
            trial = {}
            for engine in order:
                print(f'Measuring {engine}', flush=True)
                lines = []
                report['order'].append(dict(engine=engine, start=datetime.datetime.now().astimezone().isoformat(),
                                            load=os.getloadavg()))
                for command in commands[engine]:
                    try:
                        result = run(temp, *command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, timeout=180)
                    except subprocess.CalledProcessError as error:
                        print(error.stdout[-2000:])
                        raise
                    lines.extend(result.stdout.splitlines())
                trial[engine] = parse(engine, lines)
            report['trials'].append(trial)
    if not save(out, report) and args.strict:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
