"""Interoperability and exact-buffer checks. No timing, no shared binaries."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'bench/upstream/full'))
import build
import blake3_build

build.setup()
meta = json.loads(build.read('cargo', 'metadata', '--locked', '--offline',
                             '--format-version', '1', '--manifest-path', build.MANIFEST))
crate = next(p for p in meta['packages'] if p['name'] == 'blake3')
stock = Path(crate['manifest_path']).parent / 'c'
flags = ['-O2', '-g', '-mcpu=native', '-fsanitize=address,undefined',
         '-fno-sanitize-recover=all', '-fno-omit-frame-pointer']
src = Path(__file__).with_name('provider_check.c').resolve()


def check(folder, root, name):
    binary = folder / name
    files = [root / f'blake3{s}.c' for s in ('', '_dispatch', '_portable', '_neon')]
    subprocess.run(['clang', *flags, '-I', root, src, *files, '-o', binary],
                   cwd=folder, check=True)
    data = subprocess.check_output([binary], cwd=folder)
    if len(data) != 859 * 3 * 2 * 131:
        raise ValueError(f'{name} produced {len(data)} bytes')
    return data


with tempfile.TemporaryDirectory() as name:
    folder = Path(name)
    candidate, label = blake3_build.prepare(crate, folder)
    if label != blake3_build.LABEL or candidate.resolve() == stock.resolve():
        raise ValueError(f'tuned provider unavailable: {label}')
    if (candidate / 'blake3.h').read_bytes() != (stock / 'blake3.h').read_bytes():
        raise ValueError('public header differs')
    expected = check(folder, stock, 'stock-check')
    observed = check(folder, candidate, 'candidate-check')
    if observed != expected:
        first = next(i for i, (x, y) in enumerate(zip(expected, observed)) if x != y)
        raise ValueError(f'provider mismatch in input {first // 786} at record byte {first % 786}')
    print(f'{label}: ASan + UBSan passed, 2 known vectors, 859 input cases, '
          '5154 identical stock/candidate 131-byte outputs in 3 modes including split updates')
