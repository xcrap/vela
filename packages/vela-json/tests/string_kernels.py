"""Apple Silicon string kernels and their portable bodies against independent references."""
import json
from pathlib import Path
import platform
import random
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase

KERNELS = ROOT / "packages/vela-json/src/arm64/string.s"
APPLE = sys.platform == "darwin" and platform.machine() == "arm64"


def apple(source):
    """Rewrite the few ELF spellings that tools/darwin/assembly.vel translates."""
    source = re.sub(r"(?m)^(\s*adrp\s+\w+,\s*)([.\w]+)", r"\1\2@PAGE", source)
    source = re.sub(r":lo12:([.\w]+)", r"\1@PAGEOFF", source)
    return source.replace(".section .rodata", ".section __TEXT,__const")


# One mistake for every path of the decoder that works on whole windows.
PLANTED = {
    "text margin": ("sub x11, x7, #128", "sub x11, x7, #120"),
    "buffer margin": ("sub x10, x10, #128", "sub x10, x10, #56"),
    "flags past the range": ("bic x9, x10, x13", "mov x9, x10"),
    "escape across windows": ("lsr x10, x10, x13", "nop"),
    "flags past the range after one": ("bic x10, x10, x13", "nop"),
    "range that ends in an escape": ("cmp x5, x12\n    b.hi .Njson_string_unescape_other", "cmp x5, x12"),
    "room left in the buffer": ("add x9, x3, x9\n    b .Njson_string_unescape_start",
                                "add x9, x8, x9\n    b .Njson_string_unescape_start"),
    "escaped backslash": ("lsl x9, x9, #2\n", "lsl x9, x9, #1\n"),
    "four units at most": ("orr x13, x13, #0x20000000000", "orr x13, x13, #0x8000000000"),
    "two or three bytes": ("movi v4.4s, #8, lsl #8", "movi v4.4s, #4, lsl #8"),
    "letter after f": ("cmhi v7.16b, v30.16b, v5.16b", "cmhs v7.16b, v30.16b, v5.16b"),
    "units before a pair": ("sub x13, x15, #2", "sub x13, x15, #1"),
    "second half of a pair": ("lsl x9, x9, #10", "lsl x9, x9, #4"),
}


class StringKernels(NativeCase):
    def link(self, source, name="kernels"):
        """Link the kernels with the references. Return the program and the hooked functions."""
        names = re.findall(r"(?m)^// hook user_9600_json_(\w+) ", source)
        for hooked in names:
            source += f"\n.globl _k_{hooked}\n_k_{hooked}:\n    b .Njson_{hooked}\n"
            source += f".Njson_{hooked}_body:\n    b _body_{hooked}\n"
        listing = self.base / f"{name}.s"
        listing.write_text(source)
        program = self.base / name
        self.run_cmd("clang", "-O2", "-Wall", "-Werror", Path(__file__).with_suffix(".c"), listing,
                     "-o", program)
        return program, names

    @unittest.skipUnless(APPLE, "Apple Silicon kernels")
    def test_planted_mistakes(self):
        """The references notice a mistake in every path of the fast decoder."""
        source = apple(KERNELS.read_text())
        for number, (name, (right, wrong)) in enumerate(PLANTED.items()):
            with self.subTest(name):
                self.assertEqual(source.count(right), 1)
                program, _ = self.link(source.replace(right, wrong), f"planted{number}")
                # Only the decoder runs, which takes a few seconds without a mistake.
                done = subprocess.run([program, "unescape"], capture_output=True, text=True, timeout=300)
                self.assertNotEqual(done.returncode, 0)
                self.assertNotIn("ok", done.stdout)

    @unittest.skipUnless(APPLE, "Apple Silicon kernels")
    def test_kernels_against_scalar_references(self):
        program, names = self.link(apple(KERNELS.read_text()))
        code = self.run_cmd("objdump", "-d", "--no-show-raw-insn", program).stdout
        # Skip the C code. It may name the kernels' tables in its comments.
        code = code[code.index(f"<.Njson_{names[0]}>:"):code.index(f"<_k_{names[0]}>:")]
        for name in names:
            self.assertIn(f"<.Njson_{name}>:", code)
        # Registers that belong to the caller, including the platform's x18.
        for register in (r"[xw](1[89]|2\d|30)", r"[vqdshb]([89]|1[0-5])", "sp"):
            self.assertIsNone(re.search(rf"\b{register}\b", code), register)
        self.assertEqual(subprocess.run([program], capture_output=True, text=True, timeout=300).stdout, "ok\n")

    def test_tokens_against_python(self):
        """One line per token. Read each alone and in place, before the other lines."""
        exe = self.build("""
import json
import scan
fn fold(s: string) -> u64 {
    h = 14695981039346656037
    for byte in s { h = (h ^ byte) * 1099511628211 }
    return h
}
fn main() {
    doc = readFile(arg(1))?
    data = scan.asBytes(doc)?
    start = 1
    while start < doc.len {
        end = start
        while doc[end] != '\\n' { end = end + 1 }
        line = slice(doc, start, end)?
        token = json.portableQuoted(doc, start)
        alone = json.portableQuoted(line, 0)
        stop = json.portableStringStop(data, start + 1)
        text1 = json.stringAt(doc, start)
        text2 = json.portableUnquote(line)
        same = json.stringEnd(doc, start) == token.end && json.stringEnd(line, 0) == alone.end
        if token.end != 0 { same = same && token.end - start == alone.end && token.size == alone.size }
        else { same = same && token.size == 0 && alone.end == 0 && alone.size == 0 }
        if !same { fail("different answers for " + line) }
        shown = text(alone.end) + " " + text(alone.size) + " " + text(stop - start)
        if text1.ok { shown = shown + " " + text(fold(text1.value)) }
        if text2.ok { shown = shown + " " + text(text2.value.len) + " " + text(fold(text2.value)) }
        print(shown)
        start = end + 1
    }
}
""")
        rng = random.Random(2027)
        escapes = [r"\"", "\\\\", r"\/", r"\b", r"\f", r"\n", r"\r", r"\t", r"\u0001", r"\u00E9", r"\u4eac",
                   r"\ud83c\uDF0a", r"\uDBFF\uDFFF", r"\uD800\uDC00"]
        pieces = ["a", "key ", "é", "京", "🌊", "/", "0123456789abcdef", "u", "x" * 40]

        def body(count, escaped):
            return "".join(rng.choice(escapes if rng.random() < escaped else pieces) for _ in range(count))

        lines = ['"%su%04x%s"' % (body(rng.randrange(4), 0.2) + "\\", cp, body(rng.randrange(3), 0.2))
                 for cp in range(65536)]
        for high in (0xD7FF, 0xD800, 0xDBFF, 0xDC00, 0xDFFF, 0xE000):
            for low in (0, 0x41, 0xDBFF, 0xDC00, 0xDFFF, 0xE000):
                lines += [f'"{"z" * n}\\u{high:04x}\\u{low:04X}"' for n in range(70)]
        for n in range(81):
            for special in [*escapes, *map(chr, range(1, 32)), '"', "\\", r"\x", r"\u12", r"\U0041", "\x7f"]:
                if special != "\n":
                    lines.append('"' + "s" * n + special + "t" * rng.choice((0, 3, 70)) + '"')
        for _ in range(20000):
            line = list('"' + body(rng.randrange(1, 40), rng.choice((0.05, 0.3, 0.9))) + '"')
            for _ in range(rng.randrange(3)):
                line[rng.randrange(len(line))] = rng.choice(["", "\\", '"', "u", "0", "\x1f", "é"])
            lines.append("".join(line))
        path = self.base / "tokens"
        path.write_text("\n" + "\n".join(lines) + "\n")
        got = subprocess.run([exe, path], capture_output=True, text=True, timeout=100)
        self.assertEqual((got.returncode, got.stderr), (0, ""))
        got = got.stdout.splitlines()
        self.assertEqual(len(got), len(lines))

        def fold(data):
            h = 14695981039346656037
            for byte in data:
                h = (h ^ byte) * 1099511628211 % 2**64
            return h

        decoder = json.JSONDecoder()
        whole = 0
        for line, shown in zip(lines, got, strict=True):
            raw = line.encode()
            stop = next((i for i, c in enumerate(raw[1:] + b"\n", 1) if c < 32 or c in b'"\\'), 0)
            try:
                value, end = decoder.raw_decode(line) if line[:1] == '"' else (None, 0)
                value = value.encode() if end else b""
                valid = end != 0 and 0 not in value
            except (json.JSONDecodeError, UnicodeEncodeError):
                valid = False
            if not valid:
                self.assertEqual(shown, f"0 0 {stop}", line)
                continue
            # json.stringAt accepts text after the token, json.portableUnquote does not.
            end = len(line[:end].encode())
            expected = f"{end} {len(value)} {stop} {fold(value)}"
            if end == len(raw):
                whole += 1
                expected += f" {len(value)} {fold(value)}"
            self.assertEqual(shown, expected, line)
        self.assertGreater(whole, 70000)

    def test_invalid_calls_trap(self):
        """Programs can call the decoder directly. Bad arguments fail like any index."""
        exe = self.build("""
import json
import scan
fn number(s: string) -> u64 {
    sign = s[0] == '-'
    start = 0
    if sign { start = 1 }
    n = scan.integer(s, start)
    if sign { return 0 - u64(n.value) }
    return u64(n.value)
}
fn main() {
    out = heap(number(arg(5)))
    for i in 0..out.len { out[i] = 0 }
    print(json.portableUnescape(arg(1), number(arg(2)), number(arg(3)), mut out, number(arg(4))))
    total = 0
    for byte in out { total = total * 31 + byte }
    print(total)
}
""")
        doc = "x" * 90 + "\\n" + "y" * 90 + "\\u00e9" + "z" * 90
        want = doc.replace("\\n", "\n").replace("\\u00e9", "\u00e9").encode()
        total = 0
        for byte in want:
            total = (total * 31 + byte) % 2**64
        n = len(doc)

        def call(*args):
            p = subprocess.run([exe, *map(str, args)], capture_output=True, text=True, timeout=30)
            return p.stdout if p.returncode == 0 else p.stderr

        self.assertEqual(call(doc, 0, n, 0, len(want)), f"{len(want)}\n{total}\n")
        # An empty or reversed range reads and writes nothing.
        for start, end, at in ((5, 5, 7), (9, 4, 7), (-1, 3, 7), (n + 50, n, 7), (-1, -2, 0)):
            self.assertEqual(call(doc, start, end, at, 64), f"{at}\n0\n")
        cases = [(doc, 0, n, 0, room) for room in (0, 1, 15, 16, 63, 64, 80, 90, 91, 200, len(want) - 1)]
        cases += [(doc, 0, n, at, len(want)) for at in (1, len(want), len(want) + 1, 2**62, -1, -80)]
        cases += [(doc, start, end, 0, 999) for start, end in ((0, n + 1), (n - 1, n + 1), (0, -1), (n, -1), (n + 1, n + 9))]
        cases += [("a" * size + "\\", 0, size + 1, 0, 999) for size in (0, 3, 15, 16, 70, 200)]
        for case in cases:
            self.assertRegex(call(*case), r"^index \d+, length \d+\n$", case)
        # Validation rejects these. The decoder itself stays inside the text
        # and writes some character of four bytes.
        for tail in ("\\u", "\\u1", "\\u12", "\\u123", "\\uD83C", "\\uD83C\\u", "\\ud83c\\uDF0"):
            for size in (0, 3, 15, 16, 70, 200):
                result = call("a" * size + tail, 0, size + len(tail), 0, size + 4).split()
                self.assertEqual(result[0], str(size + 4), (tail, size))


if __name__ == "__main__":
    unittest.main(verbosity=2)
