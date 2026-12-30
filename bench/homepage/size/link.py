"""Link a checked scalar Vela module and a Wasm provider using Binaryen 132."""
from pathlib import Path
import os
import re
import subprocess
import sys


def command(*args):
    subprocess.run(args, check=True)


def bindings(wat):
    # The Vela compiler emits no linear memory. Bind the three hooks
    # by exported name and verify their complete generated signatures.
    exports = dict(re.findall(r'^ \(export "(\w+)" \(func (\$\d+)\)\)$', wat, re.M))
    wat = re.sub(r'^ \(export "(?!runVela"|foldMatch")\w+" \(func \$\d+\)\)\n', '', wat, flags=re.M)
    for name in ('octet', 'wordAt', 'provider'):
        fn = exports[name]
        signature = ''.join(f' (param ${i} i64)' for i in range(4 if name == 'provider' else 1))
        head = f' (func {fn}{signature} (result i64)'
        marker = head + '\n  (return\n   (local.get $0)\n  )\n  (unreachable)\n )\n'
        if wat.count(marker) != 1:
            raise ValueError(f'Unexpected signature or definition for {name}')
        replacement = ''
        if name != 'provider':
            op = 'i64.load8_u' if name == 'octet' else 'i64.load'
            replacement = head + '\n  (' + op + ' (i32.wrap_i64 (local.get $0)))\n )\n'
        wat = wat.replace(marker, replacement)
    imports = (' (import "adapter" "memory" (memory 1))\n'
               f' (import "adapter" "provider" (func {exports["provider"]} '
               '(param i64 i64 i64 i64) (result i64)))\n')
    pos = wat.index(' (export ')
    return wat[:pos] + imports + wat[pos:]


def build(root):
    tool = Path(os.environ['BINARYEN_BIN'])
    out = root / 'out'
    command(tool / 'wasm-dis', root / 'scalar.wasm', '-o', root / 'scalar.wat')
    (root / 'bound.wat').write_text(bindings((root / 'scalar.wat').read_text()))
    command(tool / 'wasm-as', root / 'bound.wat', '-o', root / 'bound.wasm', '--all-features')
    for profile in ('speed', 'size'):
        # Keep all imports internal. Hide the bridge functions so JS can
        # only call the same six workload entries and allocator as Rust.
        command(tool / 'wasm-merge', out / f'host-{profile}.wasm', 'adapter',
                root / 'bound.wasm', 'kernels', '--all-features', '-o', root / 'joined.wasm')
        command('node', Path(__file__).with_name('exports.mjs'), root / 'joined.wasm',
                out / f'vela-{profile}.wasm')
    for name in ('blood', 'rust', 'vela'):
        command(tool / 'wasm-opt', '-Oz', '--enable-simd', '--enable-bulk-memory',
                '--enable-nontrapping-float-to-int', '--enable-sign-ext',
                '--enable-mutable-globals', '--enable-multivalue', '--enable-reference-types',
                out / f'{name}-size.wasm', '-o', out / f'{name}-oz.wasm')


if __name__ == '__main__':
    build(Path(sys.argv[1]).resolve())
