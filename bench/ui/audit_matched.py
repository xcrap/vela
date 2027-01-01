"""Recompute the four-way verdict from a saved timing run. No native build needed."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

from matched import CASES, ENGINES, PINS, ROOT, SRC, STEPS, UI, WARMUP, summarize


def audit(data, sources=False):
    if (data['pins'] != PINS or data['clock'] != 'CLOCK_THREAD_CPUTIME_ID'
            or data['steps'] != STEPS or data['warmup'] != WARMUP
            or data['font_sha256'] != '975dcda37d80f038dcd143c22e33ca2d97a0cc5a929aace1c749153b0fe1afa5'):
        raise ValueError('incompatible protocol')
    if tuple(entry['engine'] for entry in data['order']) != ENGINES + ENGINES[::-1]:
        raise ValueError('expected forward and reverse order')
    for trial in data['trials']:
        if set(trial) != set(ENGINES):
            raise ValueError('missing or unexpected engine')
        for engine, cases in trial.items():
            if set(cases) != set(CASES):
                raise ValueError(f'wrong set of workloads for {engine}')
            for name, samples in cases.items():
                if len(samples) != STEPS or not all(type(v) is int and v > 0 for v in samples):
                    raise ValueError(f'invalid {engine} samples for {name}')
    rows = summarize(data['trials'])
    counts = Counter(v for row in rows for v in row['verdict'].values())
    passed = counts['win'] == len(CASES)*(len(ENGINES)-1)
    if rows != data['rows'] or data['strict'] is not passed:
        raise ValueError('saved medians or verdicts differ from raw samples')
    if sources:
        files = [*SRC.glob('*.rs'), *SRC.glob('*.blood'), SRC.with_suffix('.py'),
                 *(UI/'desktop').glob('*.vel'), *(UI/'native').glob('*.[hms]')]
        current = {str(f.relative_to(ROOT)): hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
        if current != data['source_sha256']:
            raise ValueError('local adapters or UI sources differ from the measured version')
    return dict(counts)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('paths', nargs='+', type=Path)
    parser.add_argument('--sources', action='store_true', help='also require matching local sources')
    args = parser.parse_args()
    for path in args.paths:
        print(path, audit(json.loads(path.read_text()), args.sources))
