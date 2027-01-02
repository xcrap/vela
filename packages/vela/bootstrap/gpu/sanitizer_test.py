"""Run generated kernels on the CPU under Clang's checks for memory and
undefined behavior.

    python3 -B packages/vela/bootstrap/gpu/sanitizer_test.py
    ORDER_SEEDS=100-400 python3 -B sanitizer_test.py Kernels.test_random_programs

A GPU reads beyond the end of an array without a word and mostly returns zero,
and it has its own idea of a sum that overflows. So a test on the device can
miss a lost check. Here the same Metal text is compiled as C++, each array has
exactly its length, and lengths, limits, scalars and elements are often at the
edge of their type. It needs no GPU.

A kernel with a quick version also runs without it on the same values, and both
must store the same. The programs are those of order_test.py.
"""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import unittest

import order_test
import undefined
import undefined_test

LIBRARY = undefined_test.LIBRARY.replace("#include <cmath>\n", """#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <type_traits>
#include <utility>
""").replace("struct uint2 { uint low, high; uint2(uint a, uint b) : low(a), high(b) {} };", """
struct uint2 { uint x, y; uint2(uint a, uint b) : x(a), y(b) {} };
inline uint atomic_load_explicit(atomic_uint *from, std::memory_order) { return *from; }
inline uint atomic_fetch_add_explicit(atomic_uint *to, uint x, std::memory_order) { return to->fetch_add(x); }
inline uint atomic_fetch_or_explicit(atomic_uint *to, uint x, std::memory_order) { return to->fetch_or(x); }
inline uint atomic_fetch_xor_explicit(atomic_uint *to, uint x, std::memory_order) { return to->fetch_xor(x); }
inline uint atomic_fetch_and_explicit(atomic_uint *to, uint x, std::memory_order) { return to->fetch_and(x); }
inline uint atomic_fetch_min_explicit(atomic_uint *to, uint x, std::memory_order) { uint old = *to; if (x < old) *to = x; return old; }
inline uint atomic_fetch_max_explicit(atomic_uint *to, uint x, std::memory_order) { uint old = *to; if (x > old) *to = x; return old; }
// Each SIMD group has one thread here.
inline ulong popcount(ulong x) { return __builtin_popcountl(x); }
inline uint popcount(uint x) { return __builtin_popcount(x); }
inline uint simd_sum(uint x) { return x; }
inline uint simd_or(uint x) { return x; }
inline uint simd_xor(uint x) { return x; }
inline uint simd_and(uint x) { return x; }
inline uint simd_min(uint x) { return x; }
inline uint simd_max(uint x) { return x; }
inline bool simd_is_first() { return true; }
inline uint simd_broadcast_first(uint x) { return x; }
inline uint min(uint x, uint y) { return x < y ? x : y; }
inline uint max(uint x, uint y) { return x > y ? x : y; }
inline ulong min(ulong x, ulong y) { return x < y ? x : y; }
inline ulong max(ulong x, ulong y) { return x > y ? x : y; }
inline int min(int x, int y) { return x < y ? x : y; }
inline int max(int x, int y) { return x > y ? x : y; }
""")
FRAME = """
static ulong seed = 88172645463325252ul;
static ulong any() { seed ^= seed << 13; seed ^= seed >> 7; seed ^= seed << 17; return seed * 0x2545f4914f6cdd1dul >> 8; }
static ulong below(ulong n) { return any() % n; }
// Endless and very long loops end here.
static ulong turns;
static void tick() { if (++turns > 20000) throw 0; }
static bool wild, checked_only;
static ulong extent, quick;
// The largest numbers that some quick version accepts, see edges below.
static const ulong edges[] = {EDGES};
static ulong number(int width) {
    if (!wild || below(2)) return below(2) ? below(4) : extent + below(3) - (extent != 0);
    const ulong near = (below(3) ? 1ul << below(width) : edges[below(sizeof edges / sizeof *edges)]) + below(3) - 1;
    const ulong x = below(3) ? near : 0ul - near;
    return width == 64 ? x : x & ((1ul << width) - 1);
}
static uint real() {
    static const uint edges[] = {0, 0x80000000, 1, 0x7fffff, 0x800000, 0x3f800000, 0x4b800000, 0x5f000000, 0x7f7fffff, 0x7f800000, 0xff800000, 0x7fc00000};
    if (wild && below(8) == 0) return edges[below(12)];
    const float x = float(below(2000)) / 4 - 250;
    return std::bit_cast<uint>(x);
}
static ulong size() {
    if (below(8)) return extent;
    return below(2) ? extent + below(4) : below(extent + 1);
}
static ulong limit() { return wild && below(8) == 0 ? number(64) : below(3) ? extent : below(extent + 1); }
// An array of exactly its length, so that Clang notices the first byte after it.
template <typename T> struct Array {
    ulong count;
    T *data, *kept;
    Array(ulong n) : count(n), data((T *)malloc(n * sizeof(T))), kept((T *)malloc(n * sizeof(T))) {
        for (ulong i = 0; i < n; i++) data[i] = element();
        keep();
    }
    ~Array() { free(data); free(kept); }
    static T element() {
        if constexpr (std::is_same_v<T, float>) return std::bit_cast<float>(real());
        else return T(number(sizeof(T) * 8));
    }
    void keep() { if (count) memcpy(kept, data, count * sizeof(T)); }
    void swap() { std::swap(data, kept); }
    bool same() { return !count || !memcmp(kept, data, count * sizeof(T)); }
};
"""
KERNEL = re.compile(r"^// (\w+)\nkernel void (vela_k(\d+))\((.*?)\)\n\{\n(.*?)^\}", re.M | re.S)
ARRAY = re.compile(r"^ *(const )?device (\w+) \*(v_\w+) \[\[buffer", re.M)
MANY = 400  # runs for each kernel


def scalar(body, n):
    """A value for one word of the arguments, by the type that the kernel gives it."""
    word = rf"args\[{n}\]"
    if re.search(rf"(vela_take|as_type<float>)\((uint\()?{word}", body):
        return "real()"
    if re.search(rf"{word} != 0", body):
        return "below(2)"
    return f"number({32 if re.search(rf'uint.{word}', body) else 64})"


def split(text):
    """The arguments of a call, up to its closing parenthesis."""
    found, depth, start = [], 0, 0
    for at, c in enumerate(text):
        if c in ",)" and depth == 0:
            found.append(text[start:at].strip())
            start = at + 1
            if c == ")":
                return found
        depth += (c in "([") - (c in ")]")
    raise AssertionError(f"no end of the call in {text[:80]}")


def limits_of(vela, number, grid):
    """What the program passes as the limits of a kernel, in two or four texts."""
    call = re.search(rf"\bvx_gpu_{number}\((?!a0: )", vela)
    return split(vela[call.end():])[1:5 if grid else 3]


def driver(kernel, vela):
    """A function that runs one kernel on new values, with and without its quick version."""
    place, name, number, head, body = kernel.groups()
    grid = "uint2 at" in head
    arrays = [(metal, v, not const) for const, metal, v in ARRAY.findall(head)]
    # A kernel may rely on a limit that is the length of an array, and on
    # nothing else. testing/fixture.vel has no such calls. It trusts the ranges
    # of each function k_, and only a loop over an array itself in the others.
    fixture = "vx_gpu_" not in vela
    fitting = fixture and place.startswith("k_")
    if fixture:
        each = re.search(rf"^fn {place}\([^\n]*\n    for (?:mut )?\w+ in (\w+) \{{", vela, re.M)
        limits = ["0", f"{each[1]}.len"] if each else ["0", "?"] * (1 + grid)
    else:
        limits = limits_of(vela, number, grid)
    limits = dict(enumerate(limits, 1))
    text = [f"static int run_{name}() {{", "    ulong args[40] = {};"]
    for n in sorted({int(n) for n in re.findall(r"args\[(\d+)\]", body)} - set(limits)):
        if not re.search(rf"len_\w+ = args\[{n}\]", body):
            text.append(f"    args[{n}] = {scalar(body, n)};")
    for metal, v, _ in arrays:
        # The program makes one slot for each total, and the kernel relies on it.
        text.append(f"    Array<{metal}> {v}({'8' if 'gpuTotals' in v else 'extent' if fitting else 'size()'});")
        found = re.search(rf"len_{v[2:]} = args\[(\d+)\]", body)
        if found:
            text.append(f"    args[{found[1]}] = {v}.count;")
    for low in sorted(limits)[::2]:
        named = re.fullmatch(r"(\w+)\.len", limits[low + 1])
        known = named and f"v_{named[1]}" in [v for _, v, _ in arrays]
        first = f"{limits[low]}ul" if limits[low].isdecimal() else "0"
        text += [f"    args[{low + 1}] = {f'v_{named[1]}.count' if known else 'extent' if fitting else 'limit()'};",
                 # A piece of a loop starts later than the loop, but never earlier.
                 f"    args[{low}] = {'0' if limits[low] == '0' else f'{first} + (below(3) ? 0 : below(extent + 1))'};",
                 f"    if (args[{low}] >= args[{low + 1}]) return 0;"]
    call = f"{name}(args, &fault, {''.join(v + '.data, ' for _, v, _ in arrays)}{'uint2(x, y)' if grid else 'x'});"
    row, column = ("args[2] - args[1]", "args[4] - args[3]") if grid else ("1ul", "args[2] - args[1]")
    text += ["    atomic_uint fault{0}, other{0};", "    const auto all = [&](atomic_uint &fault) {", "        turns = 0;",
             f"        for (ulong y = 0; y < {row} && y < 70; y++) for (ulong x = 0; x < {column} && x < 70; x++) {call}", "    };"]
    written = [v for _, v, stored in arrays if stored]
    text += ["    try {", "        checked_only = false;", "        all(fault);"]
    text += [f"        {v}.swap();" for v in written]
    text += ["        checked_only = true;", "        all(other);", "    } catch (int) { return 1; }"]
    text += ["    if (bool(fault) != bool(other)) return -1;", "    if (fault) return 2;"]
    text += [f"    if (!{v}.same()) return -1;" for v in written]
    return "\n".join([*text, "    return 3;", "}\n"])


def edges(source):
    """Where the tests at the start of a quick version and in vela_near end.
    Signed sums and products come closest to an overflow there."""
    found = {1}
    for below, most in re.findall(r"if \([\w\[\]]+(?: \+ (\d+)ul)? > (\d+)ul\)", source):
        found |= {int(below or 0), int(most) - int(below or 0)} - {0}
    return sorted(found)


def program(source, vela):
    """The C++ for all kernels of one Metal text, and their names."""
    kernels = list(KERNEL.finditer(source))
    text = re.sub(r"(?m)^( *(?:while|for) \(.*\{|do \{)$", r"\1 tick();", source)
    text = re.sub(r"if \((quick_k\d+\(.*\))\) return;", r"if (!checked_only && \1) { quick++; return; }", text)
    text = re.sub(r" \[\[\w+(\(\d+\))?\]\]", "", text).replace("kernel void", "static void")
    # The frame comes after the library and before the first kernel.
    at = text.index("using namespace metal;\n") + len("using namespace metal;\n")
    main = ["int main() {"]
    for kernel in kernels:
        name = kernel[2]
        main += ["    {", "        int found[4] = {};", "        quick = 0;", f"        for (int i = 0; i < {MANY}; i++) {{",
                 "            wild = i & 1;", "            extent = i % 7 ? below(12) : below(70);", f"            const int got = run_{name}();",
                 f'            if (got < 0) {{ printf("{name} quick version differs in run %d\\n", i); return 1; }}', "            found[got]++;", "        }",
                 f'        printf("{name} %d %d %d %lu\\n", found[1], found[2], found[3], quick);', "    }"]
    frame = FRAME.replace("EDGES", ", ".join(f"{x}ul" for x in edges(source)))
    return text[:at] + frame + text[at:] + "\n".join(driver(kernel, vela) for kernel in kernels) + "\n".join([*main, "}\n"]), [kernel[2] for kernel in kernels]


def execute(work, source, vela):
    """Compile and run all kernels of one Metal text."""
    with tempfile.TemporaryDirectory(dir=work) as directory:
        directory = Path(directory)
        (directory / "metal_stdlib").write_text(LIBRARY)
        text, _ = program(source, vela)
        (directory / "kernels.cpp").write_text(text)
        made = subprocess.run(["/usr/bin/clang++", "-std=c++20", "-O1", "-w", "-g1", "-fsanitize=address,undefined,float-cast-overflow",
                               "-fno-sanitize-recover=all", "-I", directory, directory / "kernels.cpp", "-o", directory / "kernels"],
                              capture_output=True, text=True)
        if made.returncode:
            raise AssertionError(made.stderr[:3000])
        return subprocess.run([directory / "kernels"], capture_output=True, text=True, timeout=300)


# One loop for each kind of check, and what the kernel looks like without it.
GUARDED = """fn gather(a: u32[], w: u64[], mut out: u32[]) { for i in 0..out.len { out[i] = a[w[i]] } }
fn limited(a: u32[], n: u64, mut out: u32[]) { for i in 0..n { out[i] = a[i] * u32(3) } }
fn rows(w: u64[], h: u64, c: u64, mut big: u64[]) { for y in 0..h { for x in 0..c { big[y * c + x] = w[x] + y } } }
fn signed(w: u64[], s: i64, mut big: u64[]) { for i in 0..w.len { big[i] = u64(i64(w[i]) * s) } }
fn divided(w: u64[], s: i64, mut big: u64[]) { for i in 0..w.len { big[i] = u64(i64(w[i]) / s) } }
fn shifted(w: u64[], k: u64, mut big: u64[]) { for i in 0..w.len { big[i] = w[i] << k } }
fn main() {}
"""
REMOVED = {
    "load": (r"vela_load\((v_a), (.*), len_a, trap\)", r"\1[\2]", "AddressSanitizer"),
    "store": (r"if \(\w+ >= len_out\) trap \|= 1u;", "", "AddressSanitizer"),
    "store in rows": (r"if \(\w+ >= len_big\) trap \|= 1u;", "", "AddressSanitizer"),
    "product of signed numbers": (r"(v_w\[\w+\]) \* ulong\(v_s\)", r"long(\1) * v_s", "signed integer overflow"),
    "division": (r"vela_divide\((long\(v_w\[\w+\]\)), v_s, zero, trap\)", r"\1 / v_s", "division by zero"),
    "shift": (r"\(v_k & 63ul\)", "v_k", "shift exponent"),
}
# A failed operation gives zero, or a number that was cut off. Here such a
# number meets an index whose range the quick version knows, a count that may
# wrap, or a signed number close to its limits.
RANGES = """fn divide(a: u32[], k: u64, mut out: u32[]) { for i in 0..out.len { t = (i + 1000) / k
 out[i] = a[t - 10] } }
fn divideLoaded(a: u32[], w: u64[], mut out: u32[]) { for i in 0..out.len { t = (i + 1000) / (w[i] & 3)
 out[i] = a[t - 10] } }
fn divideByte(a: u32[], b: u8[], mut out: u32[]) { for i in 0..b.len { t = (i + 1000) / b[i]
 out[i] = a[t - 2] } }
fn divideRow(a: u32[], k: u64, mut out: u32[]) { for i in 0..out.len { t = (i + 1000) / (k & 7)
 out[i] = a[t - 100] } }
fn narrowed(a: u32[], w: u64[], mut out: u32[]) { for i in 0..out.len { t = u64(u32((w[i] & 1) << 32 | 5))
 out[i] = a[t - 5] } }
fn signedDivide(a: u32[], s: i64, mut out: u32[]) { for i in 0..out.len { t = (i64(i) + 1000) / s
 if t > 10 { out[i] = a[u64(t - 10)] } } }
fn remainder(a: u32[], k: u64, mut out: u32[]) { for i in 0..out.len { t = (i + 7) % k
 out[i] = a[t] } }
fn remainderLast(a: u32[], k: u64, mut out: u32[]) { for i in 0..out.len { t = k - 1 - i % k
 out[i] = a[t] } }
fn shifted(a: u32[], k: u64, mut out: u32[]) { for i in 0..out.len { t = (i + 64) >> k
 out[i] = a[t - 1] } }
fn nearby(a: u32[], w: u64[], mut out: u32[]) { for i in 0..out.len { t = i64(w[i]) + i64(i)
 if t >= 3 && t < i64(a.len) { out[i] = a[u64(t - 3)] } } }
fn loaded(a: u32[], w: u64[], k: u64, mut out: u32[]) { for i in 0..out.len { t = 5
 if w[i + k] > 3 { t = 2 }
 out[i] = a[t + i - 2] } }
fn backwards(a: u32[], n: u64, mut out: u32[]) { for i in 0..n { out[i] = a[n - 1 - i] } }
fn folded(a: u32[], n: u64, mut out: u32[]) { for i in 0..out.len { t = 0
 for j in i..n { t = t + u64(a[n - 1 - j]) }
 out[i] = u32(t & 65535) } }
fn clamped(x: u64, n: u64) -> u64 { if x >= n { return n - 1 }
 return x }
fn edge(a: u32[], n: u64, mut out: u32[]) { for i in 0..out.len { out[i] = a[clamped(i + 3, n)] } }
fn window(a: u32[], n: u64, r: u64, mut out: u32[]) { for i in r..n - r { t = u32(0)
 for j in 0..2 * r + 1 { t = t + a[i + j - r] }
 out[i] = t } }
fn counted(a: u32[], n: u64, mut out: u32[]) { for i in 0..out.len { t = 3
 for j in 0..n { if a[j] > u32(9) { t = t - 1 } else { t = t + 1 } }
 out[i] = a[t] } }
fn grown(w: u64[], s: i64, n: u64, mut big: u64[]) { for i in 0..w.len { t = i64(0)
 for j in 0..n { t = t + i64(w[i]) * s }
 big[i] = u64(t) } }
fn twice(w: u64[], s: i64, mut big: u64[]) { for i in 0..w.len { t = i64(w[i])
 for j in 0..40 { t = t + t }
 big[i] = u64(t) + u64(s) } }
fn forward(w: u64[], mut big: u64[]) { for i in 0..w.len { big[i] = w[i] + 1
 big[i] = big[i] * 3 } }
fn skips(w: u64[], k: u64, mut big: u64[]) { for i in 0..w.len { t = 0
 for j in 0..w[i] % 9 { if j * 3 == k { continue }
  if t > 40 { break }
  t = t + j * k }
 big[i] = t } }
fn main() {}
"""


@undefined_test.NEEDED
class Kernels(order_test.Generated):
    """order_test.py writes the programs, and read does something else with them."""
    test_the_reader_misses_nothing_that_is_taken_out = None

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        os.environ.setdefault("ORDER_SEEDS", "1-12")

    def read(self, name, source):
        # Thousands of single operations take minutes to compile, and
        # undefined_test.py and operand_test.py look at each one.
        if not source or str(name).startswith("operands"):
            return 0
        _, kernels = program(source, self.programs[source])
        with self.subTest(name):
            done = execute(self.work, source, self.programs[source])
            self.assertEqual((done.returncode, done.stderr[:3000]), (0, ""), done.stdout[-300:])
            lines = [line.split() for line in done.stdout.splitlines()]
            self.assertEqual([line[0] for line in lines], kernels)
            self.seen["kernels"] += len(kernels)
            for column, kind in enumerate(("runs that took too long", "runs with a fault", "complete runs", "threads that a quick version finished"), 1):
                self.seen[kind] += sum(int(line[column]) for line in lines)
            self.assertTrue(any(line[3] != "0" for line in lines))
            self.seen["kernels that never completed"] += sum(line[3] == "0" for line in lines)
        return len(kernels)

    def test_failed_operations_and_known_ranges(self):
        path = self.work / "ranges.vel"
        path.write_text(RANGES)
        source = self.source(path)
        self.assertEqual(self.read("ranges", source), RANGES.count("for i in"))
        self.assertEqual(undefined.problems(source), [])

    def test_a_missing_check_is_noticed(self):
        path = self.work / "guarded.vel"
        path.write_text(GUARDED)
        source = self.source(path)
        vela = self.programs[source]
        whole = execute(self.work, source, vela)
        self.assertEqual((whole.returncode, whole.stderr), (0, ""))
        self.assertEqual(len(whole.stdout.splitlines()), GUARDED.count(" for i ") + GUARDED.count(" for y "))
        self.assertNotRegex(whole.stdout, r"(?m) 0 \d+$")
        for name, (check, without, report) in REMOVED.items():
            with self.subTest(name):
                changed = re.sub(check, without, source)
                self.assertNotEqual(changed, source)
                done = execute(self.work, changed, vela)
                self.assertNotEqual(done.returncode, 0)
                self.assertIn(report, done.stderr)


if __name__ == "__main__":
    unittest.main()
