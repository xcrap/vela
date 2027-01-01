"""Preserve upstream units, incomplete rows and provenance. Never infer a speed verdict."""
import argparse
import json
import math
from pathlib import Path
import re

PINS = {
    'BloodUI': 'abb49de135d6be92ccf26517632d251e147f651f',
    'gpui': 'e7aeb804605e8b220d0213e47617e23a5c258b3b',
    'rune': '43e2e37e6f8414d668d487ba6b7d4f499924f653',
}
COUNTS = {'Vela':40, 'BloodUI':34, 'GPUI':21, 'Rune':16}


def read(path):
    return json.loads(path.read_text())


def gpui_name(path):
    group, kind, event = path.parts
    if group == 'InteractiveRows' and kind == 'rows' and event.isdigit():
        return 'interactive_rows_' + event
    if kind == 'frame' and group == 'RealisticUi':
        return 'realistic_ui_' + event.replace('-', '_')
    if kind == 'frame' and group == 'DashboardTable':
        action, size = event.split('-')
        return f'dashboard_table_{size}_{action}'
    raise ValueError(f'unknown GPUI case {path}')


def collect(directory, criterion):
    vela = read(directory/'vela.json')
    blood = read(directory/'blood.json')
    rune = read(directory/'rune.json')
    if vela['errors'] or not PINS['rune'].startswith(rune['binaryRev']):
        raise ValueError('incomplete Vela run or wrong Rune binary')
    cases = {}

    def add(case, tool, median, **more):
        if not re.fullmatch('[a-z0-9_]+', case) or not math.isfinite(median) or median <= 0:
            raise ValueError(f'invalid {tool} result for {case}')
        row = cases.setdefault(case, {})
        if tool in row:
            raise ValueError(f'duplicate {tool} result for {case}')
        row[tool] = dict(median_ns=median, **more)

    for row in vela['rows']:
        add(row['name'], 'Vela', row['median_ns'], p95_ns=row['p95_ns'])
    for row in blood['rows']:
        case = row['name'].removeprefix('bloodui.bench_').removeprefix('rune_')
        add(case, 'BloodUI', row['median_ns'], p95_ns=row['p95_ns'])
    for row in rune['results']:
        add(row['name'], 'Rune', row['medianNs'], p95_ns=row['p95Ns'])
    for path in sorted(criterion.glob('**/new/estimates.json')):
        name = gpui_name(path.parent.parent.relative_to(criterion))
        estimate = read(path)['median']
        samples = read(path.with_name('sample.json'))
        add(name, 'GPUI', estimate['point_estimate'], estimate=estimate, samples=samples)
    counts = {tool:sum(tool in row for row in cases.values()) for tool in COUNTS}
    if counts != COUNTS or len(cases) != COUNTS['Vela'] or any(len(row) < 2 for row in cases.values()):
        raise ValueError(f'unexpected or incomplete workloads {counts} in {len(cases)} cases')
    return dict(counts=counts, comparable=False, strictVerdict=None, upstream=PINS,
                cases=dict(sorted(cases.items())))


def render(result):
    lines = ['# UI elapsed times', '',
             'Each number is the median in milliseconds per frame or operation from the named harness. '
             'A dash means the harness has no result for that row. The workloads and timing boundaries differ. '
             'No row qualifies for the strict CPU comparison. See the [method and differences](../../ui/README.md).', '',
             '| Scenario | Vela | BloodUI | GPUI | Rune |', '|---|---:|---:|---:|---:|']
    for case, row in result['cases'].items():
        values = [format(row[k]['median_ns']/1e6, '.6f') if k in row else '—' for k in COUNTS]
        lines.append('| `' + case + '` | ' + ' | '.join(values) + ' |')
    return '\n'.join(lines) + '\n'


def save(out, criterion):
    result = collect(out, criterion)
    with (out/'results.json').open('x') as file:
        json.dump(result, file, indent=2)
        file.write('\n')
    with (out/'README.md').open('x') as file:
        file.write(render(result))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('out', type=Path)
    parser.add_argument('criterion', type=Path)
    args = parser.parse_args()
    save(args.out, args.criterion)
