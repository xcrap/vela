"""Package a trusted Vela x86-64 static PIE for a native Linux link.

The ELF linker in Vela emits all program code. Keep its three segments at
their original relative addresses, with distinct RX, R and RW mappings.
The accompanying GNU ld script is required when linking the object.
"""
import argparse
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile


def image(data):
    """Read only the fixed ELF64 layout emitted by native/elf.vel."""
    if data[:7] != b"\x7fELF\x02\x01\x01" or data[16:20] != b"\x03\x00\x3e\x00":
        raise ValueError("expected a Vela Linux x86-64 image")
    table, = struct.unpack_from("<Q", data, 40)
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, table + n * 64) for n in range(6)]
    _, code, const, bss, symbols, strings = sections
    if [(s[1], s[2]) for s in sections[1:]] != [(1, 6), (1, 2), (8, 3), (2, 0), (3, 0)]:
        raise ValueError("unexpected sections in Vela image")
    if (code[3] != 320 or code[3] + code[5] > const[3] or
            const[3] + const[5] > bss[3] or bss[3] + 8 != table or
            bss[5] < 65536 or bss[3] + bss[5] >= 1 << 31 or
            any(s[3] != s[4] for s in (code, const, bss)) or
            const[3] % 65536 or bss[3] % 65536 or symbols[9] != 24 or
            strings[4] + strings[5] > len(data)):
        raise ValueError("inconsistent Vela image layout")
    names = {}
    pool = data[strings[4]:strings[4] + strings[5]]
    for at in range(symbols[4] + 24, symbols[4] + symbols[5], 24):
        index, area, value = struct.unpack_from("<I2xHQ", data, at)
        name = pool[index:pool.index(0, index)].decode("ascii")
        if area not in (1, 2, 3) or name in names:
            raise ValueError("invalid Vela symbol")
        section = sections[area]
        if not section[3] <= value <= section[3] + section[5]:
            raise ValueError("Vela symbol outside its section")
        names[name] = value
    return code, const, bss, names


def script(const, bss):
    # Input section types set segment permissions. The relative addresses
    # preserve all RIP-relative materializations and the callback table.
    return f"""SECTIONS {{
  .vela_code ALIGN(65536) : {{ KEEP(*(.vela_code)) }}
  .vela_const (ADDR(.vela_code) + {const[3]}) : {{ KEEP(*(.vela_const)) }}
  .vela_data (ADDR(.vela_code) + {bss[3]}) (NOLOAD) : {{ KEEP(*(.vela_data)) }}
}}
INSERT AFTER .bss;
"""


def chunks(data, code, const, bss, names):
    yield '.section .vela_code,"ax",@progbits'
    yield '.Limage:'
    yield '.zero 320'
    pos = 320
    for name in sorted(names, key=names.get):
        if not name.startswith(("vx_native_", "vx_sql_")):
            continue
        dest = names[name]
        # A self-branch is the one permitted fixup in a trusted link.
        if (not pos <= dest <= 320 + code[5] - 5 or
                data[dest:dest+5] != b'\xe9\xfb\xff\xff\xff'):
            raise ValueError("invalid Vela native import " + name)
        if pos != dest:
            yield f'.incbin "image", {pos}, {dest-pos}'
        yield f'jmp .Limport{dest}'
        pos = dest + 5
    if pos < 320 + code[5]:
        yield f'.incbin "image", {pos}, {320 + code[5] - pos}'
    yield '.section .vela_const,"a",@progbits'
    yield f'.incbin "image", {const[3]}, {const[5]}'
    yield '.section .vela_data,"aw",@nobits'
    yield f'.zero {bss[5]-65536}'
    yield '.Lbank:'
    yield '.zero 65536'
    yield '.section .note.GNU-stack,"",@progbits'


def exports(names, main, functions, library):
    # C and Vela share one thread but use distinct stacks. Do not retain
    # borrowed host data across a return. Each process owns one runtime.
    yield f'.set vx_args, .Limage + {names[".Kargs"]}'
    yield f'.set vx_copy, .Limage + {names[".Kstring"]}'
    yield '.text'
    for action in ('spill', 'fill'):
        # Older images already keep all words in the bank.
        offset = names.get('.Kx86' + action)
        if offset is None:
            yield f'vx_{action}:\nret'
        else:
            yield f'.set vx_{action}, .Limage + {offset}'
    if library:
        yield '.set VELA_LIBRARY, 1'
    yield Path(__file__).with_suffix('.s').read_text()
    if main:
        yield '.globl main\n.type main,@function\nmain:'
        yield 'lea 1f(%rip), %rax\njmp .Lenter\n1:'
        yield 'call .Larguments\ncall vx_fill'
        yield 'lea .Lcleanup(%rip), %rax\nmov %rax, 240(%r15)'
        yield f'jmp .Limage + {names["vc_main"]}'
        yield '.Lcleanup:\nlea .Ldone(%rip), %rax\nmov %rax, 240(%r15)'
        yield f'jmp .Limage + {names["vc_socket_cleanup"]}'
        yield '.Ldone:\ncall vx_spill\nmovq $0, (%r15)\njmp .Lleave_bank'
    for signature in functions:
        match = re.fullmatch(r'([A-Za-z_][A-Za-z_0-9]*):(u{0,6}|cu{1,6}|w)', signature)
        if not match:
            raise ValueError("invalid native export " + signature)
        name, args = match.groups()
        yield f'.globl vx_user.{name}\n.type vx_user.{name},@function\nvx_user.{name}:'
        yield 'lea 1f(%rip), %rax\njmp .Lenter\n1:'
        target = "user_9600_" + name
        if args.startswith('c'):
            target = "vx_export_" + name
            args = args[1:]
        if args == 'w':
            # Borrowed vectors carry a length prefix in the Vela ABI.
            # The caller supplies and retains the complete allocation.
            yield 'cmp %rsi, -8(%rdi)\njne .Linvalid'
        for i, register in enumerate(REGS[:len(args)]):
            yield f'mov %{register}, {8*i}(%r15)'
        yield 'call vx_fill'
        yield f'jmp .Limage + {names[target]}'


REGS = ('rdi', 'rsi', 'rdx', 'rcx', 'r8', 'r9')


def imports(names):
    for name, pos in names.items():
        if not name.startswith(("vx_native_", "vx_sql_")):
            continue
        sql = re.fullmatch(r'vx_sql_([0-3])_([2-6])', name)
        native = re.fullmatch(r'vx_native_([vusbrc])([usbBwWS]{0,12})_([A-Za-z_][A-Za-z_0-9]*)', name)
        if sql:
            result, args, symbol = 'r', 's' * int(sql[2]), name[3:]
        elif native:
            result, args, symbol = native.groups()
        else:
            raise ValueError("unsupported native signature " + name)
        yield f'.Limport{pos}:\ncall vx_spill'
        # An exclusive Socket (S) is one opaque slot pointer. Only buffers
        # expand to a (pointer, length) pair across the SysV boundary.
        words = []
        for i, typ in enumerate(args):
            words.append((i, False))
            if typ in "bwBW":
                words.append((i, True))
        extra = (max(0, len(words)-6) * 8 + 15) & ~15
        if extra:
            yield f'sub ${extra}, %rsp'
        for j, (i, length) in enumerate(words):
            reg = REGS[j] if j < 6 else 'rax'
            yield f'mov {8*i}(%r15), %{reg}'
            if length:
                yield f'mov -8(%{reg}), %{reg}'
            if j >= 6:
                yield f'mov %rax, {8*(j-6)}(%rsp)'
        yield f'call vx_ext_{symbol}@PLT'
        if extra:
            yield f'add ${extra}, %rsp'
        if result == 'v':
            yield 'call vx_fill\njmp *240(%r15)'
        elif result == 'u':
            yield 'mov %rax, (%r15)\ncall vx_fill\njmp *240(%r15)'
        else:
            yield from owned(result, pos)


def owned(result, pos):
    # C returns two integer-class words in RAX and RDX. Copy the retained
    # value or error into the Vela arena before releasing C ownership.
    yield 'sub $32, %rsp\nmov %rax, (%rsp)\nmov %rdx, 8(%rsp)'
    yield 'mov 240(%r15), %r11\nmov %r11, 16(%rsp)'
    if result in 'rc':
        yield f'test %rdx, %rdx\njz .Lsuccess{pos}'
        yield f'cmpq $0, -8(%rdx)\nje .Lsuccess{pos}'
        yield 'mov %rdx, %rax'
        yield 'call .Lcopy_string'
        yield 'mov (%r15), %rax\nmov %rax, 8(%r15)\nmovq $0, (%r15)'
        yield f'jmp .Lrelease{pos}\n.Lsuccess{pos}:'
    if result == 'b':
        yield 'test %rax, %rax\njz .Linvalid\ntest %rdx, %rdx\njs .Linvalid'
        yield 'call .Lcopy_bytes'
    elif result == 'c':
        yield 'mov %rax, (%r15)'
    else:
        yield 'call .Lcopy_string'
    yield 'movq $0, 8(%r15)'
    yield f'.Lrelease{pos}:'
    if result == 'b':
        yield 'mov (%rsp), %rdi\ncall free@PLT'
    else:
        for index in ([0, 8] if result == 'r' else [8] if result == 'c' else [0]):
            yield f'mov {index}(%rsp), %rdi\ntest %rdi, %rdi\njz 1f\ncall vx_release@PLT\n1:'
    yield 'call vx_fill\nmov 16(%rsp), %r11\nadd $32, %rsp\njmp *%r11'


def build(source, obj, *, main=False, functions=(), library=False):
    data = source.read_bytes()
    code, const, bss, names = image(data)
    asm = [*chunks(data, code, const, bss, names), *exports(names, main, functions, library), *imports(names)]
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        (folder / 'image').write_bytes(data)
        (folder / 'bridge.s').write_text('\n'.join(asm)+'\n')
        subprocess.run(['as', '--64', 'bridge.s', '-o', 'bridge.o'], cwd=folder, check=True)
        obj.write_bytes((folder / 'bridge.o').read_bytes())
        Path(str(obj) + '.ld').write_text(script(const, bss))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("object", type=Path)
    parser.add_argument("--library", action="store_true")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--main", action="store_true")
    mode.add_argument("--export", action="append", default=[], metavar="NAME:ARGS")
    args = parser.parse_args()
    try:
        build(args.image, args.object, main=args.main, functions=args.export, library=args.library)
    except (OSError, KeyError, ValueError, struct.error, subprocess.CalledProcessError) as error:
        sys.exit(f"vela: native bridge: {error}")
