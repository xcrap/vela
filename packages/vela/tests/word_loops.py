"""Differential checks for numeric row addressing and pairwise word loops."""
import ctypes as c
import math
from pathlib import Path
import random
import struct
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


def bits(value):
    return struct.unpack("Q", struct.pack("d", value))[0]


class WordLoops(NativeCase):
    def setUp(self):
        super().setUp()
        self.source = self.base / "test.vel"

    def test_ephemeral_bitset_reductions(self):
        # Both inputs may be unaligned, overlap one another or have
        # different lengths. Seed the reduction close to unsigned wrap.
        program = ""
        for name, op in (("both", "&"), ("either", "|"), ("different", "^")):
            program += f"""
                fn {name}(a: u64[], b: u64[], n: u64) -> u64 {{
                    tmp = array(n)
                    for i in 0..n {{ tmp[i] = a[i] {op} b[i] }}
                    bits = 0xffffffffffffffff
                    for x in tmp {{ bits = bits + popcount(x) }}
                    return bits
                }}
            """
        program += """
            fn observable(a: u64[], b: u64[], n: u64) -> u64 {
                tmp = array(n)
                for i in 0..n { tmp[i] = a[i] & b[i] }
                bits = 0
                for x in tmp { bits = bits + popcount(x) }
                return bits + tmp[0]
            }
        """
        self.source.write_text(program)
        asm, libpath = self.base / "sets.s", self.base / "sets.dylib"
        self.run_cmd(VELA, "asm", self.source, "-o", asm)
        code = asm.read_text()
        for op in ("and", "or", "xor"):
            self.assertEqual(code.count("bl _vx_bits_" + op), 1)
        self.run_cmd("/usr/bin/clang", "-dynamiclib", asm, "-o", libpath)
        lib = c.CDLL(str(libpath))
        rng = random.Random(773)
        word = c.c_uint64
        mask = (1 << 64) - 1
        for n in (0, 1, 7, 8, 9, 32759, 32760, 32761, 65536):
            raw = b"\xff" * (8*n+6) if n==65536 else rng.randbytes(8*n+6)
            block = c.create_string_buffer(raw)
            a, b = c.addressof(block) + 1, c.addressof(block) + 5
            left = int.from_bytes(raw[1:1+8*n], "little")
            right = int.from_bytes(raw[5:5+8*n], "little")
            for name, val in (("both", left & right), ("either", left | right),
                              ("different", left ^ right), ("observable", left & right)):
                if not n and name == "observable":
                    continue
                count = getattr(lib, name)
                count.argtypes = [c.c_void_p, word, c.c_void_p, word, word]
                count.restype = word
                seed = val & mask if name == "observable" else mask
                self.assertEqual(count(a, n, b, n, n), (seed + bin(val).count("1")) & mask)
        # A short source must follow the checked path and report its trap.
        exe = self.build(program + """
            fn main() {
                a = array(5)
                b = array(4)
                print(both(a, b, a.len))
            }
        """)
        self.assertIn("out of bounds", self.run_cmd(exe, status=70).stderr)

    def test_shifted_alu(self):
        exe = self.build("""
            fn combine(a: u64, b: u64) {
                print(a ^ (a >> 27))
                print((b << 7) + a)
                print(a - (b >> 3))
                print((a >> 3) - b)
                print(a | (b << 64))
                print(i64(b) & (i64(a) >> 3))
                shifted = a >> 11
                print(shifted + b)
                print(shifted)
            }
            fn main() { combine(0xf23456789abcdef0, 12345) }
        """)
        a, b = 0xf23456789abcdef0, 12345
        expected = [a ^ (a >> 27), (b << 7) + a, a - (b >> 3), (a >> 3) - b,
                    a | b, b & ((a - 2**64) >> 3), (a >> 11) + b, a >> 11]
        self.assertEqual(list(map(int, self.run_cmd(exe).stdout.split())), expected)
        asm = self.run_cmd(VELA, "asm", self.base / "example.vel").stdout
        self.assertRegex(asm, r"eor x\d+, x\d+, x\d+, lsr #27")

    def test_packed_fields_and_scaled_offsets(self):
        exe = self.build("""
            fn fields(a: u64, b: u64) {
                print((a >> 8) & 0xfffffff)
                print(0xff & (a >> 124))
                print((a >> 64) & 0x7ff)
                print((a >> 8) & 0x505)
                print((i64(a) >> 60) & 255)
                print(2 * a + 1)
                print(a * 8 + b)
                print(b + a * 16)
                print(a * 0x8000000000000000 + 4095)
                print(a * 4 + 0x10000000001)
            }
            fn main() { fields(0xf23456789abcdef1, 12345) }
        """)
        a, b = 0xf23456789abcdef1, 12345
        expected = [(a >> 8) & 0xfffffff, a >> 60, a & 0x7ff, (a >> 8) & 0x505,
                    ((a - 2**64) >> 60) & 255, 2*a + 1, a*8 + b, b + a*16,
                    a * 2**63 + 4095, a * 4 + 0x10000000001]
        self.assertEqual(list(map(int, self.run_cmd(exe).stdout.split())),
                         [x % 2**64 for x in expected])
        asm = self.run_cmd(VELA, "asm", self.base / "example.vel").stdout
        self.assertRegex(asm, r"ubfx x\d+, x\d+, #8, #28")
        self.assertRegex(asm, r"add x\d+, x\d+, x\d+, lsl #3")

    def test_small_loops_in_large_module(self):
        # The whole module has over 4096 IR operations, yet its conditional
        # branches fit comfortably within the ARM64 signed displacement.
        program = "fn readAt(words: u64[], n: u64) -> u64 { return words[n] }\n"
        for number in range(5):
            program += f"fn f{number}(seed: u64) -> u64 {{\nx = seed\n" + "x = x + 1\n" * 900 + "return x\n}\n"
        self.source.write_text(program)
        asm = self.run_cmd(VELA, "asm", self.source).stdout
        self.assertIn("b.hs Ltrap", asm.split("_readAt:", 1)[1].split("    ret", 1)[0])

    def test_numeric_rows_and_zip(self):
        symbols = {"intersection": "&", "union": "|", "toggle": "^", "sum": "+", "diff": "-"}
        source = """
            fn rows(mut words: u64[], start: u64, stop: u64) {
                for i in start..stop {
                    j = i * 4
                    x = words[j] + words[j + 2]
                    y = words[j + 1] + words[j + 3]
                    if i64(x) < 0 { x = 0 - x }
                    words[j] = x
                    words[j + 1] = y
                }
            }
            fn scale(mut words: u64[], start: u64) {
                for i in start..5 {
                    j = i * 3
                    x = fromBits(words[j])
                    y = fromBits(words[j + 1])
                    z = fromBits(words[j + 2])
                    words[j] = floatBits((x * y) + z)
                }
            }
            fn rem(a: u64) -> u64 { return a % 2001 }
            fn mask(a: u64) -> u64 { return a % 1048576 }
        """
        for name, op in symbols.items():
            source += f"""
                fn zip_{name}(mut out: u64[], a: u64[], b: u64[], n: u64) {{
                    for i in 0..n {{ out[i] = a[i] {op} b[i] }}
                }}
            """
        self.source.write_text(source)
        asm, path = self.base / "words.s", self.base / "words.dylib"
        subprocess.run([VELA, "asm", self.source, "-o", asm], check=True)
        text = asm.read_text()
        self.assertIn("bl _vx_words_and", text)
        self.assertIn("subs x", text.split("_rows:", 1)[1].split("    ret", 1)[0])
        self.assertNotIn("udiv", text.split("_rem:", 1)[1].split("_zip_intersection:", 1)[0])
        subprocess.run(["/usr/bin/clang", "-dynamiclib", asm, "-o", path], check=True)
        lib = c.CDLL(str(path))
        word, ptr = c.c_uint64, c.c_void_p
        lib.rows.argtypes = [ptr, word, word, word]
        lib.scale.argtypes = [ptr, word, word]
        lib.rows.restype = lib.scale.restype = None
        lib.rem.argtypes = lib.mask.argtypes = [word]
        lib.rem.restype = lib.mask.restype = word
        rng = random.Random(2377)
        mask = 2**64 - 1
        for n in (0, 1, 2, 3, 7, 16, 33, 257, 8193):
            xs = [rng.getrandbits(64) for _ in range(n + 4)]
            for x in [*xs, 0, 2001, mask]:
                self.assertEqual(lib.rem(x), x % 2001)
                self.assertEqual(lib.mask(x), x % 1048576)
            for name in symbols:
                f = getattr(lib, "zip_" + name)
                f.argtypes = [ptr, word, ptr, word, ptr, word, word]
                f.restype = None
                # Native callers can pass overlapping, unaligned ranges.
                for dst in (0, 1, 3):
                    expected = xs.copy()
                    for i in range(n):
                        x, y = expected[i + 1], expected[i + 2]
                        expected[i + dst] = {"intersection": x & y, "union": x | y, "toggle": x ^ y,
                                             "sum": x + y, "diff": x - y}[name] & mask
                    data = c.create_string_buffer(b"_" + struct.pack(f"{len(xs)}Q", *xs))
                    def at(index):
                        return c.byref(data, 1 + index * 8)
                    f(at(dst), n, at(1), n, at(2), n, n)
                    self.assertEqual(struct.unpack_from(f"{len(xs)}Q", data, 1), tuple(expected))
            for start in (0, 1, n // 4, mask):
                expected = xs.copy()
                for i in range(start, n // 4):
                    j = 4 * i
                    expected[j] = abs(c.c_int64(xs[j] + xs[j+2]).value)
                    expected[j+1] = (xs[j+1] + xs[j+3]) & mask
                data = (word * len(xs))(*xs)
                lib.rows(data, n, start, n // 4)
                self.assertEqual(list(data), expected)
        # Exact results differ from fused multiply-add. Preserve signed zero and NaN.
        values = [0.0, -0.0, 1.0, 1.0 + 2**-27, 1.0 - 2**-27, -1.0,
                  -0.0, 1.0, -0.0, math.nan, 1.0, 1.0, 3.5, 2.0, 1.0]
        data = (word * len(values))(*map(bits, values))
        lib.scale(data, len(values), 1)
        for j in range(3, len(values), 3):
            values[j] = values[j] * values[j+1] + values[j+2]
        self.assertEqual(list(data), list(map(bits, values)))

    def test_packed_rows(self):
        # Both alignment and row count vary. The second update under a
        # shared predicate must test the original sign, even after abs.
        self.source.write_text("""
            fn transform(mut a: u64[], lo: u64, hi: u64) {
                for i in lo..hi {
                    j = i * 3
                    x = a[j]
                    y = a[j + 1] + 3
                    z = a[j + 2]
                    x = x + z
                    if i64(x) < 0 { x = 0 - x
                        z = 0 - z }
                    if x >= 9876543 { x = 11111111 - x
                        z = 0 - z }
                    if i64(y) < 0 { y = 0 - y
                        y = 0 - y }
                    a[j] = x
                    a[j + 1] = y
                    a[j + 2] = z
                }
            }
            fn carry(mut a: u64[], hi: u64) {
                prev = 0
                for i in 0..hi {
                    j = i * 2
                    x = a[j]
                    y = a[j + 1]
                    x = x + prev
                    prev = y
                    a[j] = x
                    a[j + 1] = y
                }
            }
        """)
        asm, path = self.base / "packed.s", self.base / "packed.dylib"
        self.run_cmd(VELA, "asm", self.source, "-o", asm)
        self.assertIn("ld3 {", asm.read_text())
        self.assertNotIn("ld2 {", asm.read_text().split("_carry:")[1])
        self.run_cmd("/usr/bin/clang", "-dynamiclib", asm, "-o", path)
        lib = c.CDLL(str(path))
        word = c.c_uint64
        lib.transform.argtypes = [c.c_void_p, word, word, word]
        lib.transform.restype = None
        rng = random.Random(231)
        mask = 2**64 - 1
        for n in (0, 1, 2, 3, 5, 16, 97, 4097):
            a = [rng.getrandbits(64) for _ in range(n * 3 + 6)]
            a[:6] = [1 << 63, mask, 0, 9876542, 1 << 63, 1]
            for start in (0, 1, 2, n, mask):
                expected = a.copy()
                for i in range(start, n):
                    x, y, z = a[3*i:3*i+3]
                    x = (x + z) & mask
                    if x >> 63:
                        x, z = -x & mask, -z & mask
                    if x >= 9876543:
                        x, z = (11111111 - x) & mask, -z & mask
                    expected[3*i:3*i+3] = [x, (y + 3) & mask, z]
                data = c.create_string_buffer(b"_" + struct.pack(f"{len(a)}Q", *a))
                lib.transform(c.byref(data, 1), len(a), start, n)
                self.assertEqual(list(struct.unpack_from(f"{len(a)}Q", data, 1)), expected)

    def test_sweep(self):
        # The outer loop repeats identical operations on separate records.
        # Start with small values to exercise the all-predicates-false path,
        # then mix arbitrary signed and wrapping words across the two lanes.
        self.source.write_text("""
            fn advance(mut a: u64[], n: u64, steps: u64) {
                for step in 0..steps {
                    for i in 0..n {
                        j = i * 3
                        u = a[j]
                        v = a[j + 1] + 3
                        s = a[j + 2]
                        u = u + s
                        if i64(u) < 0 {
                            u = 0 - u
                            s = 0 - s
                        }
                        if u >= 1024 {
                            u = 2046 - u
                            s = 0 - s
                        }
                        if v >= 512 {
                            v = 800 - v
                            v = v + 3
                        }
                        a[j] = u
                        a[j + 1] = v
                        a[j + 2] = s
                    }
                }
            }
        """)
        asm, path = self.base / "sweep.s", self.base / "sweep.dylib"
        self.run_cmd(VELA, "asm", self.source, "-o", asm)
        self.assertIn("umaxv s4", asm.read_text().split("_advance:")[1].split("    ret")[0])
        self.run_cmd("/usr/bin/clang", "-dynamiclib", asm, "-o", path)
        lib = c.CDLL(str(path))
        word = c.c_uint64
        lib.advance.argtypes = [c.c_void_p, word, word, word]
        lib.advance.restype = None
        rng = random.Random(127)
        mask = 2**64 - 1
        for n in (0, 1, 2, 3, 10, 25, 82):
            for steps in (0, 1, 2, 7, 37, 173):
                for width in (4, 9, 10, 32, 64):
                    xs = [rng.getrandbits(width) for _ in range(3*n + 3)]
                    if width == 64:
                        xs[:3] = [1 << 63, mask, 0]
                    data = c.create_string_buffer(b"_" + struct.pack(f"{len(xs)}Q", *xs))
                    lib.advance(c.byref(data, 1), n * 3, n, steps)
                    for _ in range(steps):
                        for i in range(0, 3*n, 3):
                            x, y, s = xs[i:i+3]
                            x, y = (x + s) & mask, (y + 3) & mask
                            if x >> 63:
                                x, s = -x & mask, -s & mask
                            if x >= 1024:
                                x, s = (2046 - x) & mask, -s & mask
                            if y >= 512:
                                y = (803 - y) & mask
                            xs[i:i+3] = [x, y, s]
                    self.assertEqual(list(struct.unpack_from(f"{len(xs)}Q", data, 1)), xs)
        short = self.source.read_text() + """fn main() {
            a = array(5)
            advance(mut a, 2, 0)
            advance(mut a, 2, 1)
        }"""
        result = subprocess.run([self.build(short)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 70)
        self.assertIn("array index out of bounds", result.stderr)

    def test_packed_checked_divisions(self):
        fixed = """
            fn fixed(mut a: u64[], rounds: u64) {
                dt = 0.125
                for step in 0..rounds {
                    for i in 0..4 {
                        j = i * 4
                        x = fromBits(a[j])
                        y = fromBits(a[j + 1])
                        u = fromBits(a[j + 2])
                        v = fromBits(a[j + 3])
                        for k in i + 1..4 {
                            p = k * 4
                            dx = x - fromBits(a[p])
                            dy = y - fromBits(a[p + 1])
                            r = dx * dx + dy * dy
                            gain = dt / (r * sqrt(r))
                            u = u - dx * gain
                            v = v - dy * gain
                            a[p + 2] = floatBits(fromBits(a[p + 2]) + dx * gain)
                            a[p + 3] = floatBits(fromBits(a[p + 3]) + dy * gain)
                        }
                        a[j + 2] = floatBits(u)
                        a[j + 3] = floatBits(v)
                        a[j] = floatBits(x + dt * u)
                        a[j + 1] = floatBits(y + dt * v)
                    }
                }
            }
        """
        scalar = fixed.replace("fixed(", "scalar(").replace("rounds: u64)", "rounds: u64, n: u64)")
        scalar = scalar.replace("..4", "..n")
        dependent = fixed.replace("fixed(", "dependent(").replace("sqrt(r)", "sqrt(r + u)")
        self.source.write_text(fixed + scalar + dependent)
        asm, path = self.base / "repeat.s", self.base / "repeat.dylib"
        self.run_cmd(VELA, "asm", self.source, "-o", asm)
        code = asm.read_text()
        body = code.split("_fixed:")[1].split("    ret")[0]
        self.assertEqual(body.count("fsqrt v"), 3)
        self.assertEqual(body.count("fdiv v"), 3)
        self.assertNotIn("fdiv v", code.split("_dependent:")[1].split("    ret")[0])
        self.run_cmd("/usr/bin/clang", "-dynamiclib", asm, "-o", path)
        lib = c.CDLL(str(path))
        args = [c.c_void_p, c.c_uint64, c.c_uint64]
        lib.fixed.argtypes = args
        lib.scalar.argtypes = args + [c.c_uint64]
        lib.fixed.restype = lib.scalar.restype = None
        rng = random.Random(37)
        special = [0, 1, 1 << 63, 0x7ff0000000000000, 0x7ff8000000000034, 0xfff0000000000012]
        for trial in range(160):
            words = [bits(rng.uniform(-1, 1)) for _ in range(16)]
            words[trial % 16] = rng.choice(special)
            offset = trial % 16
            raw = b"x" * offset + struct.pack("16Q", *words) + b"suffix"
            a, b = c.create_string_buffer(raw), c.create_string_buffer(raw)
            lib.fixed(c.byref(a, offset), 16, trial % 9)
            lib.scalar(c.byref(b, offset), 16, trial % 9, 4)
            self.assertEqual(a.raw, b.raw)

        call = """
import ctypes as c, mmap, sys
with open("state", "r+b") as f:
    shared = mmap.mmap(f.fileno(), 0)
    words = (c.c_uint64 * 16).from_buffer(shared)
    fn = getattr(c.CDLL("./repeat.dylib"), sys.argv[1])
    fn(words, 16, 1, 4)
"""
        state = self.base / "state"
        # Coincident points can trip either lane in a pair that was
        # scheduled early. The fallback must replay exactly the same prefix.
        for duplicate in (2, 3):
            values = [0, 0, 0, 1, 2, 0, 1, 0, 3, 0, 1, 1, -1, 1, 1, 1]
            values[4 * duplicate:4 * duplicate + 2] = [-0.0, 0]
            raw = struct.pack("16d", *values)
            outputs = []
            for name in ("fixed", "scalar"):
                state.write_bytes(raw)
                result = self.run_cmd(sys.executable, "-c", call, name, status=70)
                self.assertIn("division by zero", result.stderr)
                outputs.append(state.read_bytes())
            self.assertEqual(*outputs)
            self.assertNotEqual(outputs[0], raw)

    def test_interleaved_checked_rows(self):
        # Paired XY values plus individual Z components leave very few
        # temporaries. Read-only scale fields must survive register reuse.
        kernel = """
            fn field(mut a: u64[], rounds: u64) {
                t = 0.03125
                for step in 0..rounds {
                    for i in 0..5 {
                        j = i * 7
                        x = fromBits(a[j])
                        y = fromBits(a[j + 1])
                        z = fromBits(a[j + 2])
                        u = fromBits(a[j + 3])
                        v = fromBits(a[j + 4])
                        w = fromBits(a[j + 5])
                        q = fromBits(a[j + 6])
                        for k in i + 1..5 {
                            p = k * 7
                            dx = x - fromBits(a[p])
                            dy = y - fromBits(a[p + 1])
                            dz = z - fromBits(a[p + 2])
                            norm = dx * dx + dy * dy + dz * dz
                            s = t / (sqrt(norm) * norm)
                            r = fromBits(a[p + 6])
                            u = u - dx * r * s
                            v = v - dy * r * s
                            w = w - dz * r * s
                            a[p + 3] = floatBits(fromBits(a[p + 3]) + dx * q * s)
                            a[p + 4] = floatBits(fromBits(a[p + 4]) + dy * q * s)
                            a[p + 5] = floatBits(fromBits(a[p + 5]) + dz * q * s)
                        }
                        a[j + 3] = floatBits(u)
                        a[j + 4] = floatBits(v)
                        a[j + 5] = floatBits(w)
                        a[j] = floatBits(x + t * u)
                        a[j + 1] = floatBits(y + t * v)
                        a[j + 2] = floatBits(z + t * w)
                    }
                }
            }
        """
        # Reversing the product changes which register can be reused.
        # Neither variant may exchange operands or alter NaN payloads.
        for text in (kernel, kernel.replace("sqrt(norm) * norm", "norm * sqrt(norm)")):
            with self.subTest(root_first=text == kernel):
                self.check_interleaved_rows(text)

    def check_interleaved_rows(self, kernel):
        scalar = kernel.replace("field(", "scalar(").replace("rounds: u64)", "rounds: u64, n: u64)")
        self.source.write_text(kernel + scalar.replace("..5", "..n"))
        asm = self.base / "checked.s"
        path = self.base / ("root.dylib" if "sqrt(norm) *" in kernel else "norm.dylib")
        self.run_cmd(VELA, "asm", self.source, "-o", asm)
        code = asm.read_text().split("_field:")[1].split("    ret")[0]
        self.assertEqual(code.count("fdiv v"), 5)
        # Issue independent roots while the first quotient is in flight.
        # Both zero-divisor checks must remain attached to every division.
        body = code.split("3:\n")[1].split("b.ne 3b")[0]
        first = body.split("fmul v")[0]
        self.assertEqual(first.count("fsub v"), 2)
        self.assertEqual(first.count("fsub d"), 2)
        between = body.split("fdiv v")[1]
        self.assertIn("fsqrt v", between)
        self.assertNotIn(".d[0]", between.split("fsqrt v")[0])
        divisions = body.split("fdiv v")
        for group, divide in zip(divisions, divisions[1:]):
            # The last operand is the denominator of this exact division.
            # Both guards must read its lanes, even after reordering.
            denominator = divide.splitlines()[0].rsplit("v", 1)[1].split(".")[0]
            guards = [line.strip() for line in group.rstrip().splitlines()[-6:]]
            self.assertEqual(guards, [
                f"fmov x0, d{denominator}", f"mov x2, v{denominator}.d[1]",
                "tst x0, #9223372036854775807", "b.eq 4f",
                "tst x2, #9223372036854775807", "b.eq 4f",
            ])
            self.assertEqual(group.count("b.eq 4f"), 2)
        self.assertNotIn("    dup v", body)
        self.run_cmd("/usr/bin/clang", "-dynamiclib", asm, "-o", path)
        lib = c.CDLL(str(path))
        args = [c.c_void_p, c.c_uint64, c.c_uint64]
        lib.field.argtypes = args
        lib.scalar.argtypes = args + [c.c_uint64]
        lib.field.restype = lib.scalar.restype = None
        rng = random.Random(425)
        extra = [0, 1, 1 << 63, 0x7ff0000000000000, 0xfff8000000000034, 0x7ff000000000000a]
        for trial in range(240):
            words = [bits(rng.uniform(-2, 2)) for _ in range(35)]
            if trial % 3:
                for _ in range(4):
                    words[rng.randrange(35)] = rng.choice(extra)
            offset = trial % 16
            raw = b"x" * offset + struct.pack("35Q", *words) + b"suffix"
            a, b = c.create_string_buffer(raw), c.create_string_buffer(raw)
            lib.field(c.byref(a, offset), 35, trial % 10)
            lib.scalar(c.byref(b, offset), 35, trial % 10, 5)
            self.assertEqual(a.raw, b.raw)

    def test_repeated_float_rows(self):
        fixed = """
            fn repeated(mut a: u64[], rounds: u64) {
                dt = 0.125
                for step in 0..rounds {
                    for i in 0..3 {
                        j = i * 5
                        x = fromBits(a[j])
                        y = fromBits(a[j + 1])
                        u = fromBits(a[j + 2])
                        v = fromBits(a[j + 3])
                        scale = fromBits(a[j + 4])
                        for k in i + 1..3 {
                            p = k * 5
                            dx = x - fromBits(a[p])
                            dy = y - fromBits(a[p + 1])
                            gain = sqrt(dx * dx + dy * dy) / scale
                            u = u - dx * gain
                            v = v - dy * gain
                            a[p + 2] = floatBits(fromBits(a[p + 2]) + dx * gain)
                            a[p + 3] = floatBits(fromBits(a[p + 3]) + dy * gain)
                        }
                        a[j + 2] = floatBits(u)
                        a[j + 3] = floatBits(v)
                        a[j] = floatBits(x + dt * u)
                        a[j + 1] = floatBits(y + dt * v)
                        a[j + 4] = floatBits(scale - dt)
                    }
                }
            }
        """
        scalar = fixed.replace("repeated(", "scalar(").replace("rounds: u64)", "rounds: u64, n: u64)")
        scalar = scalar.replace("..3", "..n")
        # A scalar read of one lane of a packed store is not a disjoint field.
        mixed = fixed.replace("repeated(", "mixed(").replace("scale - dt", "scale - fromBits(a[j])")
        self.source.write_text(fixed + scalar + mixed)
        asm, path = self.base / "repeat.s", self.base / "repeat.dylib"
        self.run_cmd(VELA, "asm", self.source, "-o", asm)
        code = asm.read_text()
        self.assertIn("b.ne 3b", code.split("_repeated:")[1].split("    ret")[0])
        self.assertNotIn("b.ne 3b", code.split("_mixed:")[1].split("    ret")[0])
        self.run_cmd("/usr/bin/clang", "-dynamiclib", asm, "-o", path)
        lib = c.CDLL(str(path))
        args = [c.c_void_p, c.c_uint64, c.c_uint64]
        lib.repeated.argtypes = args
        lib.scalar.argtypes = args + [c.c_uint64]
        lib.repeated.restype = lib.scalar.restype = None
        rng = random.Random(316)
        special = [0, 1, 1 << 63, 0x7ff0000000000000, 0x7ff8000000000034, 0xfff0000000000012]
        for trial in range(160):
            words = [bits(rng.uniform(-1, 1)) for _ in range(15)]
            for j in (4, 9, 14):
                words[j] = bits(3.0)
            if trial % 2:
                for _ in range(4):
                    words[5 * rng.randrange(3) + rng.randrange(4)] = rng.choice(special)
            offset = trial % 16
            raw = b"x" * offset + struct.pack("15Q", *words) + b"suffix"
            a, b = c.create_string_buffer(raw), c.create_string_buffer(raw)
            lib.repeated(c.byref(a, offset), 15, trial % 9)
            lib.scalar(c.byref(b, offset), 15, trial % 9, 3)
            self.assertEqual(a.raw, b.raw)

        # The second row reaches a zero divisor in the second iteration.
        # Compare all writes visible after process exit, including those
        # from the successful iteration and the failing prefix.
        call = """
import ctypes as c, mmap, sys
with open("state", "r+b") as f:
    shared = mmap.mmap(f.fileno(), 0)
    words = (c.c_uint64 * 15).from_buffer(shared)
    fn = getattr(c.CDLL("./repeat.dylib"), sys.argv[1])
    args = [words, int(sys.argv[2]), 3]
    if sys.argv[1] == "scalar":
        args.append(3)
    fn(*args)
"""
        state = self.base / "state"
        raw = struct.pack("15d", 1, 0, 0, 1, 2, 0, 1, 0, 1, 0.125, -1, 1, 1, 1, 2)
        for size, message in [(15, "division by zero"), (14, "array index out of bounds")]:
            outputs = []
            for name in ("repeated", "scalar"):
                state.write_bytes(raw)
                result = self.run_cmd(sys.executable, "-c", call, name, str(size), status=70)
                self.assertIn(message, result.stderr)
                outputs.append(state.read_bytes())
            self.assertEqual(*outputs)
            self.assertNotEqual(outputs[0], raw)

    def test_float_pairs(self):
        # The dynamic count forces an ordinary traversal of the same operations.
        # Compare *every* bit, including both signed zeroes and NaN payloads.
        kernel = """
            fn fixed(mut a: u64[]) {
                dt = 0.125
                for i in 0..5 {
                    j = i * 4
                    x = fromBits(a[j])
                    y = fromBits(a[j + 1])
                    u = fromBits(a[j + 2])
                    v = fromBits(a[j + 3])
                    for k in i + 1..5 {
                        p = k * 4
                        dx = x - fromBits(a[p])
                        dy = y - fromBits(a[p + 1])
                        gain = sqrt(dx * dx + dy * dy)
                        u = u - dx * gain
                        v = v - dy * gain
                        a[p + 2] = floatBits(fromBits(a[p + 2]) + dx * gain)
                        a[p + 3] = floatBits(fromBits(a[p + 3]) + dy * gain)
                    }
                    a[j + 2] = floatBits(u)
                    a[j + 3] = floatBits(v)
                    a[j] = floatBits(x + dt * u)
                    a[j + 1] = floatBits(y + dt * v)
                }
            }
        """
        reference = kernel.replace("fixed(mut a: u64[])", "scalar(mut a: u64[], n: u64)")
        reference = reference.replace("..5", "..n")
        self.source.write_text(kernel + reference)
        asm, path = self.base / "pairs.s", self.base / "pairs.dylib"
        self.run_cmd(VELA, "asm", self.source, "-o", asm)
        code = asm.read_text()
        fixed = code.split("_fixed:")[1].split("    ret")[0]
        self.assertIn("faddp d", fixed)
        # Each pair of updated velocity words is loaded once. Subsequent
        # operations use the current packed value, even across a row boundary.
        for slot in (16, 48, 80, 112, 144):
            reads = [line for line in fixed.splitlines()
                     if "ldr q" in line and f", #{slot}]" in line]
            self.assertEqual(len(reads), 1, (slot, reads))
        self.assertNotIn("faddp d", code.split("_scalar:")[1].split("    ret")[0])
        self.run_cmd("/usr/bin/clang", "-dynamiclib", asm, "-o", path)
        lib = c.CDLL(str(path))
        lib.fixed.argtypes = [c.c_void_p, c.c_uint64]
        lib.scalar.argtypes = [c.c_void_p, c.c_uint64, c.c_uint64]
        lib.fixed.restype = lib.scalar.restype = None
        rng = random.Random(705)
        special = [0, 1 << 63, 1, 0x7ff0000000000000, 0xfff0000000000000,
                   0x7ff80000000000ab, 0xfff80000000000ac, 0x7ff00000000000ad]
        for trial in range(500):
            values = [bits(rng.uniform(-2, 2)) for _ in range(20)]
            if trial % 2:
                for _ in range(6):
                    values[rng.randrange(20)] = rng.choice(special)
            prefix = b"x" * (trial % 16)
            raw = prefix + struct.pack("20Q", *values) + b"suffix"
            actual, expected = c.create_string_buffer(raw), c.create_string_buffer(raw)
            lib.fixed(c.byref(actual, len(prefix)), 20)
            lib.scalar(c.byref(expected, len(prefix)), 20, 5)
            self.assertEqual(actual.raw, expected.raw)
        short = kernel + "fn main() { a = array(19)\nfixed(mut a) }"
        result = subprocess.run([self.build(short)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 70)
        self.assertIn("array index out of bounds", result.stderr)

    def test_adjacent_words(self):
        source = """
            fn high(a: u64[], n: u64) -> u64 {
                j = n * 2
                first = a[j]
                second = a[j + 1]
                return first - second + a.len + j
            }
        """
        self.source.write_text(source)
        asm = self.run_cmd(VELA, "asm", self.source).stdout.split("_high:")[1].split("    ret")[0]
        self.assertIn("ldp x", asm)
        self.assertEqual(asm.count("b.hs Ltrap"), 1)
        exe = self.build(source + """
            fn main() {
                a = array(5)
                a[0] = 15
                a[1] = 10
                a[2] = 19
                a[3] = 12
                print(high(a, 9223372036854775808))
                print(high(a, 1))
            }
        """)
        self.assertEqual(self.run_cmd(exe).stdout, "10\n14\n")
        exe = self.build(source + "fn main() { a = array(5)\nprint(high(a, 2)) }")
        result = subprocess.run([exe], capture_output=True, text=True)
        self.assertEqual(result.returncode, 70)
        self.assertIn("array index out of bounds", result.stderr)

    def test_fixed_rows(self):
        self.source.write_text("""
            fn pairs(mut words: u64[]) {
                for i in 0..5 {
                    j = i * 2
                    x = fromBits(words[j])
                    for k in i + 1..5 {
                        p = 2 * k
                        y = fromBits(words[p])
                        x = x + y * fromBits(words[p + 1])
                    }
                    words[j] = floatBits(x)
                }
            }
        """)
        asm, path = self.base / "pairs.s", self.base / "pairs.dylib"
        self.run_cmd(VELA, "asm", self.source, "-o", asm)
        text = asm.read_text()
        self.assertGreaterEqual(text.count("    fmul "), 11)
        self.run_cmd("/usr/bin/clang", "-dynamiclib", asm, "-o", path)
        lib = c.CDLL(str(path))
        lib.pairs.argtypes = [c.c_void_p, c.c_uint64]
        lib.pairs.restype = None
        rng = random.Random(276)
        for _ in range(50):
            values = [rng.uniform(-1e9, 1e9) for i in range(10)]
            data = (c.c_uint64 * len(values))(*map(bits, values))
            lib.pairs(data, len(values))
            for i in range(5):
                for k in range(i + 1, 5):
                    values[i * 2] += values[k * 2] * values[k * 2 + 1]
            self.assertEqual(list(data), list(map(bits, values)))
        short = self.source.read_text() + "fn main() { a = array(9)\npairs(mut a) }"
        exe = self.build(short)
        result = subprocess.run([exe], capture_output=True, text=True)
        self.assertEqual(result.returncode, 70)
        self.assertIn("array index out of bounds", result.stderr)

    def test_conditional_replacement(self):
        self.source.write_text("""
            fn main() {
                best = 8
                changes = 18446744073709551615
                for i in 0..10 {
                    if i > best { best = i
                        changes = changes + 1 }
                }
                print(best)
                print(changes)
                if changes == 0 { best = changes
                        changes = changes + 1 }
                print(best)
                print(changes)
            }
        """)
        self.assertIn("csinc", self.run_cmd(VELA, "asm", self.source).stdout)
        self.assertEqual(self.run_cmd(VELA, "run", self.source).stdout, "9\n0\n0\n1\n")

    def test_numeric_fallbacks(self):
        source = """
            fn main() {
                a = array(7)
                for i in 0..2 {
                    j = i * 4
                    a[j] = a[j + 1] + a[j + 2] + a[j + 3]
                }
            }
        """
        for program in (source, source.replace("a = array(7)", "a = array(8)").replace("j + 3", "j + 4"),
                        """fn main() {
                            a = array(8)
                            b = array(7)
                            d = array(8)
                            for i in 0..8 { d[i] = a[i] & b[i] }
                        }"""):
            self.source.write_text(program)
            result = subprocess.run([VELA, "run", self.source], text=True, capture_output=True)
            self.assertEqual(result.returncode, 70, result.stderr)
            self.assertIn("array index out of bounds", result.stderr)
        exe = self.build(source.replace("j + 3", "j + 1"))
        self.assertEqual(self.run_cmd(exe).stdout, "")


if __name__ == "__main__":
    unittest.main(verbosity=2)
