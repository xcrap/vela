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
must store the same. Only with f32 may the checked one report what the other
does not, because it stops at every NaN, and the quick one only where a NaN is
stored or compared.

The quick version trusts one test at its start instead of testing each index.
So in many runs an array is as short as this test accepts. If a bound there is
too low by one, the kernel reads behind this array. The programs are those of
order_test.py.
"""
from pathlib import Path
import os
import re
import subprocess
import tempfile
import unittest

import order_test
import undefined_test

# The fault word of a run has one bit for each code that a thread reported.
ONLY_FLOAT = 1 << 4
LIBRARY = undefined_test.LIBRARY.replace("#include <cmath>\n", """#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <type_traits>
#include <utility>
""").replace("struct uint2 { uint low, high; uint2(uint a, uint b) : low(a), high(b) {} };", """
struct uint2 { uint x, y; uint2(uint a, uint b) : x(a), y(b) {} };
// A thread group has one thread, which gets to each barrier alone.
#define threadgroup
enum class mem_flags { mem_threadgroup };
inline void threadgroup_barrier(mem_flags) {}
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
static ulong extent, quick, shortest;
// The largest numbers that some quick version accepts, see edges below.
static const ulong edges[] = {EDGES};
static ulong number(int width) {
    if (!wild || below(2)) return below(2) ? below(4) : extent + below(3) - (extent != 0);
    const ulong kind = below(4);
    const ulong near = (kind > 1 ? 1ul << below(width) : kind ? below(16) : edges[below(sizeof edges / sizeof *edges)]) + below(3) - 1;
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
// Where a piece of a loop starts.
static ulong within(ulong first, ulong end) {
    if (below(3)) return first;
    const ulong late = end - below(70) - 1;
    return below(2) || late < first || late >= end ? first + below(extent + 1) : late;
}
static ulong limit() { return wild && below(8) == 0 ? number(64) : below(3) ? extent : below(extent + 1); }
// An array of exactly its length, so that Clang notices the first byte after it.
template <typename T> struct Array {
    ulong count;
    T *data, *kept;
    // Metal sees the bits of an f32 as a uint. Almost every small integer is a
    // subnormal f32, at which both versions stop before they can differ.
    Array(ulong n, bool reals = false) : count(n), data((T *)malloc(n * sizeof(T))), kept((T *)malloc(n * sizeof(T))) {
        for (ulong i = 0; i < n; i++) data[i] = T(reals ? real() : number(sizeof(T) * 8));
        keep();
    }
    ~Array() { free(data); free(kept); }
    void keep() { if (count) memcpy(kept, data, count * sizeof(T)); }
    void swap() { std::swap(data, kept); }
    bool same() { return !count || !memcmp(kept, data, count * sizeof(T)); }
};
"""
KERNEL = re.compile(r"^// (\w+)\nkernel void (vela_k(\d+))\((.*?)\)\n\{\n(.*?)^\}", re.M | re.S)
ARRAY = re.compile(r"^ *(const )?device (\w+) \*(v_\w+) \[\[buffer", re.M)
MANY = 400  # runs for each kernel
LONGEST = 400  # elements of an array whose shortest length is looked for
# What a quick version tests before it does anything else.
QUICK = r"^static bool quick_%s\(.*\)\n\{\n((?:    const ulong \w+ = args\[\d+\];\n|    const uint zero = uint\(args\[\d+\]\);\n|    if \(.*\) return false;\n)+)"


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


def holds_reals(metal, v, body):
    """Whether an array gets f32 numbers, as the second argument of Array."""
    if metal != "uint" or not re.search(r"\b(float|vela_take|as_type<float>)\b", body):
        return ""
    # An element may also reach f32 arithmetic through a name or a function.
    return ", true" if re.search(rf"\b(vela_take|as_type<float>)\((vela_load\()?{v}\b", body) else ", below(2)"


def driver(kernel, vela, source):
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
    tests = re.search(QUICK % name.removeprefix("vela_"), source, re.M)
    text = [f"static bool starts_{name}(const ulong *args)\n{{\n{tests[1] if tests else ''}    return true;\n}}",
            f"static int run_{name}() {{", "    ulong args[40] = {};"]
    # The bridge keeps the word behind the last argument at zero, like args here.
    # A word that is read a second time is an argument and gets a value.
    zero = {int(n) for n in re.findall(r"const uint zero = uint\(args\[(\d+)\]\);", body) if body.count(f"args[{n}]") == 1}
    for n in sorted({int(n) for n in re.findall(r"args\[(\d+)\]", body)} - set(limits) - zero):
        if not re.search(rf"len_\w+ = args\[{n}\]", body):
            text.append(f"    args[{n}] = {scalar(body, n)};")
    measured, elements = {}, {}
    for _, v, _ in arrays:
        # The program makes one slot for each total, and the kernel relies on it.
        # If the kernel uses nothing but the length of an array, it may be any
        # length. Such an array has no elements here.
        unread = not fitting and not re.search(rf"\b{v}\b", re.sub(r"if \(quick_.*", "", body))
        elements[v] = "0" if unread else f"n{v}"
        text.append(f"    ulong n{v} = {'8' if 'gpuTotals' in v else 'extent' if fitting else 'size()'};")
        if unread:
            text.append(f"    if (wild && below(2)) n{v} = edges[below(sizeof edges / sizeof *edges)] + below(3) - 1;")
        found = re.search(rf"len_{v[2:]} = args\[(\d+)\]", body)
        if found:
            if not unread:
                measured[v] = found[1]
            text.append(f"    args[{found[1]}] = n{v};")
    for low in sorted(limits)[::2]:
        named = re.fullmatch(r"(\w+)\.len", limits[low + 1])
        known = named and f"v_{named[1]}" in [v for _, v, _ in arrays]
        first = f"{limits[low]}ul" if limits[low].isdecimal() else "0"
        text += [f"    args[{low + 1}] = {f'nv_{named[1]}' if known else 'extent' if fitting else 'limit()'};",
                 # A piece of a loop starts later than the loop, but never earlier.
                 f"    args[{low}] = {'0' if fixture else f'within({first}, args[{low + 1}])'};",
                 f"    if (args[{low}] >= args[{low + 1}]) return 0;"]
        if known:
            measured.pop(f"v_{named[1]}", None)
    if tests and not fitting:
        # Find the shortest arrays that the quick version accepts.
        text += ["    if (below(4)) {"]
        for v, at in measured.items():
            text += [f"        const ulong old{v} = args[{at}];", f"        args[{at}] = {LONGEST};"]
        text += [f"        if (starts_{name}(args)) {{"]
        for v, at in measured.items():
            text += [f"            if (below(8)) for (args[{at}] = 0; !starts_{name}(args);) args[{at}]++;",
                     f"            shortest += args[{at}] != 0 && args[{at}] != {LONGEST};"]
        text += ["        } else {", *(f"            args[{at}] = old{v};" for v, at in measured.items()), "        }"]
        text += [f"        n{v} = args[{at}];" for v, at in measured.items()] + ["    }"]
    text += [f"    Array<{metal}> {v}({elements[v]}{holds_reals(metal, v, body)});" for metal, v, _ in arrays]
    call = f"{name}(args, &fault, {''.join(v + '.data, ' for _, v, _ in arrays)}{'uint2(x, y)' if grid else 'x'});"
    row, column = ("args[2] - args[1]", "args[4] - args[3]") if grid else ("1ul", "args[2] - args[1]")
    text += ["    atomic_uint fault{0}, other{0};", "    const auto all = [&](atomic_uint &fault) {", "        turns = 0;",
             f"        for (ulong y = 0; y < {row} && y < 70; y++) for (ulong x = 0; x < {column} && x < 70; x++) {call}", "    };"]
    written = [v for _, v, stored in arrays if stored]
    text += ["    try {", "        checked_only = false;", *(tabled(name, source, arrays, grid) or ["        all(fault);"])]
    text += [f"        {v}.swap();" for v in written]
    text += ["        checked_only = true;", "        all(other);", "    } catch (int) { return 1; }"]
    text += [f"    if (bool(fault) != bool(other)) return !fault && other == {ONLY_FLOAT} ? 2 : -1;", "    if (fault) return 2;"]
    text += [f"    if (!{v}.same()) return -1;" for v in written]
    return "\n".join([*text, "    return 3;", "}\n"])


def tabled(name, source, arrays, grid):
    """Run the version with tables, if there is one, for the same iterations.
    Such a kernel has no quick version, so this takes the place of its run."""
    found = re.search(rf"^kernel void {name}_table\((.*?)\)\n\{{\n(.*?)^\}}", source, re.M | re.S)
    if not found:
        return []
    types = {v: metal for metal, v, _ in arrays}
    tables = re.findall(r"threadgroup atomic_uint \*t_(\w+) \[\[threadgroup\(\d+\)\]\]", found[1])
    share = re.search(r"share = args\[(\d+)\];", found[2])[1]
    passed = "".join([*(f"{v}.data, " for v in types), *(f"(atomic_uint *)t{v}.data, " for v in tables)])
    text = ["        turns = 0;", "        const ulong ends[] = {args[2], args[4]};", f"        const ulong share = args[{share}] = below(20) + 1;"]
    text += [f"        if (args[{k}] - args[{k - 1}] > 70) args[{k}] = args[{k - 1}] + 70;" for k in ((2, 4) if grid else (2,))]
    # A group may reach behind the end of the range.
    row, column = ("args[2] - args[1]", "args[4] - args[3]") if grid else ("0ul", "args[2] - args[1]")
    text += [f"        for (ulong y = 0; y <= {row}; y++) for (ulong x = 0; x * share <= {column} + share; x++) {{"]
    # Each run starts with a table full of something else.
    text += [f"            Array<uint> t{v}(nv_{v} * {2 if types['v_' + v] == 'ulong' else 1});" for v in tables]
    text += [f"            {name}_table(args, &fault, {passed}{'uint2(x, y), 0, uint2(1, 1)' if grid else 'x, 0, 1'});", "        }"]
    return [*text, "        args[2] = ends[0];", "        args[4] = ends[1];"]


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
    report = "atomic_store_explicit(fault, ctz(trap) + 1, memory_order_relaxed);"
    if text.count(report) != 1:
        raise AssertionError("vela_report looks different")
    text = text.replace(report, "fault->fetch_or(1u << (ctz(trap) + 1));")
    # The frame comes after the library and before the first kernel.
    at = text.index("using namespace metal;\n") + len("using namespace metal;\n")
    main = ["int main() {"]
    for kernel in kernels:
        name = kernel[2]
        main += ["    {", "        int found[4] = {};", "        quick = shortest = 0;", f"        for (int i = 0; i < {MANY}; i++) {{",
                 "            wild = i & 1;", "            extent = i % 7 ? below(12) : below(70);", f"            const int got = run_{name}();",
                 f'            if (got < 0) {{ printf("{name} quick version differs in run %d\\n", i); return 1; }}', "            found[got]++;", "        }",
                 f'        printf("{name} %d %d %d %lu %lu\\n", found[1], found[2], found[3], quick, shortest);', "    }"]
    frame = FRAME.replace("EDGES", ", ".join(f"{x}ul" for x in edges(source)))
    return text[:at] + frame + text[at:] + "\n".join(driver(kernel, vela, source) for kernel in kernels) + "\n".join([*main, "}\n"]), [kernel[2] for kernel in kernels]


def execute(work, source, vela):
    """Compile and run all kernels of one Metal text."""
    with tempfile.TemporaryDirectory(dir=work) as directory:
        directory = Path(directory)
        (directory / "metal_stdlib").write_text(LIBRARY)
        text, _ = program(source, vela)
        (directory / "kernels.cpp").write_text(text)
        # Clang does not know the Metal pragma that keeps a * b + c at two roundings.
        made = subprocess.run(["/usr/bin/clang++", "-std=c++20", "-O1", "-ffp-contract=off", "-w", "-g1", "-fsanitize=address,undefined,float-cast-overflow",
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
    "product of signed numbers": (r"(v_w\[\w+ \^ zero\]) \* ulong\(v_s\)", r"long(\1) * v_s", "signed integer overflow"),
    "division": (r"vela_divide\((long\(v_w\[\w+ \^ zero\]\)), v_s, zero, trap\)", r"\1 / v_s", "division by zero"),
    "shift": (r"\(v_k & 63ul\)", "v_k", "shift exponent"),
}
# The loops of bound_program.vel whose quick version never finishes. In the
# first two some iteration always traps. In the others the bound is higher than
# needed.
NEVER = {"throughFour", "beforeStart", "limits2", "limits3"}
# Sizes of arrays and loops, iterations of a loop that counts, what fits a uint,
# and arguments of type i64, with 1048576 added.
LIMITS = {"1073741824", "16777216", "0xffffffff", "2097152"}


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
            # What Clang or the comparison of both versions says, before all the rest.
            reports = re.findall(r"ERROR: (AddressSanitizer: .*)|(runtime error: .*)|(.* quick version differs .*)", done.stderr + done.stdout)
            self.assertEqual(["".join(report)[:200] for report in reports], [], re.sub(r"(?m)^vela_k.*\n", "", done.stdout) + done.stderr[:3000])
            self.assertEqual((done.returncode, done.stderr[:3000]), (0, ""), done.stdout[-300:])
            lines = [line.split() for line in done.stdout.splitlines()]
            self.assertEqual([line[0] for line in lines], kernels)
            self.seen["kernels"] += len(kernels)
            for column, kind in enumerate(("runs that took too long", "runs with a fault", "complete runs", "threads that a quick version finished", "arrays of the shortest length"), 1):
                self.seen[kind] += sum(int(line[column]) for line in lines)
            self.assertTrue(any(line[3] != "0" for line in lines))
            self.seen["kernels that never completed"] += sum(line[3] == "0" for line in lines)
            if str(name).endswith("bound_program.vel"):
                self.bounds(source, lines)
        return len(kernels)

    def bounds(self, source, lines):
        """Each loop has to take its quick version, and with the shortest arrays if this tests a length."""
        names = {kernel[2]: kernel[1] for kernel in KERNEL.finditer(source)}
        self.assertEqual({names[line[0]] for line in lines if line[4] == "0"} - NEVER, set())
        for line in lines:
            tests = re.search(QUICK % line[0].removeprefix("vela_"), source, re.M)[1]
            if ">= len_" in tests and names[line[0]] not in NEVER:
                self.assertNotEqual(line[5], "0", names[line[0]])
        # No test has arrays that reach these.
        self.assertEqual(set(re.findall(r" > (\w+)ul\) return false;", source)), LIMITS)
        self.assertEqual(set(re.findall(r" \+ (\d+)ul > 2097152ul\)", source)), {"1048576"})
        # No run takes 16777216 turns. So look for the limit of each inner loop
        # outside of a branch that ends at a length or at an argument.
        limited = {"len": 0, "wide": 0}
        for name, text in re.findall(r"^static bool quick_(k\d+)\(.*?\n\{\n(.*?)^\}", source, re.M | re.S):
            for line in re.findall(r"^    for \(.*", text, re.M):
                found = re.search(r"\buint\((len)_(\w+)\)", line) or re.search(r"end\d+ = (?:vela_span\(\w+, )?(v)_(\w+)[,;]", line)
                if not found:
                    continue
                kind = {"len": "len", "v": "wide"}[found[1]]
                if f"const ulong {kind}_{found[2]} = " in text:
                    self.assertIn(f"    if ({kind}_{found[2]} > 16777216ul) return false;", text, f"{names['vela_' + name]}: {line}")
                    limited[kind] += 1
        self.assertGreater(min(limited.values()), 0)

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

    def test_a_wrong_quick_version_with_f32_is_noticed(self):
        path = self.work / "reals.vel"
        path.write_text("fn scaled(a: f32[], mut out: f32[]) { for i in 0..out.len { out[i] = a[i] * f32(3.0) + f32(1.0) } }\nfn main() {}\n")
        source = self.source(path)
        vela = self.programs[source]
        whole = execute(self.work, source, vela)
        self.assertEqual((whole.returncode, whole.stderr), (0, ""))
        _, _, _, complete, *_ = whole.stdout.split()
        self.assertGreater(int(complete), MANY // 2)
        start = source.index("static bool quick_k")
        end = source.index("\n}\n", start)
        quick = source[start:end]
        for name, changed in {"another sum": re.sub(r"(\* \S+\)) \+ ", r"\1 - ", quick),
                              "a fault that is none": quick.replace("    return true;", "    vela_report(fault, 8u);\n    return true;")}.items():
            with self.subTest(name):
                self.assertNotEqual(changed, quick)
                done = execute(self.work, source[:start] + changed + source[end:], vela)
                self.assertIn("quick version differs", done.stdout)


if __name__ == "__main__":
    unittest.main()
