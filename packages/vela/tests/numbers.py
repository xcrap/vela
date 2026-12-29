"""Cross-check native signed/float instructions, folded constants and diagnostics."""
import ctypes as c
import json
import math
from pathlib import Path
import random
import struct
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
VELA = ROOT / "vela"
LIMIT = 1 << 63


def bits(value):
    return struct.unpack("Q", struct.pack("d", value))[0]


class Numbers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        cls.source = cls.work / "numbers.vel"

    def run_program(self, program, output):
        self.source.write_text(program)
        result = subprocess.run([VELA, "run", self.source], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, output)

    def test_byte_literal_expressions(self):
        self.run_program(r"""
            fn main() {
                raw = ['A', '\n', '\0', '\\', '\'', '"', '\xFf']
                for byte in raw { print(byte) }
                json = "{\"id\":1}"
                print(json[0] == '{' && json[1] == '"')
                print('9' - '0')
            }
        """, "65\n10\n0\n92\n39\n34\n255\ntrue\n9\n")

    def test_signed_float_text_and_records(self):
        self.run_program("""
            struct Reading { time: i64, temperature: f64 }
            fn update(r: Reading, dt: i64, delta: f64) -> Reading {
                return Reading(r.time + dt, r.temperature + delta)
            }
            fn bias(x: i64, scale: f64) -> f64 {
                return f64(x - 1) * scale
            }
            fn main() {
                print(bias(-4, 1.5))
                print(-9223372036854775808)
                print("low=" + text(-9223372036854775808))
                previous = Reading(-5, -12.25)
                r = update(previous, 3, 1_2.7_5e+0)
                print("time=" + text(r.time) + " °C=" + text(r.temperature))
                print(text(0.1))
                print(text(-0.0))
                print(-(-1.25e-2 * 80.0))
                print(0.0 == -0.0)
                print(u64(-1))
                print(i64(0xffff_ffff_ffff_ffff))
                print(-9223372036854775808 / -1)
                print(-9223372036854775808 % -1)
                print(~(-1))
                print(-3 >> 65)
                for i in 0..2 { print(i) }
            }
        """,
            "-7.5\n-9223372036854775808\nlow=-9223372036854775808\ntime=-2 °C=0.5\n"
            "0.10000000000000001\n-0\n1\ntrue\n18446744073709551615\n-1\n"
            "-9223372036854775808\n0\n0\n-2\n0\n1\n")

    def test_sqrt_popcount_and_float_bits(self):
        self.source.write_text("""
            fn rootBits(bits: u64) -> u64 { return floatBits(sqrt(fromBits(bits))) }
            fn countBits(word: u64) -> u64 { return popcount(word) }
            fn roots(mut words: u64[]) {
                for mut x in words { x = floatBits(sqrt(fromBits(x))) }
            }
            fn countAll(words: u64[], seed: u64) -> u64 {
                n = seed
                for x in words { n = n + popcount(x) }
                return n
            }
            fn countSome(words: u64[], stop: u64) -> u64 {
                n = 0
                for i in 0..stop { n = n + popcount(words[i]) }
                return n
            }
        """)
        asm, path = self.work / "math.s", self.work / "math.dylib"
        subprocess.run([VELA, "asm", self.source, "-o", asm], check=True)
        text = asm.read_text()
        self.assertIn("fsqrt d", text)
        self.assertIn("ldr d", text.split("_roots:", 1)[1].split("    ret", 1)[0])
        self.assertIn("str d", text.split("_roots:", 1)[1].split("    ret", 1)[0])
        self.assertEqual(text.count("bl _vx_sum_bits"), 1)
        self.assertNotIn("bl _sqrt", text)
        subprocess.run(["/usr/bin/clang", "-dynamiclib", asm, "-o", path], check=True)
        lib = c.CDLL(str(path))
        word = c.c_uint64
        for fn in (lib.rootBits, lib.countBits):
            fn.argtypes = [word]
            fn.restype = word
        lib.roots.argtypes = [c.POINTER(word), word]
        lib.roots.restype = None
        for fn in (lib.countAll, lib.countSome):
            fn.argtypes = [c.c_void_p, word, word]
            fn.restype = word
        rng = random.Random(351)
        inputs = [0, bits(-0.0), 1, (1 << 52) - 1, 1 << 52, bits(2.0),
                  0x7fefffffffffffff, bits(math.inf)]
        inputs += [rng.randrange(bits(math.inf)) for _ in range(1024)]
        expected = [bits(math.sqrt(struct.unpack("d", struct.pack("Q", x))[0])) for x in inputs]
        self.assertEqual([lib.rootBits(x) for x in inputs], expected)
        buf = (word * len(inputs))(*inputs)
        lib.roots(buf, len(inputs))
        self.assertEqual(list(buf), expected)
        for x in (-1.0, -math.inf):
            self.assertTrue(math.isnan(struct.unpack("d", struct.pack("Q", lib.rootBits(bits(x))))[0]))
        for x in (0x7ff800000000003a, 0xfff8000000000007, 0x7ff0000000000001):
            self.assertEqual(lib.rootBits(x), x | (1 << 51))
        mask = (1 << 64) - 1
        for x in [0, mask, *[rng.getrandbits(64) for _ in range(512)]]:
            self.assertEqual(lib.countBits(x), bin(x).count("1"))
        # Unaligned data and all ones stress the last safe SIMD accumulation.
        raw = c.create_string_buffer(b"_" + b"\xff" * (16385 * 8))
        data = c.byref(raw, 1)
        for n in (0, 1, 7, 8, 9, 8183, 8184, 8185, 8192, 16385):
            self.assertEqual(lib.countAll(data, n, mask), (mask + n * 64) & mask)
        self.assertEqual(lib.countSome(data, 10, 7), 448)

    def test_native_instructions(self):
        # The Vela ABI passes f64 values by their bit pattern in a word.
        program = """
            fn sdiv(a: i64, b: i64) -> i64 { return a / b }
            fn srem(a: i64, b: i64) -> i64 { return a % b }
            fn invert(a: i64, b: i64) -> i64 { return -a + b * a }
            fn shift(a: i64, bits: u64) -> i64 { return a >> bits }
            fn fromSigned(a: i64) -> f64 { return f64(a) }
            fn fromUnsigned(a: u64) -> f64 { return f64(a) }
            fn toSigned(a: f64) -> i64 { return i64(a) }
            fn toUnsigned(a: f64) -> u64 { return u64(a) }
            fn less(a: i64) -> bool { return -1 < a }
            fn clamp(a: i64) -> i64 {
                value = a
                if a < -2 { value = -2 } else { value = a + 1 }
                return value
            }
            fn mixed(a: f64, b: f64) -> f64 { return (a + b) * b - a / b }
        """
        compares = ["==", "!=", "<", "<=", ">", ">="]
        powers = [1, 2, 8, 1024, 1 << 31, 1 << 62]
        for k in powers:
            program += f"""
                fn div{k}(a: i64) -> i64 {{ return a / {k} }}
                fn rem{k}(a: i64) -> i64 {{ return a % {k} }}
            """
        for i, op in enumerate(compares):
            for ty in ("i64", "f64"):
                program += f"""
                    fn cmp{ty}_{i}(a: {ty}, b: {ty}) -> bool {{
                        if a {op} b {{ return true }}
                        return false
                    }}
                """
        self.source.write_text(program)
        asm, libpath = self.work / "numbers.s", self.work / "numbers.dylib"
        subprocess.run([VELA, "asm", self.source, "-o", asm], check=True)
        subprocess.run(["/usr/bin/clang", "-dynamiclib", asm, "-o", libpath], check=True)
        lib = c.CDLL(str(libpath))

        def native(name, args, result=c.c_int64):
            fn = getattr(lib, name)
            fn.argtypes = [c.c_uint64] * args
            fn.restype = result
            return fn

        def signed(x):
            return c.c_int64(x).value

        divide = native("sdiv", 2)
        remain = native("srem", 2)
        invert = native("invert", 2)
        shift = native("shift", 2)
        less = native("less", 1)
        clamp = native("clamp", 1)
        from_signed = native("fromSigned", 1, c.c_uint64)
        from_unsigned = native("fromUnsigned", 1, c.c_uint64)
        to_signed = native("toSigned", 1)
        to_unsigned = native("toUnsigned", 1, c.c_uint64)
        mixed = native("mixed", 2, c.c_uint64)
        integer = [native(f"cmpi64_{i}", 2) for i in range(len(compares))]
        floating = [native(f"cmpf64_{i}", 2) for i in range(len(compares))]
        by_power = [(k, native(f"div{k}", 1), native(f"rem{k}", 1)) for k in powers]

        def relations(a, b):
            return [a == b, a != b, a < b, a <= b, a > b, a >= b]

        rng = random.Random(17)
        limits = [-LIMIT, -LIMIT + 1, -128, -1, 0, 1, 7, 64, 65, LIMIT - 1]
        cases = [(a, b) for a in limits for b in limits]
        cases += [(signed(rng.getrandbits(64)), signed(rng.getrandbits(64))) for _ in range(2000)]
        for a, b in cases:
            for k, quotient, remainder in by_power:
                q = (abs(a) // k) * (-1 if a < 0 else 1)
                self.assertEqual(quotient(a), q)
                self.assertEqual(remainder(a), a - q * k)
            if b:
                q = abs(a) // abs(b) * (-1 if (a < 0) != (b < 0) else 1)
                self.assertEqual(divide(a, b), signed(q))
                self.assertEqual(remain(a, b), a - q * b)
                x, y = float(a), float(b)
                self.assertEqual(mixed(bits(x), bits(y)), bits((x + y) * y - x / y))
            self.assertEqual(invert(a, b), signed(-a + b * a))
            self.assertEqual(shift(a, b), a >> (b & 63))
            self.assertEqual(less(a), -1 < a)
            self.assertEqual(clamp(a), -2 if a < -2 else signed(a + 1))
            self.assertEqual([f(a, b) for f in integer], relations(a, b))
            self.assertEqual(from_signed(a), bits(float(a)))
            self.assertEqual(from_unsigned(a), bits(float(c.c_uint64(a).value)))

        values = [-1e300, -5.9, -0.0, 0.0, 1.0, 2.5, 1e300]
        for x in values:
            self.assertEqual(to_signed(bits(x)), min(LIMIT - 1, max(-LIMIT, int(x))))
            self.assertEqual(to_unsigned(bits(x)), min(2 * LIMIT - 1, max(0, int(x))))
        self.assertEqual(to_signed(bits(float("nan"))), 0)
        self.assertEqual(to_unsigned(bits(float("nan"))), 0)
        values.extend([float("nan"), float("inf"), -float("inf")])
        for x in values:
            for y in values:
                self.assertEqual([f(bits(x), bits(y)) for f in floating], relations(x, y))

    def test_signed_quotient_add(self):
        divisors = [2, 4, 8, 128, 4096, 1 << 19, 1 << 62, 1, 3, 5, -4]
        functions = []
        for i, k in enumerate(divisors):
            add = "step + y" if i % 2 else "y + step"
            functions.append(f"""
                fn delta{i}(x: i64, y: i64) -> i64 {{
                    step = x / i64({k})
                    sum = {add}
                    return (sum * i64(37)) ^ step
                }}
            """)
        self.source.write_text("".join(functions))
        asm, path = self.work / "quotient.s", self.work / "quotient.dylib"
        subprocess.run([VELA, "asm", self.source, "-o", asm], check=True)
        self.assertIn("adc x", asm.read_text())
        subprocess.run(["/usr/bin/clang", "-dynamiclib", asm, "-o", path], check=True)
        lib = c.CDLL(str(path))
        rng = random.Random(273)
        for i, k in enumerate(divisors):
            fn = getattr(lib, f"delta{i}")
            fn.argtypes = [c.c_int64, c.c_int64]
            fn.restype = c.c_int64
            nums = [-LIMIT, -LIMIT + 1, -1, 0, 1, LIMIT - 1]
            nums += [c.c_int64(m * k + d).value for m in (-2, -1, 1, 2) for d in (-1, 0, 1)]
            nums += [rng.randrange(-LIMIT, LIMIT) for _ in range(512)]
            for x in nums:
                q = abs(x) // abs(k)
                if (x < 0) != (k < 0):
                    q = -q
                for y in [-LIMIT, LIMIT - 1, 0, x, rng.randrange(-LIMIT, LIMIT)]:
                    result = c.c_int64(((q + y) * 37) ^ q).value
                    self.assertEqual(fn(x, y), result, (x, y, k))

    def test_float_leaves_inline_without_changing_bits(self):
        # The multiplication must round before the addition. With a fused
        # operation the first result would be -1.0 instead of +0.0.
        self.source.write_text("""
            fn combine(x: f64, y: f64, z: f64) -> f64 {
                product = x * y
                return product + z
            }
            fn keep(x: f64) -> f64 {
                if x < 0.0 { return 0.0 }
                return x
            }
            fn checked(x: f64, y: f64) -> f64 {
                if x == 0.0 { return 1.0 }
                return x / y
            }
            fn main() {
                input = arg(1)
                x = f64(input.len)
                print(floatBits(combine(x + 134217728.0, 134217728.0 - x, -18014398509481984.0)))
                print(floatBits(keep(-0.0)))
                print(floatBits(keep(fromBits(0x7ff8000012345678))))
                print(checked(0.0, -0.0))
            }
        """)
        result = subprocess.run([VELA, "run", self.source, "--", "x"], text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, f"0\n{bits(-0.0)}\n{0x7ff8000012345678}\n1\n")
        asm = subprocess.check_output([VELA, "asm", self.source], text=True)
        self.assertNotIn("    bl _combine\n", asm)
        self.assertNotIn("    bl _keep\n", asm)
        self.assertIn("    bl _checked\n", asm)

    def test_exact_power_of_two_add(self):
        # A normal times a power of two can overflow or lose bits in the
        # subnormal range. Even the sign of a zero result is observable.
        self.source.write_text("""
            fn small(x: f64, y: f64) -> f64 { return y + x * 0.125 }
            fn left(x: f64, y: f64, k: f64) -> f64 { return y + x * k }
            fn right(x: f64, y: f64, k: f64) -> f64 { return k * x + y }
            fn large(x: f64, y: f64) -> f64 { return 16.0 * x + y }
            fn other(x: f64, y: f64) -> f64 { return x * 0.1 + y }
            fn shared(x: f64, y: f64) -> f64 {
                p = x * 0.5
                q = p + y
                return q - p
            }
        """)
        asm, path = self.work / "scale.s", self.work / "scale.dylib"
        subprocess.run([VELA, "asm", self.source, "-o", asm], check=True)
        self.assertEqual(asm.read_text().count("fmadd d"), 2)
        subprocess.run(["/usr/bin/clang", "-dynamiclib", asm, "-o", path], check=True)
        lib = c.CDLL(str(path))
        rng = random.Random(7822)
        values = [0, 1, 4, 5, 12, 0x7ff0000000000000, 0x7ff8000012345678]
        for exponent in [1, 3, 4, 5, 1023, 2042, 2043, 2046]:
            values.extend((exponent << 52) + i for i in [-1, 0, 1, (1 << 52) - 1])
        values += [v | LIMIT for v in values]
        pairs = [(x, y) for x in values for y in values]
        pairs.extend((rng.getrandbits(64), rng.getrandbits(64)) for _ in range(4096))
        for name, scale in (("small", 0.125), ("large", 16.0), ("other", 0.1), ("shared", 0.5)):
            fn = getattr(lib, name)
            fn.argtypes = [c.c_uint64, c.c_uint64]
            fn.restype = c.c_uint64
            # Compare NaN payloads with the same operand order and a
            # runtime scale that cannot be fused by the emitter.
            unfused = lib.left if name == "small" else lib.right
            unfused.argtypes = [c.c_uint64] * 3
            unfused.restype = c.c_uint64
            for x, y in pairs:
                a, b = struct.unpack("dd", struct.pack("QQ", x, y))
                product = a * scale
                expected = b + product if name == "small" else product + b
                if name == "shared":
                    expected -= product
                result = fn(x, y)
                if math.isnan(expected):
                    self.assertTrue(math.isnan(struct.unpack("d", struct.pack("Q", result))[0]))
                    if name in ("small", "large"):
                        self.assertEqual(result, unfused(x, y, bits(scale)))
                else:
                    self.assertEqual(result, bits(expected), (name, hex(x), hex(y)))

    def test_float_registers_and_spills(self):
        # More simultaneous f64 values than the available volatile d-registers.
        # Repeat across a call so the register allocator also exercises spills.
        for middle in ["", "print(seed)"]:
            with self.subTest(call=bool(middle)):
                names = [f"value{i}" for i in range(40)]
                defs = [f"{name} = seed + {i}.5" for i, name in enumerate(names)]
                expr = " + ".join(names)
                self.run_program("fn sum(seed: f64) -> f64 {\n" + "\n".join(defs) +
                                 "\n" + middle + "\nreturn " + expr + "\n}\n"
                                 "fn main() { print(sum(1.25)) }",
                                 ("1.25\n" if middle else "") + "850\n")
        # A loop recurrence must round each operation independently.
        level = 0.0
        for i in range(517):
            level += (float(i * 19) - level) * 0.3
        self.run_program("""
            fn main() {
                level = 0.0
                for i in 0..517 {
                    level = level + (f64(i * 19) - level) * 0.3
                }
                print(level)
            }
        """, f"{level:.17g}\n")

    def test_masked_count_and_ordinary_fallback(self):
        # Compare byte predicates on unaligned addresses and every vector tail.
        # The final two loops have extra work or a wide mask and must keep it.
        specs = [(255, 0, "==", 1), (255, 255, "!=", 1), (170, 2, "==", 1),
                 (128, 128, "==", 1), (240, 128, "!=", 1),
                 (128, 0, "!=", 1), (254, 0, "==", 1), (224, 0, "!=", 1),
                 (138, 128, "==", 1), (192, 64, "!=", 1),
                 (192, 128, "!=", 1), (0, 0, "==", 1), (5, 6, "!=", 1),
                 (7, 6, "==", 2), (511, 1, "!=", 1)]
        source = ""
        for i, (mask, target, op, step) in enumerate(specs):
            expr = "byte" if mask == 255 else f"(byte & {mask})"
            source += f"""
                fn count{i}(data: u8[], seed: u64) -> u64 {{
                    total = seed
                    for byte in data {{
                        if {expr} {op} {target} {{ total = total + {step} }}
                    }}
                    return total
                }}
            """
        self.source.write_text(source)
        asm, path = self.work / "bytes.s", self.work / "bytes.dylib"
        subprocess.run([VELA, "asm", self.source, "-o", asm], check=True)
        self.assertEqual(asm.read_text().count("addv b2, v2.16b"), len(specs) - 2)
        self.assertIn("cmgt v2.16b, v1.16b, v2.16b", asm.read_text())
        self.assertIn("cmhi v2.16b, v1.16b, v2.16b", asm.read_text())
        subprocess.run(["/usr/bin/clang", "-dynamiclib", asm, "-o", path], check=True)
        library = c.CDLL(str(path))
        rng = random.Random(37)
        data = bytes(range(256)) + bytes(rng.getrandbits(8) for _ in range(16384))
        buf = c.create_string_buffer(data)
        seed = 2 ** 64 - 2
        for i, (mask, target, op, step) in enumerate(specs):
            count = getattr(library, f"count{i}")
            count.argtypes = [c.c_void_p, c.c_uint64, c.c_uint64]
            count.restype = c.c_uint64
            for offset in range(4):
                for n in [*range(33), 63, 64, 255, 256, 511, 4096, 16319, 16320, 16321]:
                    hits = sum(((x & mask) == target) == (op == "==")
                               for x in data[offset:offset+n])
                    self.assertEqual(count(c.byref(buf, offset), n, seed),
                                     (seed + hits * step) % (2 ** 64), (i, offset, n))

    def test_diagnostics(self):
        cases = [
            ("'é'", "invalid_byte"), ("'x", "unterminated_byte"),
            (r"'\xG0'", "invalid_escape"), ("'ab'", "invalid_byte"),
            ("-9223372036854775809", "integer_overflow"),
            ("1e999", "float_overflow"), ("1.2e+", "invalid_float"),
            ("1_.2", "invalid_float"), ("1.2_3_", "invalid_float"),
            ("-9 % 0", "invalid_constant"), ("1.0 / -0.0", "invalid_constant"),
            ("-2 + 9223372036854775808", "integer_overflow"),
            ("3.0 & 1.0", "operator"), ("-1 + false", "type_mismatch"),
            ("i64(true)", "type_mismatch"), ('f64("3")', "type_mismatch"),
            ("f64()", "arity"), ("1.5 + 2", "type_mismatch"),
            ("-u64(1)", "unsigned_negation"),
            ("sqrt(1)", "type_mismatch"), ("sqrt()", "arity"),
            ("popcount(1.0)", "type_mismatch"), ("popcount(1, 2)", "arity"),
        ]
        for expr, code in cases:
            with self.subTest(expr=expr):
                self.source.write_text(f"fn main() {{ print({expr}) }}")
                result = subprocess.run([VELA, "check", self.source, "--json"],
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 1, result)
                self.assertEqual(json.loads(result.stdout)["code"], code, result)

    def test_masked_divisor_guard(self):
        self.source.write_text("""
            fn ratio(x: f64) -> u64 { return floatBits(x / x) }
            fn masked(x: u64) -> u64 { return 36 / (x & 7) }
        """)
        asm, path = self.work / "guard.s", self.work / "guard.dylib"
        subprocess.run([VELA, "asm", self.source, "-o", asm], check=True)
        ratio = asm.read_text().split("_ratio:", 1)[1].split("    ret", 1)[0]
        self.assertRegex(ratio, r"tst x\d+, #9223372036854775807\s+b\.eq Ltrap")
        subprocess.run(["/usr/bin/clang", "-dynamiclib", asm, "-o", path], check=True)
        lib = c.CDLL(str(path))
        for fn in (lib.ratio, lib.masked):
            fn.argtypes = [c.c_uint64]
            fn.restype = c.c_uint64
        # The internal ABI carries binary64 in a word. Subnormals are
        # nonzero and NaNs must reach FDIV with their payload intact.
        for sign in (0, LIMIT):
            self.assertEqual(lib.ratio(sign | 1), bits(1.0))
            nan = sign | 0x7ff8000000000034
            self.assertEqual(lib.ratio(nan), nan)
        # A guard on an integer divisor still needs the masked value
        # for the division, even when the mask fits a TST immediate.
        self.assertEqual(lib.masked(0xf4), 9)

    def test_zero_guards(self):
        for expr, zero in [("-2 / n", "i64(0)"), ("-2 % n", "i64(0)"),
                           ("-2.0 / n", "0.0"), ("1.0 / n", "-0.0")]:
            self.source.write_text(f"fn main() {{\nn = {zero}\nprint({expr})\n}}")
            result = subprocess.run([VELA, "run", self.source], capture_output=True, text=True)
            self.assertEqual(result.returncode, 70, result)
            self.assertIn("division by zero", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
