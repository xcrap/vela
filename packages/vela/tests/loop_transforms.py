"""Compare the native loop transforms with straightforward, wrapping reference loops."""
import ctypes as c
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
VELA = ROOT / "vela"
MAX = 2**64 - 1
MASKS = [0, 1, 7, 10, 0x55, 255, 0x7fff, 0x100000]
STEPS = [(0, 0), (1, 1), (65, 17), (MAX, MAX), (0x8abc_def0_1234_5679, 0x9876_5432_1122_3344)]
U = c.c_uint64
BYTES = c.POINTER(c.c_uint8)
WORDS = c.POINTER(U)

MATH = """
fn fee(x: u64) -> u64 {
    if x < 29 { return 11 }
    return (5 * x + 4) / 9
}

fn choose(left: u64, right: u64, useLeft: bool) -> u64 {
    if useLeft { return left }
    return right
}

fn safe(x: u64, divisor: u64) -> u64 {
    if divisor == 0 { return 77 }
    return x / divisor
}
"""

SOURCE = """
import math

fn effect(mut data: u8[]) -> u64 {
    data[0] = (data[0] + 1) & 255
    return data[0]
}

fn selectCalls(mut data: u8[], left: u64) -> u64 {
    return math.choose(effect(mut data), effect(mut data), left == 1)
}

fn period(n: u64, seed: u64) -> u64 {
    s = seed
    for i in 0..n { s = s + (i & 7) }
    return s
}

fn mixed(n: u64, seed: u64) -> u64 {
    total = seed
    for i in 0..n {
        high = (i & 255) >> 6
        total = total + (((i * 2) + high) & 1)
    }
    return total
}

fn reverseMixed(n: u64, seed: u64) -> u64 {
    total = seed
    for i in 0..n {
        high = math.fee(i & 127)
        total = total + ((high | i) & 3)
    }
    return total
}

fn shiftFirst(n: u64, seed: u64) -> u64 {
    s = seed
    for i in 0..n { s = s + ((i >> 5) & 7) }
    return s
}

fn feedback(n: u64, seed: u64) -> u64 {
    s = seed
    for i in 0..n { s = s + ((i + s) & 7) }
    return s
}

fn nonzeroStart(lo: u64, hi: u64) -> u64 {
    s = 7
    for i in lo..hi { s = s + (i & 15) }
    return s
}

fn writes(mut data: u8[], n: u64) -> u64 {
    s = 0
    for i in 0..n {
        effect(mut data)
        s = s + (i & 7)
    }
    return s
}

fn twoUpdates(mut data: u8[], n: u64, seed: u64) -> u64 {
    state = seed
    for i in 0..n {
        state = state * 7 + 11
        j = state & 3
        data[j] = (data[j] + 3) & 255
        state = state + data[j]
    }
    return state
}

fn checkGuard(n: u64, size: u64) -> u64 {
    data = heap(size)
    state = 0
    for i in 0..n {
        state = state * 1 + 1
        data[state - 1] = state
    }
    return state
}

fn indexed(mut data: u64[], lo: u64, hi: u64, seed: u64) -> u64 {
    state = seed
    stop = hi
    for i in lo..stop {
        state = state * 65 + 17
        j = (state >> 15) & (data.len - 1)
        data[j] = (data[j] ^ i) + state
        stop = stop - 1
    }
    return state ^ stop
}

fn indexedFeedback(mut data: u64[], lo: u64, hi: u64, seed: u64) -> u64 {
    state = seed
    for i in lo..hi {
        state = state * 65 + 17
        j = (state >> 15) & (data.len - 1)
        data[j] = (data[j] ^ i) + state
        state = state + data[j]
    }
    return state
}

fn indexedGuard(mut words: u64[], mut bytes: u8[], n: u64) -> u64 {
    state = 0
    for i in 0..n {
        state = state * 65 + 17
        words[i] = state
        bytes[i] = state & 255
    }
    return state
}
"""


def source():
    code = [SOURCE]
    for mask in MASKS:
        code.append(f"""
fn masked{mask}(n: u64, seed: u64, step: u64) -> u64 {{
    s = seed
    for i in 0..n {{
        x = (seed + i * step) & {mask}
        s = math.fee(x) + s
    }}
    return s
}}
""")
    for idx, (factor, increment) in enumerate(STEPS):
        code.append(f"""
fn update{idx}(mut data: u8[], lo: u64, hi: u64, seed: u64) -> u64 {{
    state = seed
    total = 0
    for i in lo..hi {{
        state = state * {factor} + {increment}
        j = (state >> 15) & (data.len - 1)
        data[j] = (data[j] + 1) & 255
        total = total + (data[j] ^ state)
    }}
    return total ^ state
}}
""")
    return "".join(code)


def fee(x):
    return 11 if x < 29 else (((5*x + 4) & MAX) // 9)


class LoopTransforms(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (ROOT / ".build").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(prefix="loops-", dir=ROOT / ".build")
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name)
        (cls.work / "math.vel").write_text(MATH)
        cls.program = source()
        (cls.work / "loops.vel").write_text(cls.program)
        subprocess.run([VELA, "asm", "loops.vel", "-o", "loops.s"], cwd=cls.work,
                       timeout=30, check=True)
        subprocess.run(["/usr/bin/clang", "-dynamiclib", "loops.s", "-o", "loops.dylib"],
                       cwd=cls.work, timeout=30, check=True)
        cls.lib = c.CDLL(str(cls.work / "loops.dylib"))
        cls.assembly = (cls.work / "loops.s").read_text()

    def function(self, name, *types):
        fn = getattr(self.lib, name)
        fn.argtypes = types
        fn.restype = U
        return fn

    def test_masked_sums(self):
        for mask in MASKS:
            run = self.function(f"masked{mask}", U, U, U)
            cycle = 1 << mask.bit_length()
            counts = {0, 1, 2, 27, 128, 257, 2049}
            if cycle <= 32768:
                counts.update([cycle - 1, cycle, cycle + 1, cycle*2, cycle*2 + 5])
            for seed, step in [(0, 1), (MAX, MAX), (12345, 70), (MAX-18, 0xabc123ef456)]:
                acc = seed
                previous = 0
                for n in sorted(counts):
                    for i in range(previous, n):
                        acc = (acc + fee((seed + i*step) & mask)) & MAX
                    previous = n
                    self.assertEqual(run(n, seed, step), acc, (mask, n, seed, step))

    def test_period_inference_limits(self):
        # A low-bit mask applied after a shift or a mixed dependency can
        # still depend on high index bits from an earlier masked expression.
        operations = {
            "period": lambda i, s: i & 7,
            "mixed": lambda i, s: (2*i + ((i & 255) >> 6)) & 1,
            "reverseMixed": lambda i, s: (fee(i & 127) | i) & 3,
            "shiftFirst": lambda i, s: (i >> 5) & 7,
            "feedback": lambda i, s: (i + s) & 7,
        }
        for name, term in operations.items():
            run = self.function(name, U, U)
            for n in [0, 1, 3, 5, 28, 29, 63, 64, 65, 128, 255, 256, 257, 4097]:
                for seed in [0, MAX - 1]:
                    acc = seed
                    for i in range(n):
                        acc = (acc + term(i, acc)) & MAX
                    self.assertEqual(run(n, seed), acc, (name, n, seed))

    def test_ranges_and_ordered_effects(self):
        run = self.function("nonzeroStart", U, U)
        for lo, hi in [(0, 0), (11, 3), (3, 1024), (MAX-19, MAX), (1, 25)]:
            self.assertEqual(run(lo, hi), 7 + sum(i & 15 for i in range(lo, hi)))
        choose = self.function("selectCalls", BYTES, U, U)
        writes = self.function("writes", BYTES, U, U)
        for left in [0, 1]:
            data = (c.c_uint8 * 1)(254)
            self.assertEqual(choose(data, 1, left), 255 if left else 0)
            self.assertEqual(data[0], 0, "both arguments must execute exactly once")
        for n in [0, 1, 8, 63, 256, 514]:
            data = (c.c_uint8 * 1)(252)
            self.assertEqual(writes(data, 1, n), sum(i & 7 for i in range(n)))
            self.assertEqual(data[0], (252 + n) & 255)

    def test_induction_and_colliding_stores(self):
        rng = random.Random(7581)
        for idx, (factor, increment) in enumerate(STEPS):
            run = self.function(f"update{idx}", BYTES, U, U, U, U)
            for size in [1, 2, 16, 512]:
                for n in [0, 1, 2, 3, 4, 5, 7, 8, 9, 63, 64, 65, 257, 1025]:
                    lo = rng.randrange(100)
                    seed = rng.getrandbits(64)
                    expected = bytearray(rng.getrandbits(8) for _ in range(size))
                    expected[0] = 255
                    data = (c.c_uint8 * size).from_buffer_copy(expected)
                    x = seed
                    total = 0
                    for _ in range(n):
                        x = (x*factor + increment) & MAX
                        j = (x >> 15) & (size - 1)
                        expected[j] = (expected[j] + 1) & 255
                        total = (total + (expected[j] ^ x)) & MAX
                    actual = run(data, size, lo, lo + n, seed)
                    self.assertEqual(actual, total ^ x, (idx, n, seed, size))
                    self.assertEqual(bytes(data), expected, (idx, n, seed, size))

    def test_induction_with_extra_state_update(self):
        # A memory-dependent second write to state invalidates the shortcut.
        run = self.function("twoUpdates", BYTES, U, U, U)
        for n in [0, 3, 4, 5, 9, 64, 255]:
            x = MAX
            expected = bytearray([10, 255, 7, 0])
            data = (c.c_uint8 * 4).from_buffer_copy(expected)
            for _ in range(n):
                x = (x*7 + 11) & MAX
                j = x & 3
                expected[j] = (expected[j] + 3) & 255
                x = (x + expected[j]) & MAX
            self.assertEqual(run(data, 4, n, MAX), x)
            self.assertEqual(bytes(data), expected)

    def test_indexed_word_collisions(self):
        # stop is captured once. The second version feeds a loaded word back
        # into the recurrence and must retain the ordinary scalar loop.
        for name in ("indexed", "indexedFeedback"):
            run = self.function(name, WORDS, U, U, U, U)
            for size in (1, 2, 16):
                for lo, hi in [(9, 3), (0, 257), *((MAX-n, MAX) for n in range(10))]:
                    expected = [MAX - j for j in range(size)]
                    data = (U * size)(*expected)
                    state = MAX
                    stop = hi
                    for i in range(lo, hi):
                        state = (state * 65 + 17) & MAX
                        j = (state >> 15) & (size - 1)
                        expected[j] = ((expected[j] ^ i) + state) & MAX
                        if name == "indexed":
                            stop -= 1
                        else:
                            state = (state + expected[j]) & MAX
                    actual = run(data, size, lo, hi, MAX)
                    self.assertEqual(actual, state ^ stop if name == "indexed" else state,
                                     (name, size, lo, hi))
                    self.assertEqual(list(data), expected, (name, size, lo, hi))

    def test_indexed_guard_order(self):
        # A byte trap in lane one must precede a word trap in lane two.
        # Within a lane the word store always comes first, including the tail.
        for words, size, n, first in [(1, 0, 2, "byte"), (1, 1, 2, "array"),
                                      (2, 2, 3, "array"), (3, 2, 3, "byte")]:
            (self.work / "probe.vel").write_text(self.program + f"""
fn main() {{
    words = array({words})
    bytes = heap({size})
    print(indexedGuard(mut words, mut bytes, {n}))
}}
""")
            result = subprocess.run([VELA, "run", "probe.vel"], cwd=self.work,
                                    capture_output=True, timeout=30, text=True)
            self.assertEqual(result.returncode, 70, result.stderr)
            self.assertIn(first + " index out of bounds", result.stderr)

    def test_conditional_and_memory_guards(self):
        # Invoke potential traps outside the Python process.
        for n in [3, 4, 5, 8]:
            src = self.program + f"""
fn main() {{
    print(math.safe(12, 0))
    print(math.safe(12, 3))
    print(checkGuard({n}, 4))
}}
"""
            (self.work / "probe.vel").write_text(src)
            result = subprocess.run([VELA, "run", "probe.vel"], cwd=self.work,
                                    capture_output=True, timeout=30, text=True)
            self.assertEqual(result.returncode, 0 if n <= 4 else 70, result.stderr)
            if n > 4:
                self.assertIn("byte index out of bounds", result.stderr)
            else:
                self.assertEqual(result.stdout, f"77\n4\n{n}\n")

    def test_transforms_are_exercised(self):
        # Sanity-check the Darwin arm64 output to avoid accidentally testing
        # scalar fallbacks only. No timing assumptions are needed.
        def body(name):
            return self.assembly.split("\n_" + name + ":\n", 1)[1].split(".globl", 1)[0]
        self.assertNotIn("bl _math.fee", body("masked255"))
        self.assertIn("madd ", body("period"))
        self.assertGreaterEqual(body("update2").count("strb "), 4)
        self.assertGreaterEqual(body("indexed").count("madd "), 2)
        self.assertGreaterEqual(body("indexedGuard").count("strb "), 3)
        self.assertLessEqual(body("indexedFeedback").count("madd "), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
