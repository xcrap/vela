"""Run loops that update shared elements of an array on the device and compare every element with the CPU.

    python3 -B packages/vela/bootstrap/gpu/updates_test.py

plan_test.py checks which of these loops the planner accepts. Here many threads
meet at one element or at a few, several updates follow each other, and a fault
comes after other threads have already changed the array.
"""
import itertools
import re
import unittest

import combine_test
from metal import needs_device

# The loop and what it may use: a and w hold random values, n is their length
# and m the number of elements that the updates can reach.
PARAMETERS = "a: u32[], w: u64[], f: f32[], n: u64, m: u64, mut bins: u32[], mut more: u32[], mut wide: u64[], mut out: u32[]"
LOOPS = {
    "count": "for i in 0..n { bins[u64(a[i]) % m] = bins[u64(a[i]) % m] + u32(1) }",
    "local index": "for i in 0..n { j = w[i] % m\n bins[j] = bins[j] + a[i] }",
    "other side": "for i in 0..n { j = w[i] % m\n bins[j] = a[i] + bins[j] }",
    "difference": "for i in 0..n { j = w[i] % m\n bins[j] = bins[j] - a[i] + u32(3) }",
    "elements": "for x in a { j = u64(x >> 3) % m\n bins[j] = bins[j] + x }",
    # Threads that share the first element differ in the second.
    "channels": "for i in 0..n { p = a[i]\n r = u64(p & u32(255)) % m\n g = u64(p >> 8 & u32(255)) % m\n b = u64(p >> 16 & u32(255)) % m\n"
                " bins[r] = bins[r] + u32(1)\n bins[g] = bins[g] + p\n bins[b] = bins[b] + u32(i & 65535) }",
    "nearly all the same": "for i in 0..n { j = 0\n if w[i] & 31 == 7 { j = w[i] >> 9 }\n bins[j % m] = bins[j % m] + a[i] }",
    "branches": "for i in 0..n { j = w[i] % m\n if a[i] & u32(1) == u32(0) { bins[j] = bins[j] + u32(5) } else { bins[m - 1 - j] = bins[m - 1 - j] + a[i] } }",
    "continue": "for i in 0..n { j = w[i] % m\n bins[j] = bins[j] + u32(1)\n if a[i] & u32(3) == u32(0) { continue }\n bins[j] = bins[j] + a[i] }",
    "inner loop": "for i in 0..n { for k in 0..w[i] & 7 { j = (w[i] >> k) % m\n bins[j] = bins[j] + u32(k + 1) } }",
    # Metal gets such an address wrong if it sees the subtraction, see semantics.md.
    "backwards": "for i in 0..n { for k in 0..w[i] & 7 { j = (w[i] % m + m - 1 - k % m) % m\n bins[j] = bins[j] + a[i]\n wide[j] = wide[j] + w[i] } }",
    "backwards in 32 bits": "for i in 0..n { k = u32(0)\n while k < a[i] & u32(7) { j = (w[i] % m + m - 1 - u64(k) % m) % m\n bins[j] = bins[j] + a[i]\n wide[j] = wide[j] + w[i]\n k = k + u32(1) } }",
    "backwards in known steps": "for i in 0..n { x = w[i] % m\n for k in 0..6 { j = (x + m - 1 - k % m) % m\n bins[j] = bins[j] + a[i]\n wide[j] = wide[j] + w[i] } }",
    "grid": "for y in 0..n / 50 { for x in 0..50 { j = w[y * 50 + x] % m\n bins[j] = bins[j] + a[y * 50 + x] } }",
    "flat grid": "for y in 0..3 { for x in 0..n / 3 { j = w[y * (n / 3) + x] % m\n bins[j] = bins[j] + a[y * (n / 3) + x] } }",
    "many updates": "for i in 0..n { " + "\n ".join(f"bins[(w[i] + {k}) % m] = bins[(w[i] + {k}) % m] + a[i]" for k in range(40)) + " }",
    "too many updates": "for i in 0..n { " + "\n ".join(f"bins[(w[i] + {k}) % m] = bins[(w[i] + {k}) % m] + a[i]" for k in range(41)) + " }",
    "before an inner loop": "for y in 0..n / 50 { j = w[y] % m\n bins[j] = bins[j] + a[y]\n for x in 0..50 { bins[x % m] = bins[x % m] + a[y * 50 + x] } }",
    "read before": "for i in 0..n { j = w[i] % m\n old = bins[j]\n bins[j] = old + a[i] }",
    "read long before": "for i in 0..n { old = bins[w[i] % m]\n x = a[i] & u32(1023)\n out[i] = x\n y = x * u32(3) + u32(1)\n bins[w[i] % m] = y + old - x }",
    "named result": "for i in 0..n { j = w[i] % m\n next = bins[j] + a[i]\n bins[j] = next }",
    "both names": "for i in 0..n { j = w[i] % m\n old = bins[j]\n next = old ^ a[i]\n bins[j] = next }",
    "one after the other": "for i in 0..n { p = a[i]\n r = u64(p & u32(255)) % m\n g = u64(p >> 8 & u32(255)) % m\n x = bins[r]\n bins[r] = x + u32(1)\n y = bins[g]\n bins[g] = y + p }",
    "read in a branch": "for i in 0..n { j = w[i] % m\n if a[i] & u32(1) == u32(0) { old = bins[j]\n bins[j] = old + a[i] } }",
    "read in an inner loop": "for i in 0..n { for k in 0..w[i] & 7 { old = bins[(w[i] >> k) % m]\n bins[(w[i] >> k) % m] = old - u32(k + 1) } }",
    "fixed element": "for i in 0..n { bins[m - 1] = bins[m - 1] + a[i] }",
    "neighbors": "for i in 0..n { bins[i / 3 % m] = bins[i / 3 % m] + a[i] }",
    "two arrays": "for i in 0..n { j = w[i] % m\n bins[j] = bins[j] + u32(1)\n more[m - 1 - j] = more[m - 1 - j] ^ a[i] }",
    "own element": "for i in 0..n { j = w[i] % m\n out[i] = a[i] * u32(3)\n bins[j] = bins[j] + u32(1) }",
    # Three tables with odd lengths, which together take all the memory of a group.
    "three arrays": "for i in 0..n { j = w[i] % m\n bins[j] = bins[j] + u32(1)\n more[m - 1 - j] = more[m - 1 - j] + a[i]\n wide[j] = wide[j] + w[i] }",
    "sum": "t = 5\nfor i in 0..n { j = w[i] % m\n t = t + w[i]\n bins[j] = bins[j] + u32(1) }\nout[0] = u32(t & 4294967295)",
    "or": "for i in 0..n { j = w[i] % m\n bins[j] = bins[j] | (a[i] & a[(i + 1) % n] & u32(1048560)) }",
    "xor": "for i in 0..n { j = w[i] % m\n bins[j] = bins[j] ^ a[i] }",
    "and": "for i in 0..n { j = w[i] % m\n bins[j] = bins[j] & (a[i] | a[(i + 1) % n] | u32(65535)) }",
    "u64 or": "for i in 0..n { j = w[i] % m\n wide[j] = wide[j] | (w[i] & w[(i + 1) % n] & 72057594037923840) }",
    "u64 count": "for i in 0..n { j = u64(a[i]) % m\n wide[j] = wide[j] + 1 }",
    # About every second addition to a lower half carries.
    "u64 sum": "for i in 0..n { j = u64(a[i]) % m\n wide[j] = wide[j] + w[i] }",
    "u64 carries": "for i in 0..n { j = u64(a[i]) % m\n wide[j] = wide[j] + 4294967295 }",
    "u64 upper half": "for i in 0..n { j = u64(a[i]) % m\n wide[j] = wide[j] + (w[i] << 32) }",
    "u64 difference": "for i in 0..n { j = u64(a[i]) % m\n wide[j] = wide[j] - w[i] + 3 }",
    "u64 both ways": "for i in 0..n { j = u64(a[i]) % m\n if w[i] & 1 == 0 { wide[j] = wide[j] - 1 } else { wide[j] = wide[j] + 1 } }",
    "u64 bins": "for i in 0..n { p = u64(a[i])\n wide[(p & 255) % m] = wide[(p & 255) % m] + 1\n wide[(p >> 8 & 255) % m] = wide[(p >> 8 & 255) % m] + w[i] }",
    "u64 xor": "for i in 0..n { j = u64(a[i]) % m\n wide[j] = wide[j] ^ w[i] }",
    "u64 and": "for i in 0..n { j = u64(a[i]) % m\n wide[j] = wide[j] & (w[i] | w[(i + 1) % n] | 16777215) }",
    "set of bits": "for i in 0..n { x = w[i] % (m * 64)\n wide[x >> 6] = wide[x >> 6] | (1 << (x & 63)) }",
}
# These get no tables, most because the steps of their inner loops are not known.
UNKNOWN = ("inner loop", "backwards", "backwards in 32 bits", "read in an inner loop", "too many updates")
SIZES = (300007, 1, 2, 31, 32, 33, 64, 1000, 4103)
# The last is one u32 more than the memory of a group holds.
ELEMENTS = (1, 2, 3, 5, 16, 256, 2047, 5003, 8193)


def program():
    text, calls = [combine_test.FILL], []
    for at, loop in enumerate(LOOPS.values()):
        text.append(f"fn work{at}({PARAMETERS}) {{\n{loop}\n}}")
        calls.append(f"work{at}(a, w, f, n, m, mut bins, mut more, mut wide, mut out)\nshow(mut bins, mut more, mut wide, mut out)")
    # Print and change every element, so that no loop starts from zeros.
    text.append("""fn show(mut bins: u32[], mut more: u32[], mut wide: u64[], mut out: u32[]) {
    sum = 1469598103934665603
    i = 0
    while i < bins.len {
        sum = (sum ^ u64(bins[i])) * 1099511628211
        sum = (sum ^ u64(more[i])) * 1099511628211
        sum = (sum ^ wide[i]) * 1099511628211
        bins[i] = bins[i] * u32(5) + u32(4294967200)
        wide[i] = wide[i] * 5 + 18446744073709551000
        i = i + 1
    }
    i = 0
    while i < out.len {
        sum = (sum ^ u64(out[i])) * 1099511628211
        i = i + 1
    }
    print(sum)
}""")
    runs = "\n".join(f"one({n}, {m})" for n in SIZES for m in ELEMENTS)
    text.append("fn one(n: u64, m: u64) {\na = u32s(n)\nw = array(n)\nf = f32s(n)\nbins = u32s(m)\nmore = u32s(m)\nwide = array(m)\nout = u32s(n)\n"
                "fill(mut a, mut w)\n" + "\n".join(calls) + f"\n}}\nfn main() {{\n{runs}\n}}\n")
    return "\n".join(text)


# The element at argument 1 is spoiled in every second step. Argument 2 is the
# number of bins. A few of them are copied for the device, so a fault only
# drops the copy. The device changes a large array in place, and the bridge
# has to restore it.
BINS = (37, 200003)
SPOILED = combine_test.FILL + """fn work(a: u32[], w: u64[], f: f32[], far: u64[], mut bins: u32[], mut wide: u64[]) {
    for i in 0..a.len {
        j = w[i] % bins.len
        bins[j] = bins[j] + a[i]
        LOOP
        wide[j] = wide[j] ^ w[i]
    }
}
fn main() {
    given = scan.integer(arg(1), 0)
    at = u64(given.value)
    number = scan.integer(arg(2), 0)
    count = u64(number.value)
    a = u32s(300007)
    w = array(a.len)
    f = f32s(a.len)
    far = array(a.len)
    bins = u32s(count)
    wide = array(count)
    fill(mut a, mut w)
    i = 0
    while i < a.len {
        f[i] = f32(f64(w[i] & 1023)) - f32(511.5)
        far[i] = w[i] % bins.len
        i = i + 1
    }
    good = f[at]
    for step in 0..6 {
        f[at] = good
        far[at] = 0
        if step & 1 == 1 {
            SPOIL
        }
        work(a, w, f, far, mut bins, mut wide)
        sum = 7
        i = 0
        while i < bins.len {
            sum = (sum ^ u64(bins[i])) * 1099511628211 ^ wide[i]
            i = i + 1
        }
        print(sum)
    }
}
"""
FAULTS = (
    ("fault", "if f[i] + f32(1.0) > f32(2.0) { bins[far[i]] = bins[far[i]] + u32(1) }"),
    # The fault waits while the thread goes on.
    ("skipped", "x = f[i] + f32(1.0)\n if i & 1 == 0 { continue }\n if x > f32(2.0) { bins[3] = bins[3] + u32(1) }"),
    ("nested", "x = f32(0.0)\n for k in 0..3 { x = x + f[i]\n bins[k] = bins[k] + u32(1)\n if k == 1 { break } }\n if x > f32(2.0) { bins[3] = bins[3] + u32(1) }"),
)
TRAPS = (
    ("bounds", "bins[far[i]] = bins[far[i]] + u32(1)", "far[at] = bins.len"),
    ("bounds_before", "old = bins[far[i]]\n bins[far[i]] = old + u32(1)", "far[at] = bins.len"),
    ("bounds_far", "bins[far[i]] = bins[far[i]] + u32(1)", "far[at] = ~0"),
    # Index zero in the lower half only.
    ("bounds_wide", "wide[far[i]] = wide[far[i]] ^ 1", "far[at] = 4294967296"),
    ("value", "bins[j] = bins[j] + u32(w[i] / (far[i] + 1) & 255)", "far[at] = ~0"),
)


@needs_device()
class Updated(combine_test.Programs):
    def test_every_form(self):
        programs = self.build("forms", program(), VELA_GPU_TEST="1")
        # Without tables, with all that fit, and as the bridge decides.
        for tables in ("no", "yes", ""):
            trace = self.same(programs, VELA_GPU_TABLES=tables)
            self.assertNotIn("reason=", trace)
            for at, name in enumerate(LOOPS):
                # Short arrays make no row.
                sizes = [size for size in SIZES if size >= {"grid": 50, "before an inner loop": 50, "flat grid": 3}.get(name, 1)]
                bytes = {"backwards in known steps": 12, "two arrays": 8, "three arrays": 16}.get(name, 8 if "wide" in LOOPS[name] else 4)
                # Only long loops are worth tables. One of these has two dimensions.
                steps = {"before an inner loop": 1 / 50, "backwards in known steps": 6}.get(name, 1)
                counted = sum(m * bytes <= 32768 and (tables == "yes" or size * steps >= max(16384, 8 * m * bytes))
                              for size in sizes for m in ELEMENTS) if tables != "no" and name not in UNKNOWN else 0
                with self.subTest(name, tables=tables):
                    ran = re.findall(rf"^vela-gpu: dispatch kernel=vela_k\d+(\w*) place=work{at} ", trace, re.M)
                    self.assertEqual((len(ran), ran.count("_table")), (len(sizes) * len(ELEMENTS), counted))
            self.assertRegex(trace, r"n=300007 .* pieces=([2-9]|\d\d)")

    def test_pieces_with_tables(self):
        # A piece of any length runs in whole thread groups, and the threads
        # behind its end must not count the iterations of the next one.
        updates = "\n ".join(f"bins[(x + {k}) % m] = bins[(x + {k}) % m] + u32(x & 255)" for k in range(40))
        loops = (f"for i in 0..w.len {{ x = w[i]\n {updates} }}",
                 f"for y in 0..5 {{ for i in 0..w.len / 5 {{ x = w[y * (w.len / 5) + i]\n {updates} }} }}",
                 f"for y in 0..w.len / 1000 {{ for i in 0..1000 {{ x = w[y * 1000 + i]\n {updates} }} }}",
                 # A row is too short for threads with two iterations.
                 f"for y in 0..w.len / 40 {{ for i in 0..40 {{ x = w[y * 40 + i]\n {updates} }} }}")
        text = [f"fn work{at}(w: u64[], m: u64, mut bins: u32[]) {{\n{loop}\n}}" for at, loop in enumerate(loops)]
        calls = "\n".join(f"work{at}(w, 769, mut bins)\nfor i in 0..bins.len {{ sum = (sum ^ u64(bins[i])) * 1099511628211 }}\nprint(sum)" for at in range(len(loops)))
        text.append("fn main() {\nw = array(2000000)\nfor i in 0..w.len { w[i] = (i * 11400714819323198485) >> 11 }\nbins = u32s(769)\nsum = 7\n"
                    f"for turn in 0..3 {{\n{calls}\n}}\n}}\n")
        trace = self.same(self.build("pieces", "\n".join(text)))
        for at in range(len(loops)):
            self.assertRegex(trace, rf"kernel=vela_k\d+_table place=work{at} .* pieces=([3-9]|\d\d)")

    def test_one_loop(self):
        programs = self.build("one", """fn work(w: u64[], mut bins: u32[]) {
    for i in 0..w.len { bins[w[i] & 7] = bins[w[i] & 7] + u32(1) }
}
fn main() {
    w = array(20000)
    bins = u32s(8)
    for i in 0..w.len { w[i] = i * i >> 3 }
    for step in 0..3 { work(w, mut bins) }
    for x in bins { print(x) }
}
""", VELA_GPU_TEST="1")
        # If the shader for tables is missing, the version without them still runs
        # on the device. The first shader that the program asks for fills w.
        for point, suffix in (("", "_table"), ("pipeline:2", "")):
            trace = self.same(programs, VELA_GPU_FAIL=point)
            self.assertEqual(re.findall(r"^vela-gpu: (\w+) kernel=vela_k\d+(\w*) place=work ", trace, re.M), [("dispatch", suffix)] * 3)
        # With this setting, a shader that reads behind its arguments gets a zero.
        # Otherwise it may get a number so large that one thread does everything,
        # which is right but takes 400 times as long.
        want = self.run_one(programs[0])
        got = self.run_one(programs[1], VELA_GPU="force", MTL_SHADER_VALIDATION="1")
        self.assertEqual((got.returncode, got.stdout), (want.returncode, want.stdout))

    def spoiled(self, name, loop, spoil, **variables):
        return self.build(name, "import scan\n" + SPOILED.replace("LOOP", loop).replace("SPOIL", spoil), **variables)

    def test_fault_undoes_every_update(self):
        for name, loop in FAULTS:
            programs = self.spoiled(name, loop, "f[at] = f32FromBits(u32(5))")
            for at, count in itertools.product((0, 1, 31, 32, 150000, 300006), BINS):
                with self.subTest(name=name, at=at, count=count):
                    trace = self.same(programs, at, count)
                    self.assertEqual(len(re.findall(r"^vela-gpu: dispatch .* place=work ", trace, re.M)), 3, trace)
                    self.assertEqual(len(re.findall(r"^vela-gpu: fallback .* place=work reason=fault code=4", trace, re.M)), 3, trace)

    def test_spent_budget_undoes_every_update(self):
        # One thread turns six million times and changes elements on the way.
        programs = self.spoiled("spent", "k = far[i]\n while k >= bins.len {\n if k % 1000003 == 7 { bins[3] = bins[3] + u32(1) }\n k = k - 1 }\n"
                                "bins[k % bins.len] = bins[k % bins.len] + u32(1)", "far[at] = 6000000")
        for at, count in itertools.product((0, 150000, 300006), BINS):
            with self.subTest(at=at, count=count):
                trace = self.same(programs, at, count)
                self.assertEqual(len(re.findall(r"^vela-gpu: fallback .* place=work reason=fault code=5", trace, re.M)), 3, trace)

    def test_trap_ends_the_program_like_the_cpu(self):
        for name, loop, spoil in TRAPS:
            programs = self.spoiled(name, loop, spoil)
            for at, count in itertools.product((0, 32, 300006), BINS):
                with self.subTest(name=name, at=at, count=count):
                    want = self.run_one(programs[0], at, count)
                    self.assertNotEqual(want.returncode, 0)
                    self.assertEqual(len(want.stdout.split()), 1)
                    self.assertIn("reason=fault", self.same(programs, at, count))

    def test_lost_device_undoes_every_update(self):
        programs = self.spoiled("lost", FAULTS[0][1], "f[at] = f32(9.0)", VELA_GPU_TEST="1")
        for point in ("library", "pipeline", "buffer", "encoder", "wrap", "copy", "snapshot", "command", "fault",
                      "pipeline:0", "encoder:0", "command:0", "command:1", "command:2", "fault:0", "fault:1"):
            for count in BINS:
                with self.subTest(point=point, count=count):
                    self.same(programs, 5, count, VELA_GPU_FAIL=point)
        # A failure after the device has changed elements must really happen here.
        self.assertRegex(self.same(programs, 5, BINS[1], VELA_GPU_FAIL="command:0"), r"fallback .* place=work ")


if __name__ == "__main__":
    unittest.main()
