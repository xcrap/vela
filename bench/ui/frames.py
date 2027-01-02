"""Checked UI rendering, headless application and complex text comparisons on Apple Silicon."""
import argparse
import datetime
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import re
import shutil
import statistics
import subprocess
import tempfile

from matched import ROOT, UI, PINS, ENGINES, WARMUP, STEPS, stage, cargo, output, run, verdict

SRC = Path(__file__).with_name('frames')
FONT = Path('/System/Library/Fonts/Supplemental/Arial.ttf')
STEMS = dict(latin='Café Αθήνα Мир ', marks='Café ä ñ ', hebrew='שלום עולם ', arabic='سلام عليكم ', routes='')
CASES = ('gpu', 'seats', 'editor', *STEMS)
BATCH = 32


def build(peers, temp):
    blood = stage(peers, temp, 'BloodUI')
    (blood/'workspace.blood').write_text('Workspace { members: ["."] }\n')
    manifest = blood/'package.blood'
    manifest.write_text(manifest.read_text().replace('    ffi: Ffi { symbols: ["blood_ui_post_event"] }', '''
    entry: "bloodui.main"
    caps: [.Stdio, .Fs]
    ffi: Ffi { symbols: ["blood_ui_post_event", "clock_gettime_nsec_np", "frame_*"],
        macos: Link { c_sources: ["blood.m"], c_flags: ["-fobjc-arc"] } }'''))
    run(blood, 'blood', 'pkg', 'fetch')
    lock = (blood/'package.lock').read_text()
    digest = re.search(r'name: "ui"[^}]*hash: "blake3:([a-f0-9]{64})"', lock).group(1)
    headers = Path.home()/'.cache/blood/v1/pkgs'/digest
    (blood/'mac').mkdir(exist_ok=True)
    for name in ('ui_host_abi.h','ui_host_abi_gen.h','mac/ui_abi.h','mac/ui_types.h'):
        shutil.copyfile(headers/name, blood/name)
    for name in ('blood.m', 'sample.blood'):
        shutil.copyfile(SRC/name, blood/name)
    run(blood, 'blood', 'build', '--release', '-o', temp/'blood')
    run(ROOT, './vela', 'ui', 'build', UI/'desktop/frames_bench.vel', '-o', temp/'vela')
    commands = {'BloodUI': [temp/'blood'], 'Vela': [temp/'vela']}
    for engine, package, folder in [('gpui','gpui_platform','benches'),('rune','rune-render-core','examples')]:
        root = stage(peers, temp, engine)
        crate = root/'crates'/package
        adapter = crate/folder
        adapter.mkdir(exist_ok=True)
        shutil.copyfile(SRC/(engine+'.rs'), adapter/'frames.rs')
        shutil.copyfile(SRC/'common.rs', adapter/'common.inc')
        manifest = crate/'Cargo.toml'
        if engine == 'gpui':
            with manifest.open('a') as f:
                f.write('\n[[bench]]\nname = "frames"\nharness = false\nrequired-features = ["bench-support"]\n')
            built = cargo(root, peers/'gpui/target', 'bench', '-p', package, '--features', 'bench-support',
                          '--bench', 'frames', '--no-run')
            commands['GPUI'] = [built['frames'], '--test']
        else:
            # One workspace dev-dependency for the driver. Only the local
            # package dependency list may change. Pin all external versions.
            manifest.write_text(manifest.read_text().replace('[dev-dependencies]\n',
                '[dev-dependencies]\nrune-layout = { workspace = true }\n'))
            lock = root/'Cargo.lock'
            original = lock.read_text()
            block = original.split('name = "rune-render-core"\n',1)[1].split('[[package]]',1)[0]
            deps = re.findall(r'^ "([^"]+)",$', block, flags=re.M)
            updated = block.replace(''.join(f' "{x}",\n' for x in deps),
                                    ''.join(f' "{x}",\n' for x in sorted(deps+['rune-layout'])))
            lock.write_text(original.replace('name = "rune-render-core"\n'+block,
                                             'name = "rune-render-core"\n'+updated))
            built = cargo(root, peers/'rune/target', 'build', '--profile','perf','-p',package,'--example','frames')
            commands['Rune'] = [built['frames']]
    return commands


def split_glyphs(lines):
    current = []
    for line in lines:
        if line.startswith('GL '):
            _, glyph, x, y = line.split()
            current.append((int(glyph), float(x), float(y)))
        elif line == 'END':
            yield current
            current = []
        elif line.startswith('RUN '):
            runs = json.loads(line[4:])
            if current or any(r['family'] != 'Arial' or len(r['glyphs']) != len(r['positions']) for r in runs):
                raise ValueError('malformed line or font substitution')
            yield [(g, x, y) for r in runs for g, (x, y) in zip(r['glyphs'], r['positions'])]
        elif line.startswith('FRAME '):
            if current:
                raise ValueError('unterminated glyphs')
            yield line
    if current:
        raise ValueError('truncated glyphs')


def route(i):
    a = ['Porto', 'Pico', 'São Jorge', 'Horta', 'Faial', 'Lisboa', 'Évora', 'Faro']
    b = ['Κως', 'Ρόδος', 'Νάξος', 'Πάρος', 'Σάμος', 'Κρήτη', 'Χίος', 'Θήρα']
    c = ['بيروت', 'دمشق', 'عمان', 'الدوحة', 'القاهرة', 'دبي', 'الرياض', 'جدة', 'بغداد', 'تونس', 'مسقط', 'الرباط']
    return ' / '.join((a[i%8], b[i//8%8], c[i//64]))


def reference(temp):
    run(temp, 'clang', '-O2', '-fobjc-arc', '-framework', 'Foundation', '-framework', 'CoreText',
        SRC/'reference.m', '-o', temp/'reference')
    corpus = ''.join((route(i) if case=='routes' else f'{stem}{1000000+i}')+'\n'
                     for case,stem in STEMS.items() for i in range(STEPS*BATCH))
    lines = run(temp, './reference', input=corpus, stdout=subprocess.PIPE, text=True).stdout.splitlines()
    result = list(split_glyphs(lines))
    if len(result) != len(STEMS)*STEPS*BATCH or not all(result):
        raise ValueError('incomplete Core Text reference')
    return result


def compare(actual, expected):
    if len(actual) != len(expected):
        return f'expected {len(expected)} glyphs, received {len(actual)}'
    for i, ((glyph, x, y), (want, a, b)) in enumerate(zip(actual, expected)):
        if glyph != want:
            return f'glyph {i} expected {want}, received {glyph}'
        if not (math.isfinite(y) and abs(x-a) <= 0.1 and abs((y-actual[0][2])-(b-expected[0][2])) <= 0.1):
            return f'position {i} expected ({a}, {b}), received ({x}, {y})'


def parse(lines, expected):
    samples = {}
    pending = []
    offset = 0
    index = 0
    for entry in split_glyphs(lines):
        if not isinstance(entry, str):
            pending.append(entry)
            continue
        _, case, step, cpu, wall = entry.split()
        if index >= STEPS*len(CASES) or (case, int(step)) != (CASES[index//STEPS], index%STEPS):
            raise ValueError('unexpected workload, duplicate or missing step')
        if min(int(cpu),int(wall)) <= 0 or len(pending) != (BATCH if case in STEMS else 0):
            raise ValueError('invalid timing or incomplete glyph output')
        sample = samples.setdefault(case, dict(cpu=[],wall=[],mismatches=0))
        for k, item in enumerate(pending):
            problem = compare(item, expected[offset])
            if problem:
                sample['mismatches'] += 1
                sample.setdefault('first',f'step {step}, line {k}, {problem}')
            offset += 1
        pending.clear()
        sample['cpu'].append(int(cpu))
        sample['wall'].append(int(wall))
        index += 1
    if pending or offset != len(expected) or index != STEPS*len(CASES):
        raise ValueError('missing or extra workload output')
    return samples


def expected_frames():
    black, white, green = (bytes.fromhex(c) for c in ('000000ff', 'ffffffff', '00ff00ff'))
    for case in ('gpu','seats','editor'):
        anchor = (0,0)
        selected = set()
        cell = 20
        for step in range(STEPS):
            if case != 'gpu':
                col = (step*107+37)%(cell*32)//cell
                row = (step*53+7)%384//16
                if case == 'seats':
                    selected.symmetric_difference_update({(row,col)})
                else:
                    # Independent containment test for each cell.
                    for y in range(24):
                        for x in range(32):
                            if (x-anchor[1])*(x-col) <= 0 and (y-anchor[0])*(y-row) <= 0:
                                selected.symmetric_difference_update({(y,x)})
                    anchor = (row,col)
                cell = 36-cell
            inverse = case == 'gpu' and step%2
            frame = bytearray()
            for row in range(24):
                stripe = b''.join((green if (row,col) in selected else
                                  white if (row+col+inverse)%2 else black)*cell for col in range(32))
                frame.extend((stripe + black*(640-cell*32))*16)
            yield case, step, frame


def pixels(path, samples):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for case, step, frame in expected_frames():
            actual = f.read(len(frame))
            h.update(actual)
            if actual != frame:
                samples[case]['mismatches'] += 1
                samples[case].setdefault('first', f'pixel mismatch in frame {step}')
        if f.read(1):
            raise ValueError('extra frame output')
    return h.hexdigest()


def summarize(trials):
    if len(trials) != 2:
        raise ValueError('two independent passes required')
    rows = []
    for case in CASES:
        errors = {e: sum(t[e][case]['mismatches'] for t in trials) for e in ENGINES}
        count = BATCH if case in STEMS else 1
        for metric in ('cpu','wall'):
            medians = {}
            for e in ENGINES:
                series = [t[e][case][metric] for t in trials]
                if any(len(x) != STEPS or min(x) <= 0 for x in series):
                    raise ValueError('incomplete or invalid trial')
                medians[e] = [statistics.median(x[WARMUP:])/count for x in series]
            results = {e: ('unranked' if errors['Vela'] or errors[e] else verdict(medians['Vela'],medians[e]))
                       for e in ENGINES[1:]}
            rows.append(dict(case=case, metric=metric, mismatch_counts=errors,
                             median_ns=medians, verdict=results))
    return rows


def save(out, report):
    rows = summarize(report['trials'])
    strict = all(v == 'win' for row in rows for v in row['verdict'].values())
    report.update(rows=rows, strict=strict)
    out.mkdir(parents=True,exist_ok=False)
    (out/'results.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
    lines = ['# Offscreen frames and complex text','',
             'Median microseconds per frame or label, forward / reverse. CPU measures the calling thread. '
             'Wall time includes GPU completion for all frame cases. The last column compares Vela with BloodUI, GPUI and Rune in order. '
             'An asterisk indicates a reference mismatch. Its timings are descriptive only.','',
             '| Case | Clock | Vela | BloodUI | GPUI | Rune | Verdicts |',
             '|---|---|---:|---:|---:|---:|---|']
    for row in rows:
        values = [' / '.join(f'{ns/1000:.3f}' for ns in row['median_ns'][e]) +
                  ('∗' if row['mismatch_counts'][e] else '') for e in ENGINES]
        lines.append('| '+' | '.join([row['case'],row['metric'], *values, ', '.join(row['verdict'].values())])+' |')
    lines += ['', '## Validation','']
    for case in CASES:
        for e in ENGINES:
            samples = [t[e][case] for t in report['trials']]
            problems = [s for s in samples if s['mismatches']]
            if problems:
                n = sum(p['mismatches'] for p in problems)
                lines.append(f"- {e} {case} had {n} mismatches across two passes. First at {problems[0]['first']}.")
    lines += ['', 'See the [protocol](../../ui/frames/) and [raw data](results.json) for inputs, platform, source hashes and all samples.','']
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
        parser.error('requires Apple Silicon, Metal and Darwin clocks')
    if out.exists():
        parser.error('choose a new output directory')
    for name,pin in PINS.items():
        cwd = peers/name
        if output(cwd,'git','rev-parse','HEAD') != pin or output(cwd,'git','status','--porcelain'):
            parser.error(f'expected clean {name} at {pin}')
    sources = [Path(__file__).resolve(), SRC.parent/'matched.py', *sorted(SRC.glob('*.*')),
               *sorted((UI/'desktop').glob('*.vel')), *sorted((UI/'native').glob('*.[hms]'))]
    report = dict(source_sha256={str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
                  pins=PINS, clocks=['CLOCK_THREAD_CPUTIME_ID','CLOCK_UPTIME_RAW'], warmup=WARMUP, steps=STEPS,
                  machine=output(ROOT,'sysctl','-n','machdep.cpu.brand_string'), macos=platform.mac_ver()[0],
                  blood=output(ROOT,'blood','--version'), rust=output(ROOT,'rustc','+1.101.0','--version'),
                  clang=output(ROOT,'clang','--version').splitlines()[0],
                  workspace=output(ROOT,'git','rev-parse','HEAD'), ui=output(UI,'git','rev-parse','HEAD'),
                  dirty=bool(output(ROOT,'git','status','--porcelain')), trials=[], order=[])
    with tempfile.TemporaryDirectory(dir=ROOT/'.build') as temp:
        temp = Path(temp)
        shutil.copyfile(FONT, temp/'Arial.ttf')
        report['font_sha256'] = hashlib.sha256(FONT.read_bytes()).hexdigest()
        expected = reference(temp)
        commands = build(peers,temp)
        for order in [ENGINES,ENGINES[::-1]]:
            trial = {}
            for engine in order:
                print(f'Measuring {engine}',flush=True)
                info = dict(engine=engine,start=datetime.datetime.now().astimezone().isoformat(),load=os.getloadavg())
                path = temp/'frames.bin'
                path.unlink(missing_ok=True)
                result = subprocess.run(commands[engine],cwd=temp,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                        text=True,timeout=180)
                if result.returncode:
                    print(result.stdout[-2000:])
                    result.check_returncode()
                samples = parse(result.stdout.splitlines(), expected)
                info['pixels_sha256'] = pixels(path, samples)
                report['order'].append(info)
                trial[engine] = samples
            report['trials'].append(trial)
    if not save(out,report) and args.strict:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
