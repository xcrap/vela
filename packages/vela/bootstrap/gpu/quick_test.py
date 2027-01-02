"""Check the quick version of each kernel against the checked one and the CPU.

quick.vel may leave any thread to the checked version, which shader_test.py
compares with the CPU. So a wrong result can only come from a thread that the
quick version finished. The random kernels walk over arrays with the shapes
that ranges.vel and bounds.vel reason about, and run on the device three ways:
as generated, with the checked version alone, and with a mark for each thread
that the quick version gave up.

    python3 -B quick_test.py Walks.test_random_walks
    python3 -B quick_test.py Walks.test_backward_walks_without_f32
    WALKS=1000 WALK_SEED=5 python3 -B quick_test.py Walks
"""
import itertools
import os
from pathlib import Path
import random
import re
import struct
import subprocess
import tempfile
import unittest

from library_test import Image
from metal import environment, needs_device
import operand_test
import order_test
import trap_order
from shader_test import BOUNDS, DIVIDE, FLOAT, GPU, LONG, RANGE, MIXERS, ROOT, TOP, Comparison, Program, Written, half, rng, run, word

# What only a program with f32 values contains.
REAL = re.compile(r"f32|f64|mixf|parts|\b[xg]\[|\bf\b|\bv_real\b")


def metal(source):
    """The Metal text for a program that is not built."""
    Program.prepare()
    with tempfile.TemporaryDirectory(dir=Program.work.name) as work:
        paths = [Path(work) / f"program.{end}" for end in ("vel", "metal", "s")]
        paths[0].write_text(source)
        run([Program.fixture, *paths])
        return paths[1].read_text()


def flags_of(source):
    """The flags of each kernel in the table of a program that is not built."""
    Program.prepare()
    with tempfile.TemporaryDirectory(dir=Program.work.name) as work:
        paths = [Path(work) / f"program.{end}" for end in ("vel", "metal", "s")]
        paths[0].write_text(source)
        run([Program.fixture, *paths])
        return dict(order_test.flags_of(paths[2].read_bytes()))


def f32(x):
    return struct.unpack("<I", struct.pack("<f", x))[0]


SHAPES = """
fn clamped(at: u64, size: u64) -> u64 {
    if at >= size { return size - 1 }
    return at
}

fn c_right(b: u8[], at: u64[], mut out: u64[]) {
    for i in 0..out.len { out[i] = b[at[i]] >> 60 }
}

fn c_left(b: u8[], at: u64[], mut out: u64[]) {
    for i in 0..out.len { out[i] = (b[at[i]] << 40) & 255 }
}

fn c_divided(b: u8[], at: u64[], mut out: u64[]) {
    for i in 0..out.len { out[i] = (100 / b[at[i] & 3] << 32 & 4294967295) + (100 % b[at[i] & 3] >> 33) }
}

fn c_asked(b: u64[], at: u64[], mut out: u64[]) {
    for i in 0..out.len { if b[at[i]] == 5 { out[i] = 1 } }
}

fn c_askedReal(x: f32[], mut out: u64[]) {
    for i in 0..out.len { if x[i] != f32(0.0) { out[i] = 1 } }
}

fn c_askedFirst(b: u64[], at: u64[], mut out: u64[], mut more: u64[]) {
    for i in 0..out.len {
        if b[at[i]] == 5 { out[i] = 1 } else { if i == 9 { out[i] = 2 } }
        more[i] = i
    }
}

// The index of the store is proved, but finding it may trap.
fn c_placed(b: u64[], at: u64[], mut out: u64[], mut four: u64[]) {
    for i in 0..out.len { if i != 9 { four[b[at[i]] & 3] = 7 } }
}

fn c_placedLoop(b: u64[], at: u64[], mut out: u64[], mut four: u64[]) {
    for i in 0..out.len { for j in 0..2 { four[(b[at[i]] & 1) * 2 + j] = 7 } }
}

fn c_placedByDivision(b: u64[], at: u64[], mut out: u64[], mut four: u64[]) {
    for i in 0..out.len { if i != 9 { four[i / at[i] & 3] = 7 } }
}

fn c_idle(data: u64[], at: u64[], n: u64, mut out: u64[], mut more: u64[]) {
    for i in 0..out.len {
        for j in 0..2 { out[i] = j }
        x = 3
        if at[i] != 7 { x = data[at[i]] }
        for j in 0..n { more[i] = more[i] + x }
        more[i] = i
    }
}

// Here no budget is paid after the loop, which would be a reason for a test.
fn c_known_idle(data: u64[], at: u64[], n: u64, mut out: u64[], mut more: u64[]) {
    for i in 0..out.len {
        for j in 0..2 { out[i] = j }
        x = 3
        if at[i] != 7 { x = data[at[i]] }
        for j in 0..n { more[i] = more[i] + x }
        more[i] = i
    }
}

fn c_product(a: f32[], b: f32[], width: u64, n: u64, mut out: f32[]) {
    for i in 0..n * n {
        y = i / n
        x = i % n
        total = f32(0.0)
        for k in 0..width { total = total + a[y * width + k] * b[k * n + x] }
        out[i] = total
    }
}

fn c_words(a: u32[], b: u32[], width: u64, n: u64, mut out: u32[]) {
    for i in 0..n * n {
        y = i / n
        x = i % n
        total = u32(0)
        for k in 0..width { total = total + a[y * width + k] * b[k * n + x] }
        out[i] = total
    }
}

fn c_rows(a: u32[], n: u64, mut out: u32[]) {
    for i in 0..out.len { out[i] = a[i / n] }
}

fn c_quotient(a: u32[], k: u64, n: u64, mut out: u32[]) {
    for i in 0..out.len { out[i] = a[i / (k / n)] + a[i / n] }
}

// One row, as nested loops have it.
fn c_row(a: f32[], b: f32[], width: u64, n: u64, row: u64, mut out: f32[]) {
    for x in 0..n {
        total = f32(0.0)
        for k in 0..width { total = total + a[row * width + k] * b[k * n + x] }
        out[x] = total
    }
}

fn c_blur(pixels: u8[], width: u64, radius: u64, mut out: u8[]) {
    for x in 0..width {
        sum = 0
        for k in 0..radius + 1 { sum = sum + pixels[clamped(x + k, width)] }
        out[x] = sum / (radius + 1)
    }
}

fn c_level(pixels: u32[], brightness: i64, contrast: i64, mut out: u32[]) {
    for i in 0..pixels.len {
        level = (i64(u64(pixels[i] & u32(255))) - i64(128)) * contrast / i64(256) + i64(128) + brightness
        if level < i64(0) { level = i64(0) }
        if level > i64(255) { level = i64(255) }
        out[i] = u32(u64(level))
    }
}

fn c_weighted(data: u32[], weights: u64[], divisor: i64, mut out: u64[]) {
    for i in 0..out.len {
        sum = i64(0)
        for k in 0..weights.len { sum = sum + i64(u64(data[i + k] & u32(255))) * i64(weights[k]) }
        out[i] = u64(sum / divisor)
    }
}

fn c_attract(x: f32[], mass: f32[], softening: f32, mut ax: f32[]) {
    for i in 0..ax.len {
        xi = x[i]
        sum = f32(0.0)
        for j in 0..x.len {
            dx = x[j] - xi
            square = dx * dx + softening
            sum = sum + dx * (mass[j] / (square * sqrt(square)))
        }
        ax[i] = sum
    }
}

// The product of two fractions of 24 bits needs 48, so a sum that is not
// rounded after the multiplication differs.
fn c_fused(x: f32[], y: f32[], mut out: f32[]) {
    for i in 0..out.len { out[i] = x[i] * x[i] + y[i] * y[i] }
}

// None of these accesses runs past the end, although a bound says it could.
fn c_empty(data: u64[], count: u64, width: u64, mut out: u64[]) {
    for i in 0..out.len {
        sum = 0
        for k in 0..count { sum = sum + data[i * width + k] }
        out[i] = sum
    }
}

fn c_broken(data: u64[], mut out: u64[]) {
    for i in 0..out.len {
        sum = 0
        for k in 0..1000000 {
            if i + k >= data.len { break }
            sum = sum + data[i + k]
        }
        out[i] = sum
    }
}

fn c_guarded(data: u64[], at: u64[], mut out: u64[]) {
    for i in 0..out.len {
        out[i] = 0
        if at[i] < data.len { out[i] = data[at[i]] }
    }
}

fn c_joined(data: u64[], at: u64[], mut out: u64[]) {
    for i in 0..out.len {
        out[i] = 1
        if at[i] < data.len && data[at[i]] > 5 { out[i] = 2 }
        if i + 9 >= data.len || data[i + 9] == 0 { out[i] = out[i] + 4 }
    }
}

fn c_late(data: u64[], n: u64, mut out: u64[], mut kept: u64[]) {
    for i in 0..out.len {
        out[i] = 7
        sum = 0
        for k in 0..n { sum = sum + data[i + k] }
        if sum != 0 { kept[i] = sum }
    }
}
"""


@needs_device()
class Shapes(Comparison):
    @classmethod
    def setUpClass(cls):
        cls.program = Program(SHAPES)

    def check(self, name, values, threads, quick=True):
        """Equal to the CPU, and by the quick version in every thread unless quick is False."""
        faults, got = self.program.on_device(name, values, threads)
        self.assertEqual(set(faults), {0}, name)
        for x, y in zip(got, self.program.on_cpu(name, values)):
            self.assertEqual(x, y, name)
        left = self.program.unfinished(name, values, threads)
        self.assertEqual(left, 0 if quick else threads, f"{name}: threads left to the checked version")

    def test_common_shapes_need_no_second_start(self):
        def reals(n, low=-9.0, high=9.0): return [f32(rng.uniform(low, high)) for _ in range(n)]
        self.check("c_product", [reals(20 * 30), reals(30 * 20), 30, 20, [0] * 400], 400)
        self.check("c_row", [reals(20 * 30), reals(30 * 20), 30, 20, 19, [0] * 20], 20)
        pixels = [rng.randrange(256) for _ in range(500)]
        self.check("c_blur", [pixels, 500, 8, [0] * 500], 500)
        self.check("c_blur", [pixels, 500, 0, [0] * 500], 500)
        colors = [rng.getrandbits(32) for _ in range(500)]
        for brightness, contrast in ((0, 256), (-30 & TOP, 300), (400, -1000 & TOP)):
            self.check("c_level", [colors, brightness, contrast, [0] * 500], 500)
        weights = [rng.randrange(-60, 60) & TOP for _ in range(9)]
        for divisor in (1, 7, -5 & TOP, TOP):
            self.check("c_weighted", [colors, weights, divisor, [0] * 480], 480)
        self.check("c_attract", [reals(300), reals(300, 1, 2), f32(0.05), [0] * 300], 300)
        self.check("c_fused", [reals(5000), reals(5000), [0] * 5000], 5000)

    def test_rows_of_a_flat_loop(self):
        """Its start divides the last index by n, so exact lengths are enough."""
        words = [rng.getrandbits(32) for _ in range(600)]
        for width, n in ((30, 20), (600, 1), (1, 20)):
            self.check("c_words", [words[:n * width], words[:width * n], width, n, [0] * n * n], n * n)
        for n in (1, 7, 499, 500, 2**30):
            self.check("c_rows", [words[:499 // n + 1], n, [0] * 500], 500)
        # Too large for the quick version, but right.
        self.check("c_rows", [words, 2**63 + 5, [0] * 500], 500, quick=False)
        # One element too few, and no rows at all.
        faults, _ = self.program.on_device("c_rows", [words[:71], 7, [0] * 500], 500)
        self.assertEqual(faults, [0] * 497 + [BOUNDS] * 3)
        faults, _ = self.program.on_device("c_rows", [words, 0, [0] * 500], 500)
        self.assertEqual(faults, [DIVIDE] * 500)
        # A divisor that is a quotient itself. Metal's compiler once forgot the
        # test for zero in front of such a division.
        for k, n in ((70, 7), (7, 7), (2**30, 1)):
            self.check("c_quotient", [words[:500], k, n, [0] * 500], 500)
        for k, n in ((70, 0), (0, 0), (6, 7), (0, 7)):
            faults, _ = self.program.on_device("c_quotient", [words[:500], k, n, [0] * 500], 500)
            self.assertEqual(faults, [DIVIDE] * 500, (k, n))

    def test_multiplication_and_addition_round_separately(self):
        x, y = [f32(rng.uniform(1, 2)) for _ in range(3000)], [f32(rng.uniform(1, 2)) for _ in range(3000)]
        faults, (got,) = self.program.on_device("c_fused", [x, y, [0] * 3000], 3000)
        real = [struct.unpack("<f", struct.pack("<I", w))[0] for w in x + y]
        twice = [f32(struct.unpack("<f", struct.pack("<I", f32(p * p)))[0] + struct.unpack("<f", struct.pack("<I", f32(q * q)))[0])
                 for p, q in zip(real, real[3000:])]
        self.assertEqual(got, twice)
        # A fused sum would differ in many of these places.
        once = [f32(struct.unpack("<f", struct.pack("<I", f32(p * p)))[0] + q * q) for p, q in zip(real, real[3000:])]
        self.assertGreater(sum(1 for p, q in zip(twice, once) if p != q), 300)

    def test_bounds_that_the_loop_never_reaches(self):
        data = [word() for _ in range(100)]
        # Without iterations no index counts, and the bound says so or the checked version does.
        for count, width, n in ((0, 50, 40), (1, 1, 100), (0, TOP, 100), (3, 1, 98)):
            values = [data, count, width, [5] * n]
            faults, got = self.program.on_device("c_empty", values, n)
            self.assertEqual((set(faults), got), ({0}, self.program.on_cpu("c_empty", values)))
        self.check("c_broken", [data, [0] * 90], 90)
        places = [rng.choice((rng.randrange(100), 100, 2**32, 2**32 + 1, TOP)) for _ in range(300)]
        values = [data, places, [0] * 300]
        faults, got = self.program.on_device("c_guarded", values, 300)
        self.assertEqual((set(faults), got), ({0}, self.program.on_cpu("c_guarded", values)))

    def test_conditions_that_guard_their_right_side(self):
        data = [rng.randrange(10) for _ in range(100)]
        places = [rng.choice((rng.randrange(100), 99, 100, 2**32, TOP)) for _ in range(100)]
        self.check("c_joined", [data, places, [0] * 100], 100)

    def test_last_element_and_one_past_it(self):
        data = [1] * 100
        for n, width in ((100, 1), (50, 2), (34, 3)):
            size = (n - 1) * width + 1
            self.check("c_empty", [data[:size], 1, width, [0] * n], n)
            faults, (got,) = self.program.on_device("c_empty", [data[:size - 1], 1, width, [0] * n], n)
            self.assertEqual(faults, [0] * (n - 1) + [BOUNDS])
            self.assertEqual(got, [1] * (n - 1) + [0])

    def test_numbers_beyond_32_bits(self):
        # Each product wraps in 64 bits on the CPU and would be small in 32.
        for width in (2**32, 2**32 + 1, 2**61, TOP):
            faults, _ = self.program.on_device("c_empty", [[1] * 100, 2, width, [0] * 9], 9)
            self.assertEqual(faults, [0] + [BOUNDS if (i * width + 1) % 2**64 >= 100 or i * width % 2**64 >= 100 else 0 for i in range(1, 9)])
        for values in ([[255] * 300, [2**40, 2**62, 1], 3], [[255] * 300, [TOP, 65537, 2**31], 2**33], [[255] * 300, [65536, 2**32 + 1, 0], 1]):
            self.check("c_weighted", [*values, [0] * 200], 200, quick=False)
        self.check("c_level", [[200] * 50, 2**40, 2**50, [0] * 50], 50, quick=False)

    def test_a_condition_may_trap_even_if_its_branch_is_skipped(self):
        b, at = [5, 6], [0, 2, 1]
        faults, (out,) = self.program.on_device("c_asked", [b, at, [9] * 3], 3)
        self.assertEqual((faults, out), ([0, BOUNDS, 0], [1, 9, 9]))
        faults, (out, more) = self.program.on_device("c_askedFirst", [b, at, [9] * 3, [8] * 3], 3)
        self.assertEqual((faults, out, more), ([0, BOUNDS, 0], [1, 9, 9], [0, 8, 2]))
        # The device takes the subnormal number in the middle for zero.
        faults, (out,) = self.program.on_device("c_askedReal", [[f32(2.0), 1, 0], [9] * 3], 3)
        self.assertEqual((faults, out), ([0, FLOAT, 0], [1, 9, 9]))

    def test_finding_the_place_of_a_store_may_trap(self):
        # A thread that stores anyway would do so in element 0.
        for name, b, at, fault, want in (("c_placed", [1, 2], [0, 5, 1], BOUNDS, [0, 7, 7, 0]), ("c_placedLoop", [1, 1], [0, 5, 1], BOUNDS, [0, 0, 7, 7]),
                                         ("c_placedByDivision", [1, 1], [1, 0, 1], DIVIDE, [7, 0, 7, 0])):
            with self.subTest(name):
                faults, (_, four) = self.program.on_device(name, [b, at, [0] * 3, [0] * 4], 3)
                self.assertEqual((faults, four), ([0, fault, 0], want))

    def test_a_value_shifted_out_may_still_trap(self):
        for name, at, fault in (("c_right", [0, 4, 1], BOUNDS), ("c_left", [0, 4, 1], BOUNDS), ("c_divided", [0, 2, 1], DIVIDE)):
            with self.subTest(name):
                faults, (out,) = self.program.on_device(name, [[200, 5, 0, 3], at, [9] * 3], 3)
                self.assertEqual(faults, [0, fault, 0])
                self.assertEqual(out, [0, 9, 0])

    def test_a_loop_that_never_runs_tests_nothing(self):
        for name, n in itertools.product(("c_idle", "c_known_idle"), (0, 3)):
            with self.subTest(name, n=n):
                faults, (out, more) = self.program.on_device(name, [[1, 2], [0, 1, 7, 2], n, [0] * 4, [9] * 4], 4)
                self.assertEqual(faults, [0, 0, 0, BOUNDS])
                self.assertEqual(more, [0, 1, 2, 9])

    def test_a_trap_after_a_store_is_reported(self):
        data = [1] * 50
        faults, (out, kept) = self.program.on_device("c_late", [data, 3, [0] * 60, [9] * 60], 60)
        self.assertEqual(faults, [0] * 48 + [BOUNDS] * 12)
        self.assertEqual(kept, [3] * 48 + [9] * 12)
        self.assertEqual(out[:48], [7] * 48)


FACTS = """
fn c_rows(data: u64[], count: u64, width: u64, mut out: u64[]) {
    for i in 0..out.len {
        sum = 0
        for k in 0..count { sum = sum + data[i * width + k] }
        out[i] = sum
    }
}

fn c_wrapped(data: u64[], radius: u64, mut out: u64[]) {
    for i in 0..out.len { out[i] = data[(i + 4 - radius) >> 60] }
}

fn c_known_total(data: u8[], mut out: u64[]) {
    for i in 0..out.len {
        sum = 0
        for k in 0..data.len { sum = sum + data[k] }
        out[i] = sum
    }
}

fn c_scaled(data: u32[], factor: i64, mut out: u64[]) {
    for i in 0..out.len { out[i] = u64(i64(u64(data[i] & u32(255))) * factor / i64(256)) }
}

fn c_weighed(data: u32[], weights: u64[], mut out: u64[]) {
    for i in 0..out.len { out[i] = u64(i64(u64(data[i] & u32(255))) * i64(weights[i]) / i64(256)) }
}

fn c_chosen(data: u64[], at: u64[], mut out: u64[]) {
    for i in 0..out.len {
        x = 3
        if at[i] != 7 { x = data[at[i]] }
        out[i] = x
    }
}

fn c_ratio(data: u64[], by: u64[], mut out: u64[]) {
    for i in 0..out.len { out[i] = data[i] / by[i] }
}

fn c_narrow(data: u64[], mut out: u32[]) {
    for i in 0..out.len { out[i] = u32(data[i]) }
}

fn c_byte(data: u64[], mut out: u8[]) {
    for i in 0..out.len { out[i] = data[i] }
}

fn c_squares(x: f32[], mut out: f32[]) {
    for i in 0..out.len { out[i] = x[i] * x[i] }
}

fn c_shares(x: f32[], y: f32[], mut out: f32[]) {
    for i in 0..out.len { out[i] = x[i] / y[i] }
}

fn c_raised(x: f32[], mut out: f32[]) {
    for i in 0..out.len { out[i] = x[i] + f32(1.0) }
}
"""
LIMIT = 1 << 30


@needs_device()
class Facts(Comparison):
    """README.md lists the facts that the quick version relies on. Each test
    removes the code that settles one, and the result must then be wrong. A
    fact that could be dropped unnoticed is either untested or unnecessary."""
    @classmethod
    def setUpClass(cls):
        cls.program = Program(FACTS)
        cls.source = cls.program.metal.read_text()

    def needed(self, name, values, threads, pattern, wrong, words=None):
        """wrong lists the threads that trap. Without one, words or the CPU give the expected result."""
        part = re.search(pattern, self.source[self.source.index(f"// {name}, with one test"):])
        part = part or re.search(pattern, self.source)
        self.assertIsNotNone(part, f"{pattern} is not in the source")
        faults, got = self.program.on_device(name, values, threads)
        self.assertEqual([i for i, f in enumerate(faults) if f], wrong)
        if not wrong:
            self.assertEqual(got, words or self.program.on_cpu(name, values))
        try:
            dropped = self.program.on_device(name, values, threads, version=["without", part.group()])
        except AssertionError as error:
            # An index far outside may stop the device instead.
            self.assertNotIn("error:", str(error))
            self.assertNotIn("no such part", str(error))
            return
        self.assertNotEqual(dropped, (faults, got), f"{name} does not need {part.group()}")

    def test_sizes_fit_32_bits(self):
        # 8 * 2^61 wraps to zero, so the test of the largest index passes.
        self.needed("c_rows", [[1] * 100, 1, 2**61, [0] * 9], 9, rf"if \(wide_width > {LIMIT}ul\) return false;", list(range(1, 8)))

    def test_largest_index(self):
        self.needed("c_rows", [[1] * 98, 1, 2, [0] * 50], 50, r"if \(\(.*>= len_data\) return false;", [49])

    def test_differences_do_not_wrap(self):
        self.needed("c_wrapped", [list(range(50, 66)), 6, [0] * 9], 9, r"if \(4ul < wide_radius\) return false;", [])

    def test_sums_fit_32_bits(self):
        self.needed("c_known_total", [[255] * 17_000_000, [0]], 1, r"if \(len_data > 16777216ul\) return false;", [], [[255 * 17_000_000]])

    def test_signed_arguments_are_small(self):
        self.needed("c_scaled", [[200] * 9, 2**32 + 256, [0] * 9], 9, r"if \(args\[\d\] \+ 1048576ul > 2097152ul\) return false;", [])

    def test_signed_elements_are_small(self):
        self.needed("c_weighed", [[200] * 9, [2**32 + 256] * 9, [0] * 9], 9, r"if \(n \+ 65536ul > 131072ul\) \{.*\}", [])

    def test_index_behind_a_condition(self):
        self.needed("c_chosen", [[1] * 90, [7, 89, 90, 91], [0] * 4], 4, r"if \(i >= size\) \{.*\}", [2, 3])

    def test_divisor(self):
        self.needed("c_ratio", [[9] * 4, [1, 0, 3, 0], [0] * 4], 4, r"if \(b == 0\) \{.*\}", [1, 3])
        self.needed("c_shares", [[f32(1)] * 3, [f32(2), 0, 0x80000000], [0] * 3], 3, r"if \(y == 0.0f\) \{.*\}", [1, 2])

    def test_narrowing(self):
        self.needed("c_narrow", [[1, 2**32 - 1, 2**32], [0] * 3], 3, r"if \(n >> 32 != 0\) trap \|= 4u;", [2])
        self.needed("c_byte", [[1, 255, 256], [0] * 3], 3, r"if \(value\d > 255\w*\) trap \|= 4u;", [2])

    def test_no_subnormal_numbers(self):
        # Their square is subnormal, and the device would store zero.
        self.needed("c_squares", [[f32(3), 0x1c800000, 0], [0] * 3], 3, r"low < vela_enough \|\| ", [1])

    def test_no_bits_of_a_nan(self):
        # The CPU keeps the payload.
        self.needed("c_raised", [[f32(3), 0x7fc01234], [0] * 2], 2, r" \|\| value\d != value\d", [1])


STEPS = """
fn scale(mut a: u32[], factor: i64) {
    for i in 0..a.len { a[i] = u32(u64(i64(u64(a[i] & u32(255))) * factor / i64(256)) & 0xffffffff) }
}

fn spread(a: u32[], mut b: u64[]) {
    for i in 0..b.len { b[i] = b[i] * 31 + u64(a[i]) + 1 }
}

fn soften(mut x: f32[], y: f32[]) {
    for i in 0..x.len { x[i] = x[i] * f32(0.5) + y[i] * y[i] }
}

fn gather(x: f32[], mut b: u64[]) {
    for i in 0..b.len { b[i] = b[i] * 31 + u64(f32Bits(x[i])) }
}

fn integers(mut a: u32[], mut b: u64[], steps: u64, at: u64, large: u64) {
    for step in 0..steps {
        factor = i64(300 + step)
        if step == at { factor = i64(300 + large) }
        scale(mut a, factor)
        spread(a, mut b)
    }
}

// The square of 2^-60 is normal, but too small for the quick version.
fn reals(mut x: f32[], y: f32[], z: f32[], mut b: u64[], steps: u64, at: u64) {
    for step in 0..steps {
        if step == at { soften(mut x, z) } else { soften(mut x, y) }
        gather(x, mut b)
    }
}

fn number(s: string) -> u64 {
    n = 0
    for c in s { n = n * 10 + c - 48 }
    return n
}

fn main() {
    n = 50000
    at = number(arg(2))
    a = u32s(n)
    b = array(n)
    x = f32s(n)
    y = f32s(n)
    z = f32s(n)
    for i in 0..n {
        a[i] = u32((i * 7919) & 255)
        x[i] = f32(f64(i % 100)) * f32(0.25)
        y[i] = f32(f64(i % 37)) * f32(0.125)
        z[i] = y[i]
        if i % 1000 == 77 { z[i] = f32FromBits(u32(0x21800000)) }
    }
    if arg(1) == "integers" { integers(mut a, mut b, 9, at, 1 << 32) }
    if arg(1) == "reals" { reals(mut x, y, z, mut b, 9, at) }
    sum = 0
    for i in 0..n { sum = (sum ^ b[i]) * 1099511628211 + (sum >> 47) }
    print(sum)
}
"""


# A weight counts 74 operations, with the load of an element and its own.
STARTS = """
fn c_late(data: u32[], weights: u64[], mut out: u64[]) {
    for i in 0..out.len {
        sum = i64(0)
        for k in 0..weights.len { sum = sum + i64(u64(data[i + k] & u32(255))) * i64(weights[k]) }
        out[i] = u64(sum)
    }
}

fn c_turns(steps: u64[], mut out: u64[]) {
    for i in 0..out.len {
        x = i
        n = 0
        while n < steps[i] {
            x = x * 5 + 1
            n = n + 1
        }
        out[i] = x
    }
}

fn c_reached(data: u64[], at: u64[], by: u64[], mut out: u64[]) {
    for i in 0..out.len {
        sum = 0
        for k in 0..4 { sum = sum + data[at[i]] / by[i] }
        out[i] = sum
    }
}
"""


# Each operation alone and in the chains that real loops contain. The names
# appear in the table of f32 operations in semantics.md.
REALS = {
    "load": ("x[i] + y[i] * f32(0.0)", "f32"),
    "copy": ("x[i]", "f32"),
    "copyNegated": ("-x[i]", "f32"),
    "widened": ("f32(f64(x[i]))", "f32"),
    "negate": ("-(x[i] * y[i])", "f32"),
    "add": ("x[i] + y[i]", "f32"),
    "subtract": ("x[i] - y[i]", "f32"),
    "multiply": ("x[i] * y[i]", "f32"),
    "square": ("x[i] * x[i] + y[i]", "f32"),
    "divide": ("x[i] / y[i]", "f32"),
    "root": ("f32(sqrt(f64(x[i]))) + y[i]", "f32"),
    "squareOfDifference": ("(x[i] - y[i]) * (x[i] - y[i])", "f32"),
    "productOfSums": ("(x[i] + y[i]) * (x[i] - y[i])", "f32"),
    "threeFactors": ("x[i] * y[i] * x[i] * y[i]", "f32"),
    "literals": ("x[i] * f32(0.1) + y[i] * f32(0.000001) + f32(1.5)", "f32"),
    "throughDoubles": ("f32(f64(x[i]) * f64(y[i])) + f32(f64(x[i]) + f64(y[i]))", "f32"),
    "integers": ("f32(f64(u64(f32Bits(x[i])))) * y[i] + f32(f64(i64(i) - i64(700)))", "f32"),
    "bits": ("f32Bits(x[i] * y[i])", "u32"),
    "less": ("x[i] * y[i] < y[i]", "bool"),
    "lessEqual": ("x[i] + y[i] <= y[i]", "bool"),
    "greater": ("x[i] - y[i] > y[i] * y[i]", "bool"),
    "greaterEqual": ("x[i] >= y[i]", "bool"),
    "equal": ("x[i] * y[i] == y[i] * y[i]", "bool"),
    "notEqual": ("x[i] != y[i]", "bool"),
    "notLess": ("!(x[i] < y[i])", "bool"),
    "apart": ("x[i] < y[i] || x[i] > y[i]", "bool"),
    "notApart": ("!(x[i] < y[i]) && !(x[i] > y[i])", "bool"),
    "toWord": ("u64(f64(x[i] * y[i]))", "u64"),
    "toSigned": ("u64(i64(f64(x[i] + y[i])))", "u64"),
}


def reals_source():
    source = ""
    for name, (value, kind) in REALS.items():
        store = {"f32": f"kept[i] = {value}", "u32": f"out[i] = {value}", "u64": f"out[i] = u32({value} & 0xffffffff) ^ u32({value} >> 32)",
                 "bool": f"if {value} {{ out[i] = u32(1) }} else {{ out[i] = u32(0) }}"}[kind]
        source += f"fn c_{name}(x: f32[], y: f32[], mut kept: f32[], mut out: u32[]) {{\n    for i in 0..out.len {{ {store} }}\n}}\n"
    return source + """
fn soft(x: f32, y: f32) -> f32 {
    if x < y { return x * y }
    return x + y
}
fn c_steps(x: f32[], y: f32[], mut kept: f32[], mut out: u32[]) {
    for i in 0..out.len {
        sum = f32(0.0)
        last = y[i]
        for j in 0..5 {
            if last > x[i] { last = last * f32(0.5) } else { sum = sum + last * x[i] }
            sum = sum + soft(last, x[i])
        }
        kept[i] = sum
        out[i] = f32Bits(last)
    }
}
fn c_fading(x: f32[], y: f32[], mut kept: f32[], mut out: u32[]) {
    for i in 0..out.len {
        last = x[i]
        for j in 0..90 { if last > y[i] { last = last * f32(0.5) } }
        kept[i] = last
        out[i] = u32(0)
    }
}
fn c_either(x: f32[], y: f32[], mut kept: f32[], mut out: u32[]) {
    for i in 0..out.len {
        one = x[i]
        if x[i] > y[i] { one = x[i] * y[i] }
        kept[i] = one * one
        out[i] = u32(0)
    }
}
"""

PICKED = """
fn picked(first: bool, x: f32, y: f32) -> f32 {
    if first { return x }
    return y
}
"""
# What a compiler likes to rewrite, although a NaN, an infinity, -0 or the
# rounding then gives something else. Both versions must keep them.
REWRITES = {
    **{f"compared{i}": text for i, text in enumerate((
        "x[i] < y[i] || x[i] > y[i]", "!(x[i] < y[i] || x[i] > y[i])", "!(x[i] < y[i]) && !(x[i] > y[i])", "x[i] <= y[i] && x[i] >= y[i]",
        "x[i] <= y[i] || x[i] >= y[i]", "x[i] < y[i] || x[i] >= y[i]", "x[i] < y[i] || x[i] == y[i]", "x[i] < y[i] && x[i] > y[i]",
        "x[i] <= y[i] && x[i] != y[i]", "x[i] != y[i] || x[i] < y[i]", "x[i] < f32(0.0) || x[i] > f32(0.0)", "x[i] - y[i] == f32(0.0)",
        "!(x[i] >= y[i])", "x[i] == x[i]", "x[i] != x[i]", "x[i] * y[i] < f32(0.0) || x[i] * y[i] > f32(0.0)"))},
    "least": "picked(x[i] < y[i], x[i], y[i])", "leastEqual": "picked(x[i] <= y[i], x[i], y[i])",
    "most": "picked(x[i] > y[i], x[i], y[i])", "mostEqual": "picked(x[i] >= y[i], x[i], y[i])", "either": "picked(x[i] == y[i], x[i], y[i])",
    "size": "picked(x[i] < f32(0.0), -x[i], x[i])", "sizeEqual": "picked(x[i] <= f32(0.0), -x[i], x[i])", "positive": "picked(x[i] < f32(0.0), f32(0.0), x[i])",
    "clamped": "picked(picked(x[i] > f32(0.0), x[i], f32(0.0)) < f32(1.0), x[i], f32(1.0))",
    "plusZero": "x[i] + f32(0.0)", "minusZero": "x[i] - f32(0.0)", "zeroMinus": "f32(0.0) - x[i]", "negatedDifference": "-(x[i] - y[i])", "negatedSum": "-(x[i] + y[i])",
    "timesOne": "x[i] * f32(1.0)", "timesZero": "x[i] * f32(0.0)", "timesMinusOne": "x[i] * f32(-1.0)", "minusItself": "x[i] - x[i]", "byItself": "x[i] / x[i]",
    "thereAndBack": "x[i] + y[i] - y[i]", "upAndDown": "x[i] * y[i] / y[i]", "third": "x[i] / f32(3.0)", "tenth": "x[i] / f32(10.0)", "quarter": "x[i] / f32(4.0)",
    "commonFactor": "x[i] * f32(3.0) + x[i] * f32(5.0)", "literalsLast": "x[i] + f32(0.1) + f32(0.2)", "literalFactors": "x[i] * f32(0.1) * f32(10.0)",
    "rootOfSquare": "f32(sqrt(f64(x[i] * x[i])))", "squareOfRoot": "f32(sqrt(f64(x[i]))) * f32(sqrt(f64(x[i])))", "inverse": "f32(1.0) / (f32(1.0) / x[i])",
}


# For each row of the table in semantics.md a mistake in the quick version, as a
# part of its text and what takes its place. X and Y stand for the two elements.
NORMAL = ("vela_enough = 0x4bffffffu", "vela_enough = 0x00ffffffu")  # every number that is not subnormal
PLANTED = {
    "load": ("low = min(low, vela_rank(x)); return x;", "return x;"),
    "copy": ("const uint value1 = v_x[v_i ^ zero];", "const uint value1 = as_type<uint>(as_type<float>(v_x[v_i ^ zero]) + 0.0f);"),
    "copyNegated": ("v_x[v_i ^ zero] ^ 0x80000000u", "as_type<uint>(0.0f - as_type<float>(v_x[v_i ^ zero]))"),
    "negate": ("-(X * Y)", "0.0f - (X * Y)"),
    "multiply": NORMAL, "add": NORMAL, "subtract": NORMAL,
    "threeFactors": ("vela_kept(vela_kept(X * Y, low) * X, low)", "((X * Y) * X)"),
    "squareOfDifference": ("vela_kept(X - Y, low)", "(X - Y)"),
    "divide": ("low = min(low, x == 0.0f ? ~0u : as_type<uint>(r) << 1);", ""),
    "root": ("precise::sqrt(X)", "(1.0f / precise::rsqrt(X))"),
    "integers": ("float(v_x[v_i ^ zero])", "float(int(v_x[v_i ^ zero]))"),
    "literals": ("as_type<float>(0x3dcccccdu)", "as_type<float>(0x3dccccccu)"),
    "throughDoubles": ("(X * Y) + (X + Y)", "fma(X, Y, X + Y)"),
    "apart": ("if (x != x) low = 0u;\n    return x;", "return x;"), "notApart": ("if (x != x) low = 0u;\n    return x;", "return x;"),
    "less": ("vela_sure(X * Y, low) < ", "vela_sure(X * Y, low) <= "), "lessEqual": ("vela_sure(X + Y, low) <= ", "vela_sure(X + Y, low) < "),
    "greater": ("vela_sure(X - Y, low) > ", "vela_sure(X - Y, low) >= "), "greaterEqual": ("vela_sure(X, low) >= ", "vela_sure(X, low) > "),
    "equal": ("vela_sure(X * Y, low) == ", "vela_sure(X * Y, low) >= "), "notEqual": ("vela_sure(X, low) != ", "vela_sure(X, low) < "),
    "notLess": ("!(vela_sure(X, low) < ", "!(vela_sure(X, low) <= "),
    "toWord": ("vela_ulong(as_type<uint>(X * Y))", "ulong(vela_long(as_type<uint>(X * Y)))"),
    "toSigned": ("vela_long(as_type<uint>(X + Y))", "long(vela_ulong(as_type<uint>(X + Y)))"),
    "bits": ("if (x != x) low = 0u;", ""),
    "square": (" || value1 != value1) return false;", ") return false;"),
    "fading": ("low = min(low, vela_rank(v_last));", ""),
    "either": ("low = min(low, vela_rank(v_one));", ""),
}


@needs_device()
class Reals(Comparison):
    """Every f32 operation on all pairs of numbers at an edge, bit for bit."""
    @classmethod
    def setUpClass(cls):
        cls.program = Program(reals_source() + PICKED + "".join(
            f"fn c_keeps_{name}(x: f32[], y: f32[], mut kept: f32[], mut out: u32[]) {{\n    for i in 0..out.len {{ {code} }}\n}}\n"
            for name, value in REWRITES.items()
            for code in [f"if {value} {{ out[i] = u32(1) }} else {{ out[i] = u32(2) }}" if name.startswith("compared") else f"kept[i] = {value}"]))

    def edges(self):
        sizes = [0x25800000, 0x25ffffff, 0x26000000, 0x26000001, 0x267fffff,  # around 2^-51
                 0x00800000, 0x00800001, 0x00ffffff, 0x01000000, 0x1f800000, 0x20000000, 0x33800000,  # 2^-126, 2^-64, 2^-63, 2^-24
                 f32(1), f32(1) + 1, f32(1) - 1, f32(2.5), f32(0.1), f32(3), f32(16777216), f32(1e10), 0x5f000000, 0x5f800000, 0x7f000000, 0x7f7fffff]
        usual = [f32(rng.uniform(1, 2) * 2.0 ** rng.randrange(-8, 9)) for _ in range(10)]
        odd = [0, 0x7f800000]
        never = [1, 0x007fffff, 0x00400000, 0x7fc00000, 0x7fc12345, 0x7f800001]
        edges = [w | sign for w in sizes + usual + odd + never for sign in (0, 0x80000000)]
        plain = {w | sign for w in usual for sign in (0, 0x80000000)}
        return [(x, y) for x in edges for y in edges], plain

    def results(self, name, pairs, version=None):
        """The faults, and the pairs whose result has other bits than on the CPU."""
        n = len(pairs)
        values = [[x for x, _ in pairs], [y for _, y in pairs], [0] * n, [0] * n]
        faults, got = self.program.on_device(f"c_{name}", values, n, version=version)
        want = self.program.on_cpu(f"c_{name}", values)
        return faults, [(hex(x), hex(y), hex(got[0][i]), hex(want[0][i]), got[1][i], want[1][i]) for i, (x, y) in enumerate(pairs)
                        if faults[i] == 0 and (got[0][i], got[1][i]) != (want[0][i], want[1][i])]

    def test_operations_at_their_edges(self):
        pairs, plain = self.edges()
        # A root of a negative number is a NaN, and nothing positive gets below one by halves.
        signs = {"root": 0, "fading": 1}
        for name in [*REALS, "steps", "fading", "either"]:
            with self.subTest(name):
                # A division by zero stops the CPU. Facts.test_divisor has it.
                mine = [p for p in pairs if name != "divide" or p[1] << 1 & 0xffffffff]
                faults, wrong = self.results(name, mine)
                reasons, _ = self.results(name, mine, "reasons")
                self.assertEqual(wrong, [], f"{name}: x, y, stored, expected")
                # It gives up only where the checked version does as well. Half
                # of the roots are NaN.
                self.assertEqual([(hex(x), hex(y)) for i, (x, y) in enumerate(mine) if faults[i] and not reasons[i]], [])
                self.assertLess(sum(1 for f in faults if f), len(mine) * 2 // 3)
                few = [p for p in mine if p[0] in plain and p[1] in plain and not (name in signs and p[signs[name]] >> 31)]
                inputs = [[x for x, _ in few], [y for _, y in few], [0] * len(few), [0] * len(few)]
                self.assertEqual(self.program.unfinished(f"c_{name}", inputs, len(few)), 0, f"{name} does not use the quick version")

    def test_tempting_rewrites(self):
        pairs, _ = self.edges()
        for name in REWRITES:
            mine = [p for p in pairs if name not in ("upAndDown", "byItself", "inverse") or p[name == "upAndDown"] << 1 & 0xffffffff]
            if name == "inverse": mine = [p for p in mine if p[0] & 0x7fffffff != 0x7f800000]  # It divides by 1 / x.
            for version in (None, "checked"):
                with self.subTest(name, version=version or "quick"):
                    faults, wrong = self.results(f"keeps_{name}", mine, version)
                    self.assertEqual(wrong, [], "x, y, stored, expected")
                    self.assertIn(0, faults)

    def test_a_mistake_in_any_operation_is_noticed(self):
        pairs, _ = self.edges()
        text = self.program.metal.read_text()
        for name, change in PLANTED.items():
            with self.subTest(name):
                part, other = (t.replace("X", "vela_kept(v_x[v_i ^ zero], low)").replace("Y", "vela_kept(v_y[v_i ^ zero], low)") for t in change)
                self.assertIn(part, text)
                mine = [p for p in pairs if name != "divide" or p[1] << 1 & 0xffffffff]
                self.assertNotEqual(self.results(name, mine, ["without", part, other])[1], [])

    def test_each_row_has_a_kernel_and_a_mistake(self):
        table = (GPU / "semantics.md").read_text().split("## `f32` in the quick version\n")[1].split("\n## ")[0]
        rows = [line.strip("| ").split(" | ") for line in table.splitlines() if line.startswith("| ")][2:]
        self.assertGreater(len(rows), 14)
        named = [re.findall(r"`(\w+)`", row[-1]) for row in rows]
        for row, kernels in zip(rows, named):
            self.assertTrue(set(kernels) & set(PLANTED), row[0])
        self.assertEqual({name for kernels in named for name in kernels}, {*REALS, "steps", "fading", "either"})


class Starts(unittest.TestCase):
    """Which threads start over, and what that may cost."""
    @classmethod
    def setUpClass(cls):
        cls.program = Program(STARTS)

    def outcome(self, name, values, threads):
        faults, got = self.program.on_device(name, values, threads)
        return faults, got, self.program.unfinished(name, values, threads)

    def test_a_certain_fault_goes_straight_to_the_bridge(self):
        at, by = [0, 9, 1, 2, 200], [1, 1, 0, 3, 7]
        faults, (out,), again = self.outcome("c_reached", [[50, 60, 70], at, by, [8] * 5], 5)
        self.assertEqual((faults, out, again), ([0, BOUNDS, DIVIDE, 0, BOUNDS], [200, 8, 8, 92, 8], 0))

    def test_a_long_iteration_goes_straight_to_the_bridge(self):
        steps = [10, 1_000_000, 0, 1_000_000, 1000]
        faults, (out,), again = self.outcome("c_turns", [steps, [7] * 5], 5)
        self.assertEqual((faults, again), ([0, LONG, 0, LONG, 0], 0))
        self.assertEqual(out[1::2], [7, 7])
        want, = self.program.on_cpu("c_turns", [[n if n <= 1000 else 0 for n in steps], [7] * 5])
        self.assertEqual(out[::2], want[::2])

    def test_both_versions_share_one_budget(self):
        threads = 40
        def run(weights):
            return self.outcome("c_late", [[i % 251 for i in range(len(weights) + threads)], weights, [7] * threads], threads)
        # A third of the budget is enough for both, two thirds only for one.
        for count, fits in ((19_000, True), (38_000, False)):
            weights = [k % 9 for k in range(count)]
            values = [[i % 251 for i in range(count + threads)], weights, [7] * threads]
            faults, got, again = run(weights)
            self.assertEqual((set(faults), again), ({0}, 0), count)
            self.assertEqual(got, self.program.on_cpu("c_late", values))
            weights[-1] = 1 << 40
            faults, got, again = run(weights)
            self.assertEqual((set(faults), again), ({0} if fits else {LONG}, threads), count)
            self.assertEqual(got, self.program.on_cpu("c_late", values) if fits else [[7] * threads])


@needs_device()
class Steps(unittest.TestCase):
    """Kernels of a batch follow each other without a pause. Where the quick
    version gives up, the thread finishes its work with the checked version,
    so the next kernel finds complete arrays."""
    def test_giving_up_in_a_batch(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "steps.vel"
            source.write_text(STEPS)
            cpu, gpu = Path(folder) / "cpu", Path(folder) / "gpu"
            run([ROOT / "vela", "build", source, "-o", cpu], env=environment())
            run([ROOT / "vela", "build", source, "--with-gpu", "-o", gpu], env=environment())
            for name in ("integers", "reals"):
                seen = set()
                for at in ("0", "4", "8", "20"):
                    with self.subTest(name, at=at):
                        want = run([cpu, name, at])
                        done = subprocess.run([gpu, name, at], capture_output=True, timeout=60,
                                              env=environment(VELA_GPU="force", VELA_GPU_TRACE="1"))
                        self.assertEqual(done.stdout, want, done.stderr.decode())
                        self.assertNotIn(b"reason=fault", done.stderr)
                        self.assertRegex(done.stderr, rb"vela-gpu: (batch|dispatch) ")
                        if name == "integers": self.assertRegex(done.stderr, rb"vela-gpu: batch ")
                        seen.add(want)
                self.assertEqual(len(seen), 4, "the odd step changes nothing")


# The signed loop assumes small weights, the other one nothing. Both count as
# the same work.
HOLD = """
fn signed(data: u32[], weights: u64[], mut out: u64[]) {
    for i in 0..out.len {
        sum = i64(0)
        for k in 0..weights.len { sum = sum + i64(u64(data[i + k] & u32(255))) * i64(weights[k]) }
        out[i] = u64(sum)
    }
}

fn unsigned(data: u32[], weights: u64[], mut out: u64[]) {
    for i in 0..out.len {
        sum = 0
        for k in 0..weights.len { sum = sum + u64(u64(data[i + k] & u32(255))) * u64(weights[k]) }
        out[i] = u64(sum)
    }
}

fn main() {
    count = 0
    size = arg(2)
    for c in size { count = count * 10 + c - '0' }
    weights = array(count)
    for k in 0..count { weights[k] = k & 7 }
    weights[count - 1] = 1 << 40
    out = array(210)
    data = u32s(count + 210)
    for k in 0..data.len { data[k] = u32(k & 1023) }
    // The CPU runs the first rounds while the kernel compiles.
    for round in 0..3 {
        data[round] = u32(round)
        if arg(1) == "signed" { signed(data, weights, mut out) }
        else { unsigned(data, weights, mut out) }
        sum = 0
        for x in out { sum = sum * 31 + x }
        print(sum)
    }
}
"""


@needs_device()
class Hold(unittest.TestCase):
    def test_a_second_start_counts_as_work(self):
        """The last weight is too large, so each thread works twice. The limit
        for one iteration then has to apply at half the size."""
        with tempfile.TemporaryDirectory() as folder:
            source, cpu, gpu = (Path(folder) / name for name in ("hold.vel", "cpu", "gpu"))
            source.write_text(HOLD)
            run([ROOT / "vela", "build", source, "-o", cpu], env=environment())
            run([ROOT / "vela", "build", source, "--with-gpu", "-o", gpu], env=environment())

            def on_device(name, count):
                done = subprocess.run([gpu, name, str(count)], capture_output=True, timeout=60, env=environment(VELA_GPU_TRACE="1"))
                self.assertEqual(done.stdout, run([cpu, name, str(count)]), done.stderr.decode())
                lines = [line for line in done.stderr.decode().splitlines() if f"place={name} " in line]
                if any("dispatch kernel=" in line for line in lines): return True
                self.assertRegex(lines[-1], "reason=cost code=0 detail=long_iterations")
                return False

            def edge(name, fits, too_long):
                """Sizes within two percent that the device takes and leaves."""
                self.assertTrue(on_device(name, fits))
                self.assertFalse(on_device(name, too_long))
                while too_long - fits > fits // 50:
                    middle = (fits + too_long) // 2
                    if on_device(name, middle): fits = middle
                    else: too_long = middle
                return fits, too_long

            # A step takes 290 ns by weights.vel, and the limit is half a second.
            twice, once = edge("signed", 600_000, 1_200_000), edge("unsigned", 1_200_000, 2_400_000)
            self.assertLess(2 * twice[0], once[1])
            self.assertGreater(2 * twice[1], once[0])


# Metal's compiler crashes on the closed form of a 64-bit sum over counters. A
# crash also breaks the other kernels that the same program compiles.
SUMS = """
fn sumTo(n: u64) -> u64 {
    t = 0
    for j in 0..n { t = t + j }
    return t
}
fn c_sum(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..i { t = t + j }
        big[i] = t
    }
}
fn c_scaled(k: u64, mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..i { t = t + j * k }
        big[i] = t
    }
}
fn c_squares(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..i { t = t + j * j }
        big[i] = t
    }
}
fn c_signed(mut big: u64[]) {
    for i in 0..big.len {
        t = i64(0)
        for j in 0..i { t = t - i64(j) }
        big[i] = u64(t)
    }
}
fn c_while(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        j = 0
        while j < i {
            t = t + j
            j = j + 1
        }
        big[i] = t
    }
}
fn c_called(mut big: u64[]) {
    for i in 0..big.len { big[i] = sumTo(i) }
}
fn c_masked(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..(i & 3) { t = t + j }
        big[i] = t
    }
}
fn c_left(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..i {
            t = t + j
            if t > 5000 { break }
        }
        big[i] = t
    }
}
fn c_swapped(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..i {
            s = t + j
            t = s
        }
        big[i] = t
    }
}
fn c_twoCounters(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        c = 1
        for j in 0..i {
            t = t + c
            c = c + 2
        }
        big[i] = t
    }
}
fn c_nested(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..(i & 31) {
            for k in 0..j { t = t + k + j }
        }
        big[i] = t
    }
}
fn c_twoSums(mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        w = 0
        for j in 0..i {
            t = t + j
            w = w + t
        }
        big[i] = w
    }
}
fn c_loads(a: u64[], mut big: u64[]) {
    for i in 0..big.len {
        t = 0
        for j in 0..a.len {
            x = a[j]
            t = t + x
        }
        big[i] = t
    }
}
"""


@needs_device()
class Sums(Comparison):
    def test_sums_over_counters_compile_and_match(self):
        program = Program(SUMS)
        for name in program.order:
            with self.subTest(name):
                values = [[3 << 40, 5, TOP]] if name == "c_loads" else [7 << 33] if name == "c_scaled" else []
                values += [[0] * 300]
                for version in (None, "checked"):
                    faults, got = program.on_device(name, values, 300, version=version)
                    self.assertEqual(set(faults), {0})
                    self.assertEqual(got, program.on_cpu(name, values))


@needs_device()
class Operands(Comparison):
    """The statements of operand_test.py, as far as they have a quick version.
    What a value contributes may be known without it, as in x >> 60 for a byte.
    Reading it may still trap, and the quick version must not miss that."""
    def test_no_trap_is_lost(self):
        every = list(dict(operand_test.statements()).items())
        if os.environ.get("OPERANDS") != "all":
            every = random.Random(9).sample(every, 1500)
        taken = []
        for i in range(0, len(every), 1000):
            part = every[i:i + 1000]
            text = metal(operand_test.FUNCTIONS + "".join(operand_test.source_of([[one]]).replace("fn c_0(", f"fn c_{k}(").replace(operand_test.FUNCTIONS, "")
                                                         for k, one in enumerate(part)))
            taken += [one for k, one in enumerate(part) if f"static bool quick_k{k}(" in text]
        print(f"{len(taken)} of {len(every)} statements have a quick version", flush=True)
        self.assertGreater(len(taken), len(every) // 2)
        for i in range(0, len(taken), operand_test.MANY):
            operand_test.Operands.compare(self, taken[i:i + operand_test.MANY], quick=True)


STORE = re.compile(r"^( +)(out|g|z|three|bytes|halves)\[.*?\] = (.*)$")


def collected(store):
    """The same value for a variable."""
    pad, array, value = store.groups()
    name = {"g": "v_real", "halves": "v_word"}.get(array, "v_sum")
    return f"{pad}{name} = {value}" if array == "g" else f"{pad}{name} = {name} * {'u32(5)' if array == 'halves' else 5} + ({value})"


class Walk(Written):
    """A random loop body with loads, stores, counters and inner loops. Some
    threads trap. With whole there is no f32 in it. A kernel that tests an f32
    after a store has only its checked version. So with f32 every other seed is
    late: it collects what the others store and stores at its end."""
    odd = 1

    def __init__(self, number, whole=False):
        super().__init__(number)
        self.whole = whole
        self.late = not whole and int(number.split()[-1]) % 2 == 0
        self.scope = [{"u64": ["i", "m", "k", "a[i]", "w[i]"], "i64": ["t"], "u32": ["b[i]"], "f32": ["x[i]", "f"], "bool": []}]
        self.loops = ["i"]

    def index(self, array):
        r = self.r
        j = r.choice(self.loops)
        pick = r.randrange(16)
        if pick < 3: return "i"
        if pick < 5: return j
        if pick < 7: return f"i + {j}"
        if pick == 7: return f"i * m + {j}"
        if pick == 8: return f"{j} * k + i"
        if pick == 9: return f"({self.value('u64', 1)}) % {array}.len"
        if pick == 10: return f"clamped(i + {j}, {array}.len)"
        if pick == 11: return f"clamped(i + m, k, {array}.len)".replace("clamped(", "within(")
        if pick == 12: return f"u64(b[i] & u32(127))"
        if pick == 13: return f"(i + {j}) / 2 + {r.randrange(4)}"
        if pick == 14: return f"i - {j}"
        return r.choice((str(r.randrange(700)), f"(w[i] << {r.randrange(2)}) + {j}", f"{array}.len - 1 - {j}"))

    def load(self, kind):
        r = self.r
        if kind == "u64": array = r.choice(("a", "w", "w"))
        elif kind == "i64": return f"i64({self.load('u64')})"
        else: array = {"u32": "b", "f32": "x"}[kind]
        return f"{array}[{self.index(array)}]"

    def allowed(self, make):
        """Ask again until there is no f32, if there must be none."""
        while REAL.search(text := make()) and self.whole: pass
        return text

    def value(self, kind, depth):
        # The expression around this one asks again.
        if self.whole and kind == "f32": return "f32"
        return self.allowed(lambda: self.any_value(kind, depth))

    def any_value(self, kind, depth):
        r = self.r
        if kind != "bool" and depth <= 1 and r.random() < 0.3: return self.load(kind)
        if kind == "u64" and depth and r.random() < 0.02: return f"({self.value('u64', depth - 1)}) / (w[i] & 7)"
        if kind == "u32" and depth and r.random() < 0.04: return f"u32(w[i] + ({self.value('u64', depth - 1)}))"
        return super().value(kind, depth)

    def body(self, pad, depth):
        self.scope.append({})
        lines = self.statements(pad + "    ", depth)
        self.scope.pop()
        return lines

    def statements(self, pad, depth):
        r = self.r
        lines = []
        for _ in range(r.randrange(1, 5)):
            pick = r.randrange(20)
            kind = self.allowed(lambda: r.choice(("u64", "u64", "i64", "u32", "f32")))
            changing = [n for n in self.known(kind) if n.startswith("v")]
            if pick < 2 and depth:
                lines += [f"{pad}if {self.value('bool', 2)} {{", *self.body(pad, depth - 1)]
                if r.random() < 0.5: lines += [f"{pad}}} else {{", *self.body(pad, depth - 1)]
                lines.append(f"{pad}}}")
            elif pick < 6 and depth:
                self.names += 1
                name = f"j{self.names}"
                if r.random() < 0.15:
                    array, t = r.choice((("few", "u64"), ("parts", "f32"))) if not self.whole else ("few", "u64")
                    lines.append(f"{pad}for {name} in {array} {{")
                    self.scope.append({t: [name]})
                    lines += self.body(pad, depth - 1)
                else:
                    end = r.choice(("m", "k", "m", "k + 1", "5", "few.len", "m * k", f"({self.value('u64', 1)}) % 6", f"clamped({self.value('u64', 1)}, 4)"))
                    lines.append(f"{pad}for {name} in {r.choice(('0', '0', '0', '1', 'k'))}..{end} {{")
                    self.scope.append({"u64": [name]})
                    self.loops.append(name)
                    lines += self.body(pad, depth - 1)
                    self.loops.pop()
                self.scope.pop()
                lines.append(f"{pad}}}")
            elif pick == 6 and depth:
                self.names += 1
                name = f"q{self.names}"
                lines += [f"{pad}{name} = ({self.value('u64', 1)}) & 7", f"{pad}while {name} > 0 && ({self.value('bool', 1)}) {{", f"{pad}    {name} = {name} - 1"]
                self.scope.append({"u64": [name]})
                self.loops.append(name)
                lines += self.body(pad, depth - 1)
                self.loops.pop()
                self.scope.pop()
                lines.append(f"{pad}}}")
            elif pick == 7 and len(self.loops) > 1:
                lines.append(f"{pad}if {self.value('bool', 1)} {{ {r.choice(('break', 'continue'))} }}")
            elif pick == 8 and len(self.loops) == 1 and len(pad) == 8:
                lines.append(f"{pad}if {self.value('bool', 1)} {{ continue }}")
            elif pick == 9 and depth:
                array = r.choice("awb" if self.whole else "awbx")
                at = self.index(array)
                lines += [f"{pad}if {at} < {array}.len {{"]
                self.scope.append({{"a": "u64", "w": "u64", "b": "u32", "x": "f32"}[array]: [f"{array}[{at}]"] * 3})
                lines += self.body(pad, depth - 1)
                self.scope.pop()
                lines.append(f"{pad}}}")
            elif pick < 12 and changing:
                name = r.choice(changing)
                step = {"u64": ("1", "w[i]", f"({self.value('u64', 1)} & 255)", self.load("u64"), f"({self.load('u64')} & 255) * (w[i] & 15)"),
                        "i64": ("i64(1)", "t", f"i64(w[i]) * i64({self.load('u64')})", f"i64({self.load('u64')} & 255) * i64(a[i])"),
                        "u32": ("u32(1)", self.load("u32")), "f32": (f"{self.load('f32')} * {self.load('f32')}", self.load("f32"), "f")}[kind]
                op = r.choice("++++-")
                lines.append(f"{pad}{name} = {name} {op} {r.choice(step)}")
            elif pick < 14 and changing:
                lines.append(f"{pad}{r.choice(changing)} = {self.value(kind, 2)}")
            elif pick < 16:
                lines.append(pad + self.allowed(lambda: r.choice((
                    lambda: f"out[i] = {self.value('u64', 2)}", lambda: f"g[i] = {self.value('f32', 2)}",
                    lambda: f"z[i] = ({self.value('u64', 2)}) & 255", lambda: f"three[3 * i + {r.randrange(3)}] = {self.value('u64', 1)}",
                    lambda: f"z[i] = {self.value('u64', 1)} >> 60", lambda: f"three[3 * i + 1] = three[3 * i + {r.randrange(3)}] + 1",
                    lambda: f"g[i] = g[i] + {self.load('f32')}", lambda: f"three[3 * i + ({self.value('u64', 1)}) % 3] = {self.value('u64', 1)}"))()))
            else:
                self.names += 1
                value = self.value(kind, 2)
                lines.append(f"{pad}v{self.names} = {value}")
                self.scope[-1].setdefault("u64" if value.isdigit() else kind, []).append(f"v{self.names}")
        return lines

    def last(self):
        return ["z[i] = v_sum >> 3 & 255", "three[3 * i + 2 - (w[i] & 1)] = v_sum"]

    def function(self, name):
        self.scope.append({"u64": ["v_sum"], "i64": ["v_balance"], "u32": ["v_word"], "f32": ["v_real"]})
        start = ["v_sum = 0", "v_balance = i64(0)", "v_word = u32(0)", "v_real = f32(0.0)"]
        body = self.statements("        ", 3) + self.statements("        ", 3)
        end = ["out[i] = v_sum ^ u64(v_balance) ^ u64(v_word)", "g[i] = v_real"]
        if self.whole: start, end = start[:3], end[:1]
        if self.late: body, end = [STORE.sub(collected, line) for line in body], self.last() + end
        return (f"fn {name}(a: u64[], b: u32[], x: f32[], w: u8[], few: u8[], parts: f32[], m: u64, k: u64, t: i64, f: f32, "
                "mut out: u64[], mut g: f32[], mut z: u8[], mut three: u64[]) {\n    for i in 0..z.len {\n"
                + "\n".join(["        " + line for line in start] + body + ["        " + line for line in end]) + "\n    }\n}\n")


class Backward(Walk):
    """Loops that read and store from the end of an array toward its start.
    Metal's compiler gets such an address wrong in some kernels, without a
    fault, see semantics.md. Before the shader guarded every index, the quick
    version was wrong in 258 of the seeds 0 to 629 without f32, and the checked
    one in 183. The compiler does not know the ends of these loops, because it
    would unroll them. Almost no index leaves its array: a thread that traps
    stops the CPU, and then nothing is left to compare with."""
    def __init__(self, number, whole=False):
        super().__init__(number, whole)
        self.counters = []  # each a u64 expression below 9

    def start(self, array):
        """An index between 24 and the last element, if there are 48 of them."""
        return self.r.choice((f"{array}.len - 1 - i / 2", f"{array}.len - 1 - (i & 15)", f"{array}.len - 1 - w[i] % 24", f"{array}.len - 1",
                              "24 + i / 3", "24 + w[i] % 24", f"clamped(i + 24, {array}.len)", "near", f"{array}.len - 1 - (w[i] >> 4)"))

    def index(self, array):
        r = self.r
        if not self.counters or r.random() < 0.15:
            return super().index(array) if r.random() < 0.1 else self.start(array)
        j = r.choice(self.counters)
        if r.random() < 0.08: return r.choice((f"{array}.len - 1 - i - {j}", f"i - {j}", f"{array}.len - {j} * k"))
        step = r.choice((j, j, j, f"{j} * 3", f"3 * {j}", f"({j} << 1)", f"{j} * (k & 3)", f"({j} + 1) * 2", f"{j} % 4"))
        if r.random() < 0.75: return f"{self.start(array)} - {step}"
        # The same without a minus sign.
        return f"{self.start(array)} + " + r.choice((f"{j} * {TOP}", f"{j} * {TOP - 2}", f"(0 - {step})", f"(~({step}) + 1)", f"({j} ^ {TOP}) + 1"))

    def turn(self, pad, depth):
        """A loop that counts up or down, in one of three types."""
        r = self.r
        self.names += 1
        name = f"n{self.names}"
        end = r.choice(("w[i] & 7", "a[i] % 6", "(w[i] - a[i]) % 6", "u64(b[i] & u32(7))", "m", "k + 1", "few.len", f"({self.value('u64', 1)}) % 6"))
        inner = pad + "    "
        pick = r.randrange(6)
        if pick < 2: lines, counter = [f"{pad}for {name} in {r.choice('001')}..({end}) {{"], name
        elif pick == 2: lines, counter = [f"{pad}{name} = {end}", f"{pad}while {name} > 0 {{", f"{inner}{name} = {name} - 1"], name
        elif pick == 3: lines, counter = [f"{pad}{name} = 0", f"{pad}while {name} < ({end}) {{", f"{inner}{name} = {name} + 1"], f"({name} - 1)"
        elif pick == 4:
            lines = [f"{pad}{name} = u32({end})", f"{pad}while {name} > u32(0) {{", f"{inner}{name} = {name} - u32(1)"]
            counter = f"u64({name})"
        else:
            lines = [f"{pad}{name} = i64({end})", f"{pad}while {name} > i64(0) {{", f"{inner}{name} = {name} - i64(1)"]
            counter = f"u64({name})"
        self.counters.append(counter)
        for _ in range(r.randrange(1, 4)):
            pick = r.randrange(12)
            if pick == 0 and depth: lines += self.turn(inner, depth - 1)
            elif pick == 1 and depth:
                lines += [f"{inner}if {self.value('bool', 1)} {{", *self.turn(inner + "    ", depth - 1), f"{inner}}}"]
            elif pick == 2: lines.append(f"{inner}if {self.value('bool', 1)} {{ {r.choice(('break', 'continue'))} }}")
            elif pick < 5: lines.append(inner + self.keep())
            # Only the last turn counts, as in the loop where the fault was found.
            elif pick < 8: lines.append(f"{inner}" + self.allowed(lambda: r.choice((f"v_sum = ~w[i] | popcount({self.load('u64')})", f"v_sum = {self.load('u64')}",
                                                                              f"v_word = {self.load('u32')}", f"v_real = {self.load('f32')}"))))
            else: lines.append(f"{inner}" + self.allowed(lambda: r.choice((f"v_sum = v_sum * 3 + {self.load('u64')}", f"v_balance = v_balance - i64({self.load('u64')})",
                                                                    f"v_word = v_word + {self.load('u32')}", f"v_real = v_real + {self.load('f32')} * {self.load('f32')}"))))
        self.counters.pop()
        return lines + [f"{pad}}}"]

    def place(self, array):
        """One of the three elements that belong to an iteration."""
        r = self.r
        first = r.choice(("3 * i", "3 * i", f"{array}.len - 3 * (z.len - i)"))
        if not self.counters: return f"{first} + {r.randrange(3)}"
        j = r.choice(self.counters)
        return f"{first} + " + r.choice((f"2 - {j} % 3", f"2 - {j} % 3", f"({j} + w[i]) % 3", f"(2 - {j} % 3)", f"{j} % 3", f"2 + {j} % 3 * {TOP}"))

    def keep(self):
        """A store to one of these elements, or one that also reads another."""
        r = self.r
        array = r.choice(("bytes", "bytes", "three", "halves"))
        value = self.load("u64")
        if r.random() < 0.4: value = f"{value} + {array}[{self.place(array)}]" if array != "halves" else f"{value} + u64(halves[{self.place(array)}])"
        value = {"bytes": f"({value}) & 127", "three": value, "halves": f"u32(({value}) & 0xffffffff)"}[array]
        return f"{array}[{self.place(array)}] = {value}"

    def statements(self, pad, depth):
        r = self.r
        lines = [f"{pad}near = 24 + (i & 7)"] if "near" not in self.known("u64") else []
        self.scope[0]["u64"].append("near")
        for _ in range(r.randrange(1, 4)):
            lines += self.turn(pad, 2)
            if r.random() < 0.3: lines.append(pad + self.keep())
        return lines

    def last(self):
        return super().last() + ["bytes[bytes.len - 3 * (z.len - i) + 2 - (w[i] & 1)] = v_sum & 127", "halves[3 * i + 2 - (i & 1)] = v_word"]

    def function(self, name):
        return super().function(name).replace("mut three: u64[])", "mut three: u64[], mut bytes: u8[], mut halves: u32[])")


class Decided(Backward):
    """The same where f32 numbers decide more, often with two comparisons of the
    same numbers, and where many of them are NaN. Metal's compiler joins such
    comparisons and forgets what a NaN does."""
    odd = 8  # times as many special numbers

    def __init__(self, number, whole=False):
        super().__init__(number, whole)
        self.late = True

    def decision(self, x, y):
        r = self.r

        def one(sign):
            if r.random() < 0.3: return f"(({y}) {dict(zip('<>', '><')).get(sign[0], sign[0]) + sign[1:]} ({x}))"
            return f"(({x}) {sign} ({y}))"
        pick = r.random()
        if pick < 0.5:  # x is less or greater, in one of its forms
            signs = r.choice(("<>", "><"))
            joined = f"({one(signs[0])} || {one(signs[1])})" if r.random() < 0.6 else f"(!{one(signs[0])} && !{one(signs[1])})"
        else:
            parts = [r.choice(("", "", "!")) + one(r.choice(("<", ">", "<=", ">=", "==", "!="))) for _ in range(2)]
            if pick < 0.6: return f"({parts[0]})"
            joined = f"({parts[0]} {r.choice(('||', '&&'))} {parts[1]})"
        return f"(!{joined})" if r.random() < 0.2 else joined

    def any_value(self, kind, depth):
        r = self.r
        if kind != "bool" or r.random() < 0.25: return super().any_value(kind, depth)
        x, y = (self.value("f32", 1 if r.random() < 0.3 else 0) for _ in range(2))
        return self.decision(x, "f32(0.0)" if r.random() < 0.2 else y)

    def function(self, name):
        """Each iteration begins with such decisions. Another one picks between
        the first two stores. The compiler joins most comparisons only there, and
        if no operand has a test of its own. So the numbers have names."""
        r, text = self.r, super().function(name)

        def decision():
            return self.decision(*r.sample(("x[i]", "one", "other", "f", "f32(0.0)"), 2))
        start = "v_real = f32(0.0)\n"
        if text.count("        " + start) != 1: raise AssertionError("the loop looks different")
        more = f"        one = x[{r.choice(('i', 'x.len - 1 - i', 'i / 2 + 3'))}]\n        other = parts[i % parts.len]\n"
        more += "".join(f"        if {decision()} {{ v_word = v_word + u32({1 << 20 + bit}) }}\n" for bit in range(2))
        pick = f"if {decision()} {{ three[3 * i] = 1 }} else {{ three[3 * i] = 2 }}"
        return text.replace(start, start + more).replace(f"        {self.last()[0]}\n", f"        {pick}\n        {self.last()[0]}\n")


class Known(Backward):
    """The same where Metal's compiler knows the range of an index, or where a
    u32 or a byte is a part of it. It drops a cut to 32 bits that it can see to
    have no effect, so that is no guard."""
    def start(self, array):
        if self.r.random() < 0.2: return super().start(array)
        return self.r.choice((
            "w[i] % 16 - (20 - i % 9) + 44", "40 - (9 - i % 10) + w[i] % 5", "47 - (w[i] & 15)", "(w[i] & 3) * 5 + 30 - i % 4", "(i & 7) * 3 + 24",
            "u64(u32(47) - u32(w[i] & 15))", f"{array}.len - 1 - u64(b[i] & u32(15))", "u64(tail) + (i & 15)", "u64(last) - i % 8", f"{array}.len - 1 - u64(tail) + 24"))

    def place(self, array):
        if self.r.random() < 0.5 or not self.counters: return super().place(array)
        j = self.r.choice(self.counters)
        return self.r.choice(("i * 3", "3 * i")) + self.r.choice((f" + u64(two) - {j} % 3", f" + 2 - u64(u32({j} % 3))", f" + u64(two) - ({j} + w[i]) % 3"))

    def function(self, name):
        # k is at most 6, which only the program that calls the kernel knows.
        names = ["last = u32(k) + u32(39)", "tail = u32(24 + (w[i] & 7))", "two = u32(2 + k / 100)"]
        start = "    for i in 0..z.len {\n"
        return super().function(name).replace(start, start + "".join(f"        {line}\n" for line in names))


HELPERS = MIXERS + """
fn clamped(at: u64, size: u64) -> u64 {
    if at >= size { return size - 1 }
    return at
}
fn within(at: u64, radius: u64, size: u64) -> u64 {
    if at < radius { return 0 }
    if at - radius >= size { return size - 1 }
    return at - radius
}
"""


@needs_device()
class Walks(Comparison):
    def values(self, r, n):
        def real():
            pick = r.random()
            if pick < 0.01: return r.choice((1, 0x80000007, 0x7fc00000, 0x7f800000, 0x00800000, 0x1f800000))
            return f32(r.choice((0.0, r.uniform(-9, 9), r.uniform(-1e5, 1e5), float(r.randrange(-3, 4)))))
        room = r.choice((n, 3 * n, 12 * n))
        small = r.random() < 0.6
        a = [r.randrange(300) if small or r.random() < 0.5 else r.getrandbits(64) for _ in range(room)]
        b = [r.getrandbits(r.choice((3, 8, 32))) for _ in range(room)]
        t = r.choice((0, 1, 3, -2 & TOP, 1000, 2**20, 2**20 + 1, 2**63, TOP))
        return [a, b, [real() for _ in range(room)], [r.randrange(256) for _ in range(room)], [r.randrange(256) for _ in range(r.choice((0, 1, 7)))],
                [real() for _ in range(5)], r.choice((0, 1, 4, 9, 9)), r.choice((0, 1, 2, 6)), t, real(),
                [5] * n, [0x40400000] * n, [6] * n, [r.getrandbits(8) for _ in range(3 * n)]]

    def test_random_walks_without_f32(self):
        self.walk(Walk, True)

    def test_random_walks(self):
        self.walk(Walk, False)

    def test_numbers_that_decide(self):
        self.walk(Decided, False, 30)

    def test_numbers_that_decide_without_a_test(self):
        """Then Metal's compiler has to get some of them wrong. Otherwise the test above proves nothing."""
        program = Program(HELPERS + "\n".join(Decided(f"walk {seed}").function(f"c_{seed}") for seed in range(30)))
        head, body = "static float vela_sure(float x, thread uint &low) {\n", "    if (x != x) low = 0u;\n"
        self.assertIn(head + body, program.metal.read_text())
        wrong = set()
        for seed, trial in itertools.product(range(30), range(3)):
            name = f"c_{seed}"
            values = self.arguments(program, name, random.Random(f"{seed} {trial}"), 48, Decided.odd)
            try:
                exact = program.on_cpu(name, values)
            except AssertionError as error:
                if "exited 70" not in str(error): raise
                continue
            faults, got = program.on_device(name, values, 48, version=["without", head + body, head])
            if any(faults[i] == 0 and got[0][i] != exact[0][i] or faults[i] == 0 and got[3][3*i] != exact[3][3*i] for i in range(48)): wrong.add(seed)
        self.assertNotEqual(wrong, set())

    def test_backward_walks_without_f32(self):
        self.walk(Backward, True, 20)

    def test_backward_walks(self):
        self.walk(Backward, False, 20)

    def test_known_ranges_without_f32(self):
        self.walk(Known, True, 20)

    def test_known_ranges(self):
        self.walk(Known, False, 20)

    def walk(self, shape, whole, usual=60):
        wanted, first = int(os.environ.get("WALKS", usual)), int(os.environ.get("WALK_SEED", 0))
        done = [0, 0, 0]
        for start in range(first, first + wanted, 30):
            seeds = range(start, min(start + 30, first + wanted))
            program = Program(HELPERS + "\n".join(shape(f"walk {seed}", whole).function(f"c_{seed}") for seed in seeds))
            for seed in seeds:
                for trial in range(3):
                    with self.subTest(seed, trial=trial):
                        self.compare(program, f"c_{seed}", random.Random(f"{seed} {trial}"), done, shape.odd)
        print(f"{done[0]} threads, {done[1]} by the quick version, {done[2]} with a fault")
        self.assertGreater(done[1], done[0] // 5)

    def arguments(self, program, name, r, n, odd=1):
        values = self.values(r, n)
        if "halves" in dict.fromkeys(key for key, _, _ in program.kernels[name]):
            values += [[r.getrandbits(7) | 128 for _ in range(3 * n)], [r.getrandbits(32) for _ in range(3 * n)]]
        # The device takes the first kind as it is: zeros, infinities, 2^-51 and
        # the largest number. A thread that meets one of the others mostly gives up.
        for kind, counts in (((0x80000000, 0x7f800000, 0xff800000, 0x26000000, 0xa6000000, 0x7f7fffff), (0, 2, 12)),
                             ((1, 0x807fffff, 0x00800000, 0x25ffffff, 0x7fc00000, 0xffc12345, 0x7f800001)[-3 if odd > 1 else 0:], (0, 0, 3))):
            for _ in range(r.choice(counts) * odd):
                array = values[r.choice((2, 2, 2, 5))]
                array[r.randrange(len(array))] = r.choice(kind)
        return values

    def compare(self, program, name, r, done, odd=1):
        n = 48
        values = self.arguments(program, name, r, n, odd)
        faults, got = program.on_device(name, values, n)
        reasons, want = program.on_device(name, values, n, version="reasons")
        # A thread that met a NaN or a subnormal number has gone its own way since.
        sure = [FLOAT if f & 8 else (0, BOUNDS, DIVIDE, BOUNDS, RANGE, BOUNDS, DIVIDE, BOUNDS)[f] for f in reasons]
        done[0] += n
        done[1] += n - program.unfinished(name, values, n)
        done[2] += sum(1 for f in sure if f)
        where = f"{name} in {program.root}"
        before = values[10:]
        exact = None
        if set(sure) <= {0, FLOAT}:
            try:
                exact = program.on_cpu(name, values)
            except AssertionError as error:
                # A thread stopped at a NaN that the CPU carries on to a trap.
                if "exited 70" not in str(error) or FLOAT not in sure: raise
        for i in range(n):
            # Three arrays have one element for each iteration, and the others three.
            def part(arrays): return [*(a[i] for a in arrays[:3]), *(a[3*i:3*i+3] for a in arrays[3:])]
            shown = f"thread {i} of {where}"
            if faults[i] == 0 and exact:
                self.assertEqual(part(got), part(exact), shown + " differs from the CPU")
            if sure[i] == 0 and exact:
                # The quick version hides what the checked one would have given.
                self.assertEqual(part(want), part(exact), shown + " differs from the CPU in the checked version")
            if sure[i] == 0:
                self.assertEqual((faults[i], part(got)), (0, part(want)), shown + " differs from the checked version")
            elif sure[i] != FLOAT:
                self.assertNotEqual(faults[i], 0, shown + " hides a trap")
                # A thread that traps must leave alone what the CPU loop has not reached.
                flat = [[*p[:3], *itertools.chain(*p[3:])] for p in (part(got), part(want), part(before))]
                # Where it does store, an earlier value of its own may be left,
                # since the quick version joins the tests of several stores.
                for x, y, old in zip(*flat):
                    self.assertTrue(x == old or y != old, shown + " stores after a trap")


SHARED = """
fn fill(mut a: u32[]) {
    for i in 0..a.len { a[i] = u32(i * 7 & 255) }
}
fn count(a: u32[], mut bins: u32[]) {
    for i in 0..a.len {
        at = u64(a[i] & u32(255))
        bins[at] = bins[at] + u32(1)
    }
}
fn total(a: u32[]) -> u64 {
    sum = 0
    for i in 0..a.len { sum = sum + u64(a[i]) }
    return sum
}
fn main() {
    a = u32s(100000)
    bins = u32s(256)
    fill(mut a)
    count(a, mut bins)
    print(u64(bins[7]) + total(a))
}
"""


def spelled(r, array):
    """One of three elements of an iteration, under one of its many names. The
    same text may also name two elements, if t or an element changes in between."""
    c = r.randrange(3)
    if r.random() < 0.3:
        return r.choice(("at + (t & 1)", "3 * i + (t & 1)", f"at + (u64({array}[at]) & 1)", f"at + (u64({array}[at + {c}]) & 1)"))
    return r.choice((f"3 * i + {c}", f"i * 3 + {c}", f"{c} + 3 * i", f"at + {c}", f"{c} + at", f"at + {c} + 0", f"i + i + i + {c}",
                     f"3 * i + (w[i] + {c}) % 3", f"at + (w[i] & 1)", f"at + {c} - (w[i] >> 8)",
                     f"same + {c}", f"(i << 1) + i + {c}", f"at + 5 - (5 - {c})", f"(i + 1) * 3 - 3 + {c}"))


def renamed(name, seed):
    """A loop that stores to few elements and reads them under a few names, so
    that a name often comes back after a store under another one."""
    r = random.Random(f"renamed {seed}")
    array = r.choice(("o", "o", "h", "z"))
    names = [spelled(r, array) for _ in range(5)]
    def load(): return f"u64({array}[{r.choice(names)}])" if array != "o" else f"o[{r.choice(names)}]"
    def store(value):
        value = {"o": value, "h": f"u32(({value}) & 65535)", "z": f"({value}) & 255"}[array]
        return f"{array}[{r.choice(names)}] = {value}"
    lines = ["at = 3 * i", "near = at", "same = near", "t = w[i]"]
    for k in range(r.randrange(5, 11)):
        value = f"t * {2 * k + 3} + {r.randrange(100)}"
        pick = r.randrange(11)
        if pick < 5: lines.append(store(value))
        # A bare name is stored without a copy, and then it changes. If it is a
        # part of the index, the same text names another element after that.
        elif pick == 10 and array == "o":
            place = r.choice(names)
            lines += [f"o[{place}] = t", "t = t * 31 + 1", f"t = t + o[{place}]"]
        elif pick < 7: lines.append(f"t = t * 31 + {load()}")
        elif pick == 7: lines.append(store(f"{load()} + {load()} * 5 + t"))
        elif pick == 8: lines.append(f"if t & 1 == 0 {{ t = t + {load()} }}")
        else: lines.append(f"for j{k} in 0..3 {{ t = t * 7 + {load()} + j{k} }}")
    lines.append(f"out[i] = t * 31 + {load()}")
    return (f"fn {name}(w: u8[], mut o: u64[], mut h: u32[], mut z: u8[], mut out: u64[]) {{\n    for i in 0..out.len {{\n"
            + "".join(f"        {line}\n" for line in lines) + "    }\n}\n")


# Each of these gave wrong results without a fault, in one version or both, on
# an M4 Pro with macOS 27.2 before the shader hid how an index was calculated.
# J counts up to 7 at most, in three ways.
COUNTERS = {
    "range": ("j", "for j in 0..w[i] & 7 {", ""),
    "word": ("u64(own)", "own = u32(0)\n        while own < u32(w[i] & 7) {", "own = own + u32(1)"),
    "long": ("own", "own = 0\n        while own < (w[i] & 7) {", "own = own + 1"),
}
BASES = {"end": "w.len - 1", "near": "64 + i", "word": "u64(last) + i"}
FAILED = {"range": ("word",), "word": ("end", "near", "word"), "long": ("end", "word")}
BACKWARD = {"minus": "- J", "complement": "+ (~J + 1)", "negative": "+ (0 - J)", "times": f"+ J * {TOP}", "flipped": f"+ (J ^ {TOP}) + 1"}
ALONE = {
    "position": "out[i] = w[u64(last) + 400 - i]",
    "byte": "out[i] = w[u64(last) + 300 - w[i]]",
    "branch": "if w[i] > 20 { out[i] = w[u64(last) + 300 - w[i]] }",
    "storePosition": "bytes[u64(last) + 600 - i] = w[i]",
}


def backward_kernels():
    """Name and body of each loop."""
    yield from ALONE.items()
    for counter, (j, head, step) in COUNTERS.items():
        for base in FAILED[counter]:
            for form, rest in BACKWARD.items():
                if (base, form) == ("end", "flipped"): continue
                work = f"s = s * 3 + w[{BASES[base]} {rest.replace('J', j)}]"
                yield f"{counter}_{base}_{form}", f"s = 0\n        {head}\n            {work}\n            {step}\n        }}\n        out[i] = s"
        yield f"{counter}_store", f"{head}\n            bytes[i * 8 + u64(last) - 57 - {j}] = {j} + 1\n            {step}\n        }}"
    j, head, step = COUNTERS["word"]
    yield "word_storeNear", f"{head}\n            bytes[i * 8 + 7 - {j}] = {j} + 1\n            {step}\n        }}"


@needs_device()
class Fixed(Comparison):
    def test_backward_indices(self):
        n = 400
        r = random.Random(312)
        values = [[r.randrange(256) for _ in range(2 * n)], 3, 64, [0] * n, [0] * 8 * n]
        kernels = list(backward_kernels())
        for start in range(0, len(kernels), 10):
            part = kernels[start:start + 10]
            program = Program("".join(f"fn c_{name}(w: u8[], k: u64, last: u32, mut out: u64[], mut bytes: u8[]) {{\n    for i in 0..out.len {{\n        {body}\n    }}\n}}\n" for name, body in part))
            for name, _ in part:
                want = program.on_cpu(f"c_{name}", values)
                for version in (None, "checked"):
                    with self.subTest(name, version=version or "quick"):
                        faults, got = program.on_device(f"c_{name}", values, n, version=version)
                        self.assertEqual(set(faults), {0})
                        wrong = sum(x != y for mine, other in zip(got, want) for x, y in zip(mine, other))
                        self.assertEqual(wrong, 0, "elements differ from the CPU")


@needs_device()
class Names(Comparison):
    def test_the_last_store_counts(self):
        """Two spellings of an index may name one element. Here a value that
        waits for its store must not be taken for a newer one."""
        wanted, n, quick = int(os.environ.get("NAMES", 60)), 64, 0
        for start in range(0, wanted, 30):
            seeds = range(start, min(start + 30, wanted))
            program = Program("\n".join(renamed(f"c_{seed}", seed) for seed in seeds))
            for seed in seeds:
                with self.subTest(seed):
                    values = [[rng.randrange(256) for _ in range(n)], *([7] * (3 * n + 256) for _ in range(3)), [0] * n]
                    want = program.on_cpu(f"c_{seed}", values)
                    for version in (None, "checked"):
                        faults, got = program.on_device(f"c_{seed}", values, n, version=version)
                        self.assertEqual(set(faults), {0})
                        self.assertEqual(got, want)
                    quick += program.unfinished(f"c_{seed}", values, n) < n
        # An array of u32 as part of an index asks for longer arrays than these.
        self.assertGreater(quick, wanted * 3 // 4)


class Text(unittest.TestCase):
    """What can be seen in the Metal text without a device."""
    def test_every_store_follows_its_test(self):
        sources = {"shapes": SHAPES, "facts": FACTS, "sums": SUMS}
        # The fixture has room for about a hundred of them.
        for first in range(400, 600, 50):
            sources[f"walks {first}"] = HELPERS + "\n".join(Walk(f"walk {seed}", seed % 2 == 0).function(f"c_{seed}") for seed in range(first, first + 50))
        for name, source in sources.items():
            with self.subTest(name):
                text = metal(source)
                self.assertIn("static bool quick_k", text)
                self.assertEqual(trap_order.problems(text), [])

    def test_the_search_for_bounds_ends(self):
        """Conditions that contradict each other or what declares a name must
        not send the search in circles, nor may chains of names take long."""
        chain = "v0 = i + k\n" + "".join(f" v{n} = v{n-1} OP v{n-1}\n" for n in range(1, 41))
        for body in ("j = i + 1\n if i < j { out[i] = a[i] }", "j = i - 1\n if j < i { if i < j + 2 { out[i] = a[j] } }", "j = i + k\n if j < m { if i < j { out[i] = a[i] + a[j] } }",
                     "for j in i..m { if i < j { out[i] = a[i] + a[j] } }", "for j in 0..i + 1 { if i < j { out[i] = a[i] } }", "if i < i { out[i] = a[i] }",
                     "if i < m && m < i { out[i] = a[i + m] }", "if i + k < m && m < i + k { out[i] = a[i + k] }", "if i < m && m < k && k < i { out[i] = a[i] }",
                     "j = i\n while j < m && m < j { j = j + 1 }\n out[i] = j", "if !(i >= m) && !(m >= i) { out[i] = a[i] }", "if i / 2 < m && m < i / 2 { out[i] = a[i / 2] }",
                     "for j in 0..m { if j < i { if i < k { if k < j { out[i] = a[j + i] } } } }", "j = least(i, k) + 1\n if i < j { out[i] = a[j] }",
                     chain.replace("OP", "+") + " out[i] = a[v40 & 7]", chain.replace("OP", "+") + " if v40 < a.len { out[i] = a[v40] }",
                     chain.replace("OP", "*") + " for j in 0..v40 & 3 { out[i] = a[j] }", chain.replace("OP", "+") + " if v40 < k { if k < v39 { out[i] = a[v40] } }"):
            with self.subTest(body[:80]):
                text = metal("fn least(x: u64, y: u64) -> u64 {\n if x < y { return x }\n return y\n}\n"
                             "fn c_a(m: u64, k: u64, a: u64[], mut out: u64[]) {\n for i in 0..out.len {\n " + body + "\n }\n}\n")
                self.assertLess(max(map(len, text.splitlines())), 2000)

    def test_functions_outside_of_kernels(self):
        # A field keeps the number of a name where operators keep a node. Each
        # k moves the nodes on, until that number is the block around it.
        for k in range(12):
            metal(f"""
fn half(n: u64) -> Result<u64> {{ return success(n{" + 1" * k}) }}
fn other(n: u64) -> bool {{
    found = half(n)
    return found.value != 3
}}
fn c_fill(mut a: u32[], k: u32) {{
    for i in 0..a.len {{ a[i] = u32(i) * k + u32(1) }}
}}
""")

    def test_kernels_with_f32_have_a_quick_version(self):
        text = metal(SHAPES)
        for k, name in enumerate(re.findall(r"^fn (c_\w+)\(", SHAPES, re.M)):
            self.assertIn(f"static bool quick_k{k}(", text, name)

    def test_shared_results_have_only_the_checked_version(self):
        # A thread that starts over would add its values a second time.
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)
            (work / "shared.vel").write_text(SHARED)
            run([ROOT / "vela", "build", work / "shared.vel", "--with-gpu", "-o", work / "shared"], env=environment(VELA_GPU_PLANNER="require"))
            kernels, text = Image(work / "shared").kernels()
        self.assertEqual(kernels, [("vela_k0", "fill"), ("vela_k1", "count"), ("vela_k2", "total"), ("vela_k1_table", "count")])
        self.assertEqual(re.findall(r"^static bool (quick_k\d+)\(", text, re.M), ["quick_k0"])

    def test_a_kernel_that_may_start_over_says_so(self):
        """The bridge plans with the estimate, and such a thread works twice."""
        seen = set()
        for source in (SHAPES, FACTS, STARTS, HELPERS + "\n".join(Walk(f"walk {seed}", True).function(f"c_{seed}") for seed in range(700, 750))):
            text, flags = metal(source), flags_of(source)
            for name, body in re.findall(r"^static bool (quick_k\d+)\(.*?\n\{\n(.*?)^}", text, re.M | re.S):
                # What comes before the first value depends on the arguments alone.
                start = re.search(r"^    (?!const ulong \w+ = args\[\d+\];$|const uint zero = uint\(args\[\d+\]\);$|if \((?!low).*\) return false;$)", body, re.M).start()
                again = "return false;" in body[start:]
                self.assertEqual(flags[name.replace("quick", "vela")] >> 5 & 1, again, f"{name}\n{body}")
                seen.add(again)
        self.assertEqual(seen, {False, True})


if __name__ == "__main__":
    unittest.main()
