"""Real arguments of hooked functions, and ways to damage them.

Some kernels read tables that earlier code built. Random values never form such
tables, so those kernels would decline every call and their wide loops would go
untested. Here a private copy of the modules prints what each hooked function
receives while ordinary programs run on large, regular input. Every recorded
call is then replayed as it was and with a few fields changed."""
from array import array
import gzip
import random
import re
import zlib

from hostile import COPIES, WORD, enclosed, special

CODES = {"u8[]": "B", "string": "B", "Blob": "B", "u32[]": "I", "u64[]": "Q"}
LOADED = 99        # the mode that makes a generated program read an array from a file
KEEP = 5           # calls of one function kept from one run
OUTPUT = 5 << 20   # bytes of recorded arguments from one run

REGEX_LINES = """import regex
fn main() {
    data = readBlob(arg(1))?
    p = regex.compile(arg(2))?
    print(regex.countLines(p, data))
    spans = vector()
    print(regex.lines(p, data, mut spans))
}
"""
REGEX_MATCHES = """import regex
fn main() {
    data = readBlob(arg(1))?
    p = regex.compile(arg(2))?
    first = regex.find(p, data, 0)
    print(first.found)
    print(regex.count(p, data))
}
"""
PACK = """import flate
fn main() {
    data = readBlob(arg(1))?
    level = 0
    digits = arg(2)
    for c in digits { level = level * 10 + c - '0' }
    packed = flate.gzip(data, level)?
    print(packed.len)
}
"""
UNPACK = """import flate
fn main() {
    data = readBlob(arg(1))?
    plain = flate.gunzip(data, 1_000_000)?
    print(plain.len)
}
"""


def log_lines(rng, size, regular):
    """Text with an LF every 64 bytes, or lines of varied lengths."""
    out = bytearray()
    while len(out) < size:
        line = (f"{rng.randrange(1000)} worker={rng.randrange(64)} {rng.choice(('GET', 'POST', 'PUT'))} /api/items/"
                f"{rng.randrange(10 ** 6)} status={rng.choice((200, 200, 404, 503))} {'ab' * rng.randrange(1, 30)}")
        out += (line[:63].ljust(63) if regular else line).encode() + b"\n"
    return bytes(out[:size])


def workloads():
    """(module, functions it needs, program, its input, the other argument)"""
    rng = random.Random(7)
    even, uneven = (log_lines(rng, 70_000, r) for r in (True, False))
    for data, pattern in ((even, "status=5[0-9][0-9]"), (uneven, "status=5[0-9][0-9]"), (even, "^[0-9]+ worker=7 "),
                          (uneven, "P.*9 s"), (even, "[0-9]+"), (uneven, "worker=(1|22|63)")):
        yield "regex", ("regex.compile", "regex.lines"), REGEX_LINES, data, pattern
        yield "regex", ("regex.compile", "regex.count"), REGEX_MATCHES, data, pattern
    noise = rng.randbytes(9000)
    for data, level in ((uneven, 1), (even, 3), (uneven, 6), (even, 9)):
        yield "flate", ("flate.gzip",), PACK, data + noise + data[:30_000], str(level)
    fixed = zlib.compressobj(6, zlib.DEFLATED, 31, 9, zlib.Z_FIXED)
    for packed in (gzip.compress(uneven + noise, 6, mtime=0), gzip.compress(even, 1, mtime=0), fixed.compress(uneven) + fixed.flush()):
        yield "flate", ("flate.gunzip",), UNPACK, packed, ""


def recordable(plan):
    return bool(plan.params) and all(k in CODES or k in ("u64", "bool") for _, k, _ in plan.params)


def instrument(folder, library, plans):
    """Make the hooked function that the third argument of a program names print
    its arguments, in a private copy without kernels. One at a time, because
    some are called thousands of times more often than others."""
    for symbol, plan in plans.items():
        if symbol not in library.home or not recordable(plan):
            continue
        path, name = library.home[symbol]
        path = folder / "packages/vela/src/runtime" / path.name
        text = path.read_text()
        plain = re.sub(r"//[^\n]*", lambda m: " " * len(m[0]), text)
        params, after = enclosed(plain, re.search(rf"^fn {name}\(", plain, re.M).end())
        lines = [f'if arg(3) == "{symbol}" {{', f'print("record {symbol}")']
        for item in params:
            field, kind = (x.strip() for x in item.split(":", 1))
            field = field.removeprefix("mut ").strip()
            if kind in CODES:
                # Many numbers to a line, since every print is a system call.
                lines += [f"print({field}.len)", 'recordLine = ""', f"for recordAt in 0..{field}.len {{",
                          f'    recordLine = recordLine + text(u64({field}[recordAt])) + " "',
                          '    if recordAt % 64 == 63 {', '        print(recordLine)', '        recordLine = ""', "    }", "}",
                          "print(recordLine)"]
            elif kind == "bool":
                lines.append(f"if {field} {{ print(1) }} else {{ print(0) }}")
            else:
                lines.append(f"print({field})")
        lines += ['print("recorded")', "}"]
        at = plain.index("{", after) + 1
        path.write_text(text[:at] + "\n    " + "\n    ".join(lines) + "\n" + text[at:])


def parse(output, plans, rng):
    """{symbol: [fields]} with a few calls of each function. A field is an int or an array."""
    spans = {}
    for m in re.finditer(rb"^record (\S+)\n", output, re.M):
        spans.setdefault(m[1].decode(), []).append(m.end())
    found = {}
    for symbol, starts in spans.items():
        chosen = starts[:2] + rng.sample(starts[2:], min(KEEP - 2, len(starts) - 2)) if len(starts) > 2 else starts
        for start in chosen:
            end = output.find(b"recorded\n", start)
            if end < 0:
                continue  # cut off by the limit
            words, at, fields = list(map(int, output[start:end].split())), 0, []
            for _, kind, _ in plans[symbol].params:
                if kind in CODES:
                    fields.append(array(CODES[kind], words[at + 1:at + 1 + words[at]]))
                    at += words[at]
                else:
                    fields.append(words[at])
                at += 1
            found.setdefault(symbol, []).append(fields)
    return found


class Call(list):
    """Arguments for a generated program, with the files that hold its arrays.
    Only a strict call has to end the same in both builds."""
    files, strict = {}, True


def odd(rng, old, near, top):
    """A value that looks plausible but may not fit: around a length, a changed
    flag, an extreme."""
    pick = rng.random()
    if pick < .45:
        value = rng.choice(near) + rng.choice((-2, -1, 0, 0, 1, 2, 3, 8))
    elif pick < .6:
        value = old + rng.choice((-8, -1, 1, 2, 7, 64, 256))
    elif pick < .75:
        value = old ^ 1 << rng.randrange(top.bit_length())
    elif pick < .9:
        value = rng.randrange(20)
    else:
        value = rng.choice((0, top, top - 1, top >> 1, (top >> 1) + 1, rng.randrange(top + 1)))
    return value & top


def damage(rng, values, near, text):
    """A copy of an array with something wrong in it."""
    values, top, pick = values[:], (1 << 8 * values.itemsize) - 1, rng.random()
    near = near + [len(values)] * len(near)  # Entries often lead to others in the same table.
    if not values or pick < .15:
        size = len(values)
        cut = rng.choice((0, size - 1, size // 2, rng.randrange(size + 1), size + 1, size + 9))
        return values[:max(cut, 0)] + array(values.typecode, bytes(values.itemsize * max(0, cut - size)))
    if pick < .3 and not text:  # Every entry is the same small number.
        return array(values.typecode, [odd(rng, 0, near, top)]) * len(values)
    if pick < .4 and not text:  # A stretch of entries moves up by a little.
        start, step = rng.randrange(len(values)), rng.choice((1, 1, 2, 8))
        for i in range(start, min(len(values), start + rng.choice((1, 16, 300, 1 << 20)))):
            values[i] = values[i] + step & top
        return values
    used = [i for i, v in enumerate(values[:100_000]) if v] if rng.random() < .6 else []
    for _ in range(rng.choice((1, 1, 2, 5, 40, 400))):
        i = rng.choice(used) if used else rng.randrange(min(len(values), rng.choice((16, 1 << 40))))
        values[i] = 10 if text and rng.random() < .3 else odd(rng, values[i], near, top)
    return values


def settle(plan, rng, fields, before):
    """Undo damage to tables that the kernel has a copy of. Returns whether the
    call can be compared in full."""
    copies = special(COPIES, plan.symbol)
    if not copies:
        return True
    i = [item.split(":")[0].removeprefix("mut ").strip() for item in plan.items].index(copies[0])
    where = lambda name: plan.library.named[plan.module, name]  # noqa: E731
    if rng.random() < .2 or len(fields[i]) < len(before[i]):
        return fields[i] == before[i]
    fields[i] = fields[i][:]
    for first, end in copies[1]:
        fields[i][where(first):where(end)] = before[i][where(first):where(end)]
    for name in copies[2]:
        fields[i][where(name)] = 0
    return True


def replay(plan, rng):
    """One recorded call, as it was or with up to three damaged fields."""
    before = rng.choice(plan.recorded)
    fields = list(before)
    near = [len(f) for f in fields if isinstance(f, array)] + [f for f in fields if isinstance(f, int)]
    for _ in range(rng.choice((0, 1, 1, 1, 1, 2, 3))):
        tables = [i for i, (_, k, _) in enumerate(plan.params) if CODES.get(k) in ("I", "Q")]
        i = rng.choice(tables) if tables and rng.random() < .6 else rng.randrange(len(fields))
        kind = plan.params[i][1]
        if kind == "string":
            continue
        if kind in CODES:
            fields[i] = damage(rng, fields[i], near, CODES[kind] == "B")
        elif kind == "bool":
            fields[i] = 1 - fields[i]
        elif rng.random() < .7:
            fields[i] = odd(rng, fields[i], near, WORD - 1)
        else:
            fields[i] = rng.choice((0, WORD - 1, WORD - 16, 1 << 63, 1 << 61, 1 << 32, rng.randrange(WORD)))
    call = Call([str(rng.randrange(len(plan.forms)))])
    call.files, call.strict = {}, settle(plan, rng, fields, before)
    for field in fields:
        if isinstance(field, int):
            call += [str(field), "0", "0", "0", "0"]
        else:
            name = rng.randrange(1 << 48)
            call.files[name] = field.tobytes()
            call += [str(len(field)), str(LOADED), str(name), "0", str(len(field))]
    return call
