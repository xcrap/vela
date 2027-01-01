"""Cross-check the Vela optimizer against scalar self-hosted output."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import BIN, EMULATE

HERE = Path(__file__).resolve().parent
RUN = ["qemu-aarch64", "-L", "/"] if EMULATE else []


class Optimizer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        self.runtime = self.work / "runtime.s"
        self.runtime.write_bytes(subprocess.check_output(["sh", HERE / "runtime.sh"]))

    def tool(self, *args):
        return subprocess.check_output([*RUN, *args], cwd=self.work, timeout=30)

    def verify(self, code, failure=False):
        source = self.work / "fixture.vel"
        source.write_text(code)
        base = self.work / "base.s"
        final = self.work / "final.s"
        base.write_bytes(self.tool(BIN / "vela-core", "--hosted", source))
        final.write_bytes(self.tool(BIN / "vela-optimize", base))
        results = []
        for asm in (base, final):
            app = Path(tempfile.mkdtemp(dir=self.work)) / asm.stem
            self.tool(BIN / "vela-core-link", asm, "-o", app, "--kernel", self.runtime)
            app.chmod(0o700)
            proc = subprocess.run([*RUN, app], cwd=self.work, capture_output=True, timeout=10)
            self.assertEqual(proc.returncode != 0, failure, proc.stderr)
            results.append((proc.returncode, proc.stdout, proc.stderr))
        self.assertEqual(*results)
        return base.read_text(), final.read_text(), results[0][1].decode()

    def test_indexed_dictionary_updates(self):
        _, asm, output = self.verify("""
fn main() {
    keys = dict()
    ids = dict(128)
    copies = dict(128)
    counts = dict()
    for i in 0..103 { keys["item" + text(i)] = i }
    // A previous equal key has a different address and insertion index.
    ids["item" + text(7)] = 77
    total = 0
    for i in 0..keys.len {
        key = keyAt(keys, i)
        total = total + internKey(mut ids, key)
    }
    for i in 0..keys.len {
        key = keyAt(keys, i)
        copies[key] = i
    }
    counts["item7"] = ~0
    for i in 0..206 {
        key = keyAt(keys, i % 103)
        counts[key] = counts[key] + 1
        if key != keyAt(keys, i % 103) { fail("lost key") }
    }
    print(total)
    print(ids["item7"])
    print(copies["item102"])
    print(counts["item7"])
    print(counts["item0"])
}
""")
        self.assertEqual(output, "5253\n77\n102\n1\n2\n")
        for op in ("add", "intern", "set"):
            self.assertIn(f"bl vc_index_{op}\n", asm)

    def test_indexed_word_map_and_distinct_read(self):
        # The key local remains usable after the update. A read from
        # another map must stay independent of the destination.
        _, asm, output = self.verify("""
fn main() {
    keys = wordMap()
    counts = wordMap()
    keys[~0] = 17
    keys[0] = 29
    counts[~0] = ~0
    for i in 0..2 {
        key = keyAt(keys, i)
        counts[key] = counts[key] + 3
        print(key)
    }
    for i in 0..2 {
        key = keyAt(keys, i)
        keys[key] = keys[key] + 2
    }
    print(counts[~0])
    print(counts[0])
    for i in 0..2 {
        key = keyAt(keys, i)
        counts[key] = keys[key] + 3
    }
    print(counts[~0])
    print(counts[0])
}
""")
        self.assertEqual(output, "18446744073709551615\n0\n2\n3\n22\n34\n")
        self.assertEqual(asm.count("bl vc_index_add\n"), 2)
        self.assertIn("bl vc_get\nadd x0, x0, #3", asm)

    def test_indexed_collision_and_portable_fallback(self):
        # Distinct keys with the same full FNV-1a hash. Both probes
        # must compare the complete key and preserve insertion order.
        program = """
fn main() {
    keys = dict()
    counts = dict()
    keys["abcda03fd209"] = 0
    keys["abcd5d18a202"] = 0
    for i in 0..2 {
        key = keyAt(keys, i)
        counts[key] = i
    }
    for i in 0..2 {
        key = keyAt(keys, i)
        counts[key] = counts[key] + 3
    }
    for i in 0..2 {
        key = keyAt(keys, i)
        print(internKey(mut counts, key))
        print(counts[key])
    }
}
"""
        for native in (True, False):
            if not native:
                kernel = self.runtime.read_text()
                self.runtime.write_text(kernel.replace(".Kentry_batches_v3:", ""))
            _, asm, output = self.verify(program)
            self.assertEqual(output, "0\n3\n1\n4\n")
            for op in ("add", "intern", "set"):
                self.assertIn(f"bl vc_index_{op}\n", asm)

    def test_indexed_range_boundaries(self):
        # The first two range keys have identical full hashes. Check every
        # key and value by lookup and insertion order, including growth
        # immediately after a complete batch and a partially filled one.
        program = """
fn copy(keys: dict, first: u64, end: u64, mut dst: dict) {
    for i in first..end {
        key = keyAt(keys, i)
        dst[key] = i
    }
}
fn intern(keys: dict, first: u64, end: u64, mut ids: dict) -> u64 {
    total = ~0
    for i in first..end {
        key = keyAt(keys, i)
        total = total + internKey(mut ids, key)
    }
    return total
}
fn main() {
    keys = dict()
    keys["prefix"] = 1
    keys["abcda03fd209"] = 2
    keys["abcd5d18a202"] = 3
    for i in 0..2050 { keys["k" + text(i)] = i }
    for n in 1023..1026 {
        dst = dict(n)
        ids = dict(n)
        copy(keys, 1, n+1, mut dst)
        sum = intern(keys, 1, n+1, mut ids)
        print(sum)
        if dst.len != n || ids.len != n { fail("wrong count") }
        dst["extra"] = 77
        ids["extra"] = 89
        for j in 0..n {
            key = keyAt(keys, j+1)
            if keyAt(dst, j) != key || keyAt(ids, j) != key { fail("order") }
            if dst[key] != j+1 || valueAt(dst, j) != j+1 { fail("value") }
            if ids[key] != 0 || internKey(mut ids, key) != j { fail("id") }
        }
        print(dst["extra"] + ids["extra"])
        print(intern(keys, 1, n+1, mut ids))
    }
    small = dict(8)
    copy(keys, 1, 2050, mut small)
    print(small.len)
    large = dict(4096)
    copy(keys, 1, 2050, mut large)
    print(large["k2046"])
    copy(keys, 3, 1, mut large)
    print(large.len)
}
"""
        expected = "".join(f"{n*(n-1)//2-1}\n166\n{n*(n-1)//2-1}\n" for n in range(1023, 1026))
        for native in (True, False):
            if not native:
                kernel = self.runtime.read_text()
                self.runtime.write_text(kernel.replace(".Kentry_batches_v3:", ""))
            _, asm, output = self.verify(program)
            self.assertEqual(asm.count("bl vc_index_range\n"), 2)
            self.assertEqual(output, expected + "2049\n2049\n2049\n")

    def test_complete_order_independent_values(self):
        # A hint just above half capacity can still fit a complete range.
        # Grow the source, then both copies. New and old values, equal
        # fresh strings and full hash collisions must remain independent.
        program = """
fn intern(keys: dict, mut ids: dict) -> u64 {
    sum = ~0
    for i in 0..keys.len {
        key = keyAt(keys, i)
        sum = sum + internKey(mut ids, key)
    }
    return sum
}
fn assign(keys: dict, mut copy: dict) {
    for i in 0..keys.len {
        key = keyAt(keys, i)
        copy[key] = i
    }
}
fn main() {
    for n in 1024..1026 {
        keys = dict(n)
        keys["abcda03fd209"] = 17
        keys["abcd5d18a202"] = 18
        keys[""] = 33
        keys["São Miguel and Pico"] = 44
        for i in 4..n { keys[text(i)] = ~i }
        ids = dict(n/2 + 1)
        copy = dict(n)
        print(intern(keys, mut ids))
        assign(keys, mut copy)
        keys["growth"] = 91
        keys["abcda03fd209"] = 88
        copy["abcd5d18a202"] = 77
        ids["abcda03fd209"] = ~0
        if hasKey(ids, "growth") || hasKey(copy, "growth") || copy["growth"] != 0 { fail("new source key") }
        for phase in 0..2 {
            if phase == 1 {
                ids["new"] = 19
                copy["new"] = 29
                if ids["new"] != 19 || copy["new"] != 29 { fail("growth") }
            }
            for i in 0..n {
                key = text(i)
                expected = i
                value = 0
                if i == 0 {
                    key = "abcda03fd209"
                    value = ~0
                }
                if i == 1 {
                    key = "abcd5d18a202"
                    expected = 77
                }
                if i == 2 { key = "" }
                if i == 3 { key = "São Miguel and Pico" }
                if !hasKey(ids, key) || internKey(mut ids, key) != i { fail("id") }
                if copy[key] != expected || valueAt(copy, i) != expected { fail("copy") }
                if copy[keyAt(keys, i)] != expected { fail("identity") }
                if ids[key] != value || valueAt(ids, i) != value { fail("intern") }
                if keyAt(copy, i) != key || keyAt(ids, i) != key { fail("key") }
            }
            if keys["abcda03fd209"] != 88 || keys["abcd5d18a202"] != 18 { fail("changed source") }
        }
    }
}
"""
        for native in (True, False):
            if not native:
                self.runtime.write_text(self.runtime.read_text().replace(".Kentry_batches_v3:", ""))
            _, asm, output = self.verify(program)
            self.assertEqual(asm.count("bl vc_index_range\n"), 2)
            self.assertEqual(output, "523775\n524799\n")

    def test_indexed_range_word_maps_and_side_effects(self):
        # Numeric keys have a different storage layout. A second body
        # operation must also prevent replacing the entire loop.
        _, asm, output = self.verify("""
fn words() {
    keys = wordMap(1024)
    dst = wordMap(1024)
    for i in 0..1024 { keys[~i] = i }
    for i in 0..keys.len {
        key = keyAt(keys, i)
        dst[key] = i
    }
    print(dst[~1023])
}
fn strings() {
    keys = dict()
    dst = dict(1024)
    for i in 0..1024 { keys[text(i)] = i }
    total = 0
    for i in 0..keys.len {
        key = keyAt(keys, i)
        dst[key] = i
        total = total + i
    }
    print(total)
    print(dst["1023"])
}
fn main() {
    words()
    strings()
}
""")
        self.assertEqual(asm.count("bl vc_index_range\n"), 1)
        self.assertEqual(output, "1023\n523776\n1023\n")

    def test_indexed_range_checked_fallback(self):
        _, asm, _ = self.verify("""
fn main() {
    keys = dict()
    target = dict(2048)
    for i in 0..1024 { keys[text(i)] = i }
    for i in 0..1025 {
        key = keyAt(keys, i)
        target[key] = i
    }
}
""", failure=True)
        self.assertIn("bl vc_index_range\n", asm)

    def test_indexed_key_at_bounds(self):
        _, asm, _ = self.verify("""
fn main() {
    keys = dict()
    target = dict()
    keys["ok"] = 1
    for i in 0..2 {
        key = keyAt(keys, i)
        target[key] = i
    }
}
""", failure=True)
        self.assertIn("bl vc_index_set\n", asm)

    def test_wrapping_recurrences_and_tails(self):
        _, asm, output = self.verify("""
fn run(start: u64, end: u64, seed: u64) {
    a = seed
    b = 5
    for i in start..end {
        t = a + b
        a = b
        b = t
    }
    x = seed
    for i in start..end {
        x = x * 18446744073709551557 - 123456789123456789
    }
    print(a)
    print(b)
    print(x)
}
fn main() {
    for n in 0..201 {
        run(7, n, 18446744073709551615 - n)
    }
    run(18446744073709551551, 18446744073709551615, 17)
}
""")
        self.assertEqual(asm.count("b.lo .Lscalar"), 2)
        self.assertEqual(len(output.splitlines()), 606)

    def test_reject_nonlinear_cursor_and_control_flow(self):
        base, asm, _ = self.verify("""
fn run(x: u64, n: u64) -> u64 {
    acc = x
    for i in 0..n { acc = acc * acc + 7 }
    for i in 0..n { acc = acc + i }
    for i in 0..n {
        if i == 30 { continue }
        acc = acc - 1
    }
    return acc
}
fn main() { print(run(91, 178)) }
""")
        self.assertNotIn(".Lscalar", asm)
        self.assertLess(asm.count("[x29,"), base.count("[x29,"))
        self.assertLess(asm.count("str x0, [sp,"), base.count("str x0, [sp,"))

    def test_promoted_back_edge_and_early_exits(self):
        _, asm, output = self.verify("""
fn fold(lo: u64, hi: u64) -> u64 {
    x = 1
    for i in lo..hi {
        if i & 3 == 2 { continue }
        if i == 31 { break }
        x = x * x + i
    }
    return x
}
fn main() {
    print(fold(3, 3))
    print(fold(4, 3))
    print(fold(7, 8))
    print(fold(0, 100))
    print(fold(~0 - 4, ~0))
}
""")
        self.assertIn("b.lo .Lrepeat", asm)
        self.assertEqual(output.splitlines()[:3], ["1", "1", "8"])

    def test_counter_in_place_when_result_is_dead(self):
        _, asm, output = self.verify("""
fn fold(n: u64) -> u64 {
    x = 97
    for i in 0..n { x = (x + i) % ((i & 15) + 7) }
    return x
}
fn main() {
    print(fold(0))
    print(fold(103))
}
""")
        self.assertRegex(asm, r"add (x(?:19|20|21)), \1, #1\nmov x1, x\d+\ncmp \1, x1\nb.lo .Lrepeat")
        x = 97
        for i in range(103):
            x = (x + i) % ((i & 15) + 7)
        self.assertEqual(output, f"97\n{x}\n")

    def test_loop_with_address_taken_keeps_general_back_edge(self):
        _, asm, output = self.verify("""
fn apply(f: scoped fn() -> u64) -> u64 { return f() }
fn fold(n: u64) -> u64 {
    x = 1
    for i in 0..n { x = apply(fn[x]() { return x * x + 1 }) }
    return x
}
fn main() { print(fold(3)) }
""")
        self.assertNotIn(".Lrepeat", asm)
        self.assertEqual(output, "26\n")

    def test_proven_nonzero_and_wrapping_divisors(self):
        base, asm, output = self.verify("""
fn run(x: u64, d: u64) {
    print(x % ((d & 255) + 1))
    print(x / (d | 1))
}
fn main() {
    run(~0, 0)
    run(~0, ~0)
}
""")
        self.assertEqual(base.count("bl vc_nonzero1"), 2)
        self.assertNotIn("bl vc_nonzero1", asm)
        self.assertEqual(output.splitlines(), ["0", str(2**64 - 1), "255", "1"])
        for expr in ("d + 1", "(d & 254) - 254", "(d & 255) - 255", "(d & 18446744073709551614) + 2"):
            _, asm, _ = self.verify(f"""
fn run(d: u64) {{ print(7 % ({expr})) }}
fn main() {{ run(~0) }}
""", failure=True)
            self.assertIn("bl vc_nonzero1", asm)

    def test_checked_vector_updates(self):
        _, asm, output = self.verify("""
fn update(mut row: vector, value: u64) { row[0] = row[0] + value }
fn second(mut row: vector, value: u64) { row[1] = row[1] - value }
fn index(mut row: vector, offset: u64, value: u64) { row[offset] = row[offset] ^ value }
fn different(mut row: vector, value: u64) { row[1] = row[0] + value }
fn main() {
    items = vector()
    push(mut items, ~0)
    push(mut items, 42)
    update(mut items, 14)
    second(mut items, 1)
    index(mut items, 0, 3)
    print(items[0])
    print(items[1])
    different(mut items, 4)
    print(items[1])
}
""")
        self.assertEqual(output, "14\n41\n18\n")
        for name in ("update", "second", "index", "different"):
            body = asm.split(f"user_9600_{name}:")[1].split("ret")[0]
            self.assertEqual(body.count("bl vc_vector_slot"), 3 if name == "different" else 1)
        self.verify("""
fn update(mut row: vector, value: u64) { row[0] = row[0] + value }
fn main() {
    data = vector(8)
    update(mut data, 3)
}
""", failure=True)

    def test_forward_append_wrappers(self):
        _, asm, output = self.verify("""
fn append(mut row: vector, value: u64) { push(mut row, value) }
fn put(mut data: byteVector, value: u64) { push(mut data, value) }
fn pair(mut row: vector, value: u64) {
    push(mut row, value)
    push(mut row, value+1)
}
fn head(row: vector) -> u64 { return row[0] }
fn main() {
    table = vectors(2)
    bytesOut = byteVector()
    for i in 0..127 {
        append(mut table[i & 1], i)
        put(mut bytesOut, i)
    }
    pair(mut table[0], 7)
    print(head(table[1]))
    values = vector()
    swapRow(mut table[0], mut values)
    print(values.len)
    print(values[65])
    print(bytesOut[126])
}
""")
        self.assertEqual(output, "1\n66\n8\n126\n")
        main = asm.split("vc_main:")[-1]
        self.assertNotIn("bl user_9600_append", main)
        self.assertNotIn("bl user_9600_put", main)
        self.assertIn("bl user_9600_pair", main)
        self.assertRegex(main, r"mov x1, x[0-9]+\nbl vc_push\n")
        self.assertIn("bl vc_push_byte", main)
        self.verify("""
fn put(mut data: byteVector, value: u64) { push(mut data, value) }
fn main() {
    data = byteVector()
    put(mut data, 256)
}
""", failure=True)

    def test_promoted_three_argument_call(self):
        _, asm, output = self.verify("""
fn combine(a: u64, b: u64, c: u64) -> u64 { return a * 100 + b * 10 + c }
fn trace(x: u64) -> u64 {
    print(x)
    return x
}
fn run(x: u64, y: u64, z: u64) {
    print(combine(x + 1, y, z))
    print(combine(x, z, z))
    print(combine(trace(x), trace(z), trace(y)))
}
fn main() { run(4, 8, 7) }
""")
        self.assertEqual(output, "587\n477\n4\n7\n8\n478\n")
        self.assertRegex(asm, r"mov x1, x[0-9]+\nmov x2, x[0-9]+\nbl [^\n]*combine")
        self.assertEqual(sum(line.startswith("bl ") and line.endswith("_trace") for line in asm.splitlines()), 3)

    def test_closure_and_wide_call_keep_addressable_words(self):
        _, asm, output = self.verify("""
fn call(f: scoped fn() -> u64) -> u64 { return f() }
fn sum(a: u64, b: u64, c: u64, d: u64, e: u64, f: u64, g: u64,
       h: u64, i: u64, j: u64, k: u64, l: u64, m: u64) -> u64 {
    return a + b + c + d + e + f + g + h + i + j + k + l + m
}
fn main() {
    x = sum(1,2,3,4,5,6,7,8,9,10,11,12,13)
    print(call(fn[x]() { return x + 7 }))
}
""")
        self.assertIn("ldr x16, [x29, #1296]", asm)
        self.assertIn("add x0, x29, #", asm)
        self.assertEqual(output, "98\n")

    def test_recursion_offsets_and_stack_slots(self):
        _, _, output = self.verify("""
fn series(n: u64) -> u64 {
    if n == 0 { return 0 }
    return n + series(n - 1)
}
fn main() {
    numbers = array(100)
    for i in 0..numbers.len { numbers[i] = series(i + 1) }
    print(numbers[99])
}
""")
        self.assertEqual(output, "5050\n")

    def test_branch_from_comparison_and_live_boolean(self):
        base, asm, output = self.verify("""
fn count(n: u64) -> u64 {
    v = 0
    if i64(n) < 0 { v = 1 }
    if n >= 196608 { v = v + 2 }
    if n == 7 { v = v + 4 }
    return v
}
fn small(n: u64) -> bool { return n < 7 && n > 1 }
fn main() {
    print(count(~0))
    print(count(196607))
    print(count(196608))
    print(count(7))
    print(small(~0))
    print(small(5))
    print(small(1))
    print(0xface0000beef0000)
}
""")
        self.assertLess(asm.count("cset x0,"), base.count("cset x0,"))
        self.assertIn("tbz x0, #63, .Lcore", asm)
        self.assertIn("b.lo .Lcore", asm)
        self.assertIn("cset x0, lo\ncbz x0,", asm)
        self.assertIn("movz x1, #3, lsl #16", asm)
        self.assertEqual(output, f"3\n0\n2\n4\nfalse\ntrue\nfalse\n{0xface0000beef0000}\n")

    def test_constant_chains(self):
        base, asm, output = self.verify("""
fn main() {
    print(0xffffffffffffffff + 1)
    print((7 - 11) * 65537 + 3)
    print(0xfacebeef00000000 >> 96)
    print(0xfedcba9876543210 % 65539)
    print(u64(-9223372036854775808 / 32))
    print(u64(-777 % 32))
    print(0x8000000000000000 > 0)
    print(i64(0x8000000000000000) < 0)
    print(7 != 7)
}
""")
        self.assertIn("bl vc_nonzero1", base)
        self.assertNotIn("bl vc_nonzero1", asm)
        self.assertNotIn("cset x0,", asm)
        self.assertNotIn("mul x0,", asm)
        self.assertEqual(output.splitlines(), [
            "0", str(2**64 - 4 * 65537 + 3), str(0xfacebeef), str(0xfedcba9876543210 % 65539),
            str(2**64 - 2**58), str(2**64 - 9), "true", "true", "false",
        ])

    def test_alu_forms_and_signed_rounding(self):
        # The scalar emitter has to agree with the optimizer, and both
        # with an independent oracle (Python // alone rounds downward).
        mask = 2**64 - 1
        inputs = [0, 1, 7, 8, 9, 2**63 - 1, 2**63, 2**63 + 1, mask - 8, mask - 7, mask]
        body = """
fn run(x: u64) {
    print(x + 12288)
    print(x - 4095)
    print(x * 17)
    print(x * 32)
    print(x / 8)
    print(x % 8)
    print(x & 16777215)
    print(x | 0x8000000000000000)
    print(x ^ 18446744073709551615)
    print(x << 64)
    print(x >> 66)
    print(u64(i64(x) >> 127))
"""
        divisors = (2, 8, 4096, 2**62)
        for k in divisors:
            body += f"    print(u64(i64(x) / {k}))\n    print(u64(i64(x) % {k}))\n"
        _, asm, output = self.verify(body + "}\nfn main() {\n" + "".join(f"run({x})\n" for x in inputs) + "}")
        self.assertIn("add x0, x0, #3, lsl #12", asm)
        self.assertIn("add x0, x0, x0, lsl #4", asm)
        self.assertIn("and x0, x0, #16777215", asm)
        self.assertIn("asr x0, x0, #63", asm)
        self.assertNotIn("bl vc_nonzero1", asm)
        expected = []
        for x in inputs:
            signed = x if x < 2**63 else x - 2**64
            expected.extend([x + 12288, x - 4095, x * 17, x * 32, x // 8, x % 8, x & 16777215,
                             x | 2**63, x ^ mask, x, x >> 2, signed >> 63])
            for k in divisors:
                q = (abs(signed) // k) * (-1 if signed < 0 else 1)
                expected.extend([q, signed - q * k])
        self.assertEqual(output.splitlines(), [str(n & mask) for n in expected])

    def test_product_and_counter(self):
        _, asm, output = self.verify("""
fn run(x: u64, y: u64, z: u64) -> u64 {
    v = x * y + z
    if x < 5 { v = v + 1 }
    if i64(x) >= 0 { v = v + 1 }
    if x != 1 { v = v + 1 }
    if x == 6 { v = z + 1 }
    if x > 9 { v = v + 2 }
    return v
}
fn main() {
    print(run(1, 3, 5))
    print(run(2, 3, 5))
    print(run(6, 3, 5))
    print(run(~0, 3, 0))
}
""")
        self.assertIn("madd x0, x0, x1,", asm)
        self.assertEqual(asm.count("cinc "), 3)
        self.assertEqual(output, "10\n14\n6\n0\n")

    def test_row_stores_keep_nested_arithmetic_off_stack(self):
        _, asm, output = self.verify("""
fn update(mut a: u64[], lo: u64, hi: u64, x: f64, y: f64) {
    for i in lo..hi {
        j = i * 4
        a[j + 1] = floatBits(fromBits(a[j + 1]) + x * fromBits(a[j]) * y)
        a[j + 2] = floatBits(fromBits(a[j + 1]) - x * y)
        a[j + 3] = a[j + 1] + a[j + 2]
    }
}
fn main() {
    a = array(12)
    a[4] = floatBits(1.0)
    a[8] = floatBits(-2.0)
    update(mut a, 1, 3, 0.1, 3.0)
    for value in a { print(value) }
}
""")
        fast = asm.split(".Lrow", 1)[1].split(".Lchecked", 1)[0]
        self.assertNotIn("[sp", fast)
        self.assertIn("ldr x12, [x2, #8]", fast)
        self.assertNotIn("ldr x0, [x2, #8]\nmov x12, x0", fast)
        for offset in (8, 16, 24):
            self.assertIn(f"str x0, [x2, #{offset}]", fast)
        self.assertEqual(len(output.splitlines()), 12)

    def test_nested_rows_share_the_outer_guard(self):
        source = """
fn update(mut a: u64[], lo: u64, divisor: f64) {
    for i in lo..4 {
        row = i * 3
        x = fromBits(a[row])
        for j in i + 1..4 {
            other = j * 3
            delta = (x - fromBits(a[other])) / divisor
            x = x - delta
            a[other + 2] = floatBits(fromBits(a[other + 2]) + delta)
        }
        a[row] = floatBits(x)
    }
}
fn main() {
    a = array(12)
    a[0] = floatBits(-1.25)
    a[3] = floatBits(1.75)
    a[6] = floatBits(0.5)
    update(mut a, 0, 3.75)
    update(mut a, 2, 0.1)
    update(mut a, 3, 0.0)
    update(mut a, ~0, 0.0)
    for value in a { print(value) }
}
"""
        _, asm, output = self.verify(source)
        self.assertIn("cmp x2, #12\nb.lo .Lchecked", asm)
        self.assertIn("cbnz x5, .Lpair", asm)
        fast = asm.split(".Lrow", 1)[1].split(".Lchecked", 1)[0]
        self.assertNotIn(".Lbounds", fast)
        self.assertNotIn("udiv", fast)
        self.assertIn("bl vc_nonzero2", fast)
        self.assertEqual(len(output.splitlines()), 12)
        for bad in (source.replace("array(12)", "array(11)"),
                    source.replace("3.75", "-0.0")):
            _, asm, _ = self.verify(bad, failure=True)
            self.assertIn("cbnz x5, .Lpair", asm)
        for variant in (source.replace("i + 1..4", "i + 1..3"),
                        source.replace("j * 3", "j * 2"),
                        source.replace("x = x - delta", "x = f64(j) - delta"),
                        source.replace("x = x - delta", "if j == 2 { break }")):
            _, asm, _ = self.verify(variant)
            self.assertNotIn(".Lpair", asm)

    def test_fixed_pair_rows_and_partial_tail(self):
        source = """
fn update(mut a: u64[], d: f64) {
    for i in 0..4 {
        row = i * 3
        x = fromBits(a[row])
        y = fromBits(a[row + 1])
        for j in i + 1..4 {
            other = j * 3
            z = fromBits(a[other + 1])
            x = x - y * z * d
            a[other + 2] = floatBits(fromBits(a[other + 2]) + x / d)
        }
        a[row] = floatBits(x)
    }
}
fn main() {
    a = array(12)
    for k in 0..a.len { a[k] = floatBits(f64(k) - 2.25) }
    update(mut a, 0.1)
    for word in a { print(word) }
}
"""
        _, asm, output = self.verify(source)
        fast = asm.split(".Lfixed", 1)[1].split(".Lchecked", 1)[0]
        self.assertEqual(fast.count("bl vc_nonzero2"), 6)
        self.assertNotIn(".Lbounds", fast)
        self.assertNotIn("cbnz", fast)
        self.assertIn("add x0, x2, #88", fast)
        self.assertEqual(len(output.splitlines()), 12)
        for bad in (source.replace("array(12)", "array(11)"),
                    source.replace("mut a, 0.1", "mut a, -0.0")):
            _, asm, _ = self.verify(bad, failure=True)
            self.assertIn(".Lfixed", asm)
        for slower in (source.replace("0..4", "1..4"),
                       source.replace("..4", "..9").replace("array(12)", "array(27)")):
            _, asm, _ = self.verify(slower)
            self.assertNotIn(".Lfixed", asm)
            self.assertIn(".Lpair", asm)

    def test_repeated_fixed_rows_keep_trip_count_and_checks(self):
        source = """
fn repeat(mut a: u64[], lo: u64, hi: u64, step: f64) {
    for k in lo..hi {
        for i in 0..3 {
            row = i * 2
            x = fromBits(a[row])
            for j in i + 1..3 {
                other = j * 2
                d = fromBits(a[other + 1])
                x = x + step / d
                next = floatBits(d - step)
                a[other + 1] = next
            }
            a[row] = floatBits(x)
        }
    }
}
fn main() {
    empty = array(0)
    repeat(mut empty, 3, 3, 1.0)
    repeat(mut empty, 4, 3, 1.0)
    a = array(6)
    for i in 0..a.len { a[i] = floatBits(f64(i) + 10.0) }
    repeat(mut a, 3, 4, 1.0)
    repeat(mut a, ~0 - 4, ~0, 1.0)
    for word in a { print(word) }
}
"""
        _, asm, output = self.verify(source)
        self.assertRegex(asm, r"sub x3, x1, x0\n[^\n]+\n(\.Lfixed\d+):[\s\S]*?"
                              r"sub x3, x3, #1\ncbnz x3, \1\n[^\n]+\nmov x1, x0\nmov x2, #0\nmov x4, #0")
        self.assertEqual(len(output.splitlines()), 6)
        for bad in (source.replace("array(6)", "array(5)"),
                    source.replace("~0 - 4", "~0 - 14")):
            _, asm, _ = self.verify(bad, failure=True)
            self.assertIn("cbnz x3, .Lfixed", asm)
        for slower in (source.replace("x = x + step / d", "x = x + f64(k) / d"),
                       source.replace("a[row] = floatBits(x)\n        }",
                                      "a[row] = floatBits(x)\n        }\n        print(42)")):
            _, asm, _ = self.verify(slower)
            self.assertIn(".Lfixed", asm)
            self.assertNotIn("cbnz x3, .Lfixed", asm)

    def test_promoted_float_operand_does_not_need_x12(self):
        _, asm, output = self.verify("""
fn step(a: f64, b: f64, c: f64, d: f64) -> f64 {
    x = a
    for i in 0..11 { x = x - b * c * d }
    return x
}
fn main() { print(floatBits(step(0.125, -1.0, 0.1, 0.2))) }
""")
        body = asm.split("fmul d0, d0, d1", 2)[2].split("fsub d0, d0, d1", 1)[0]
        self.assertIn("mov x1, x0\nmov x0, x", body)
        self.assertNotIn("x12", body)
        self.assertTrue(output.strip().isdigit())

    def test_row_store_partial_row_keeps_bounds_failure(self):
        _, asm, output = self.verify("""
fn update(mut a: u64[], hi: u64, n: u64) {
    for i in 0..hi {
        j = i * 3
        a[j + 2] = a[j] + a[j + 1] * n
    }
}
fn main() {
    a = array(5)
    print(17)
    update(mut a, 2, 12)
}
""", failure=True)
        self.assertIn("str x0, [x2, #16]", asm)
        self.assertIn("b.lo .Lchecked", asm)
        self.assertEqual(output, "17\n")

    def test_nested_float_operands_and_checked_division(self):
        for divisor in ("4.0", "0.0", "-0.0"):
            _, asm, output = self.verify(f"""
fn ratio(a: f64, b: f64) -> f64 {{ return a / (b * sqrt(b)) }}
fn main() {{ print(23)
    print(floatBits(ratio(-3.0, {divisor}))) }}
""", failure=divisor != "4.0")
            body = asm.split("user_9600_ratio:")[1].split("ret")[0]
            self.assertNotIn("str x0, [sp, #-16]!", body)
            self.assertIn("bl vc_nonzero2", body)
            self.assertEqual(output, "23\n13823799056213737472\n" if divisor == "4.0" else "23\n")

    def test_delayed_float_load_needs_an_unchanged_source(self):
        probe = self.work / "probe.s"
        for barrier in ("", "str x1, [x29, #24]", "mov x29, x0", "bl user_other", ".Lalternate:"):
            probe.write_text(f"""vc_main:
ldr x0, [x29, #24]
str x0, [sp, #-16]!
ldr x0, [x29, #48]
mov x12, x0
{barrier or 'fmov d0, x0'}
fsqrt d0, d0
fmov x0, d0
mov x1, x0
ldr x0, [sp], #16
ret
""")
            asm = self.tool(BIN / "vela-optimize", probe).decode()
            self.assertEqual("str x0, [sp, #-16]!" in asm, bool(barrier))
            self.assertEqual("mov x1, x0\nldr x0, [x29, #24]" in asm, not barrier)

    def test_checked_floating_rows(self):
        # A long expression exceeds the small integer row budget. Compare
        # exact output bits, including tiny values and an odd final row.
        updates = "\n".join("        q = q + x * one" for _ in range(13))
        base, asm, output = self.verify(f"""
fn update(mut a: u64[], lo: u64, hi: u64, one: f64) {{
    for i in lo..hi {{
        j = i * 4
        x = fromBits(a[j])
        y = fromBits(a[j + 1])
        q = x / y
{updates}
        a[j + 2] = floatBits(q)
        a[j + 3] = floatBits(y / x)
    }}
}}
fn main() {{
    a = array(36)
    for i in 0..9 {{
        j = i * 4
        a[j] = floatBits(f64(i) + 0.1)
        a[j + 1] = floatBits(f64(i) + 2.9)
    }}
    a[4] = 1
    update(mut a, 1, 8, 0.1)
    update(mut a, 8, 9, -1.0)
    update(mut a, 9, 0, 0.0)
    for value in a {{ print(value) }}
}}
""")
        self.assertGreater(len(base.split("user_9600_update:")[1].split("ret")[0].splitlines()), 240)
        self.assertEqual(asm.count("mov x4, x2"), 2)
        self.assertEqual(asm.count("mov x2, x4"), 2)
        self.assertIn("b.lo .Lchecked", asm)
        self.assertEqual(len(output.splitlines()), 36)

    def test_checked_floating_row_traps(self):
        for size, divisor in ((3, "0.0"), (3, "-0.0"), (2, "1.0")):
            with self.subTest(size=size, divisor=divisor):
                _, asm, output = self.verify(f"""
fn update(mut a: u64[], end: u64, d: f64) {{
    for i in 0..end {{
        row = i * 3
        a[row] = floatBits(1.0 / d)
        a[row + 2] = a[row]
    }}
}}
fn main() {{
    a = array({size})
    print(19)
    update(mut a, 1, {divisor})
}}
""", failure=True)
                self.assertIn("mov x4, x2", asm)
                # A call inside the RHS keeps the saved destination intact.
                fast = asm.split(".Lrow", 1)[1].split(".Lchecked", 1)[0]
                self.assertIn("str x0, [sp, #-16]!", fast)
                self.assertIn("ldr x1, [sp], #16", fast)
                self.assertEqual(output, "19\n")

    def test_float_row_keeps_unknown_calls_checked(self):
        _, asm, output = self.verify("""
fn other() { print(3) }
fn update(mut a: u64[], n: u64, d: f64) {
    for i in 0..n {
        row = i * 2
        a[row] = floatBits(1.0 / d)
        other()
        a[row + 1] = a[row]
    }
}
fn main() {
    a = array(4)
    update(mut a, 2, 1.0)
}
""")
        self.assertNotIn(".Lrow", asm)
        self.assertEqual(output, "3\n3\n")

    def test_float_row_single_precision(self):
        _, asm, output = self.verify("""
fn update(mut a: u64[], n: u64, d: f32) {
    for i in 0..n {
        row = i * 2
        a[row] = u64(f32Bits(f32(1.0) / d))
        a[row + 1] = a[row]
    }
}
fn main() {
    a = array(4)
    update(mut a, 2, f32(3.0))
    print(a[3])
}
""")
        self.assertIn("mov x4, x2", asm)
        self.assertIn("lsl x2, x1, #33", asm)
        self.assertEqual(int(output), 0x3eaaaaab)

    def test_float_row_rejects_scratch_conflicts_and_partial_guards(self):
        base, asm, _ = self.verify("""
fn update(mut a: u64[], n: u64, d: f64) {
    for i in 0..n {
        row = i * 2
        a[row] = floatBits(1.0 / d)
        a[row + 1] = a[row]
    }
}
fn main() {
    a = array(4)
    update(mut a, 2, 1.0)
}
""")
        self.assertIn("mov x4, x2", asm)
        source = self.work / "altered.s"
        for before, after in (
            ("fmov d0, x0", "mov x4, x0\nfmov d0, x0"),
            ("fmov x0, d0", "fmov x0, d0\nmov x1, x4"),
            ("lsl x2, x1, #1", "lsl x2, x1, #2"),
            ("bl vc_nonzero2", "bl vc_nonzero1"),
        ):
            with self.subTest(after=after):
                self.assertIn(before, base)
                source.write_text(base.replace(before, after, 1))
                self.assertNotIn(b".Lrow", self.tool(BIN / "vela-optimize", source))

    def test_checked_division_and_effects(self):
        for expression in ("(5 + 2) / 0", "7 % 0", "(10 / x) * 0", "u64(-777 % 0)"):
            with self.subTest(expression=expression):
                _, asm, output = self.verify("""
fn run(x: u64) {
    print(11)
    print(EXPR)
}
fn main() { run(0) }
""".replace("EXPR", expression), failure=True)
                self.assertIn("bl vc_nonzero1", asm)
                self.assertEqual(output, "11\n")
        _, _, output = self.verify("""
fn effect() -> u64 { print(99)\nreturn 42 }
fn main() { print(effect() * 0) }
""")
        self.assertEqual(output, "99\n0\n")

    def test_inline_guarded_arithmetic_and_forward_calls(self):
        values = [0, 1, 36, 37, 38, 4095, 1 << 63, 2**64 - 1]
        calls = "".join(f"    print(run({n}))\n" for n in values)
        before, asm, output = self.verify("""
fn run(v: u64) -> u64 {
    return 17 + amount(v) + adjust(v) + amount(v)
}
fn amount(x: u64) -> u64 {
    if x < 37 { return 73 }
    return (x * 9 + 51) / 100
}
fn adjust(x: u64) -> u64 { return (x ^ 23) * 3 }
fn main() {
""" + calls + "}")
        self.assertIn("bl user_9600_amount", before)
        self.assertNotIn("bl user_9600_amount", asm)
        self.assertNotIn("bl user_9600_adjust", asm)
        self.assertIn("user_9600_amount:", asm)
        mask = 2**64 - 1
        expected = []
        for n in values:
            amount = 73 if n < 37 else ((n * 9 + 51) & mask) // 100
            expected.append((17 + amount * 2 + (n ^ 23) * 3) & mask)
        self.assertEqual(list(map(int, output.split())), expected)

    def test_inline_keeps_guarded_traps_and_effects(self):
        _, asm, output = self.verify("""
fn guarded(n: u64) -> u64 {
    if n < 3 { return 17 }
    return n / 0
}
fn show(n: u64) -> u64 {
    print(n)
    return n + 4
}
fn main() {
    print(show(11))
    print(guarded(2))
    print(guarded(3))
}
""", failure=True)
        self.assertIn("bl user_9600_show", asm)
        self.assertIn("bl user_9600_guarded", asm)
        self.assertEqual(output, "11\n15\n17\n")

    def test_multi_argument_leaf_forwards_locals_and_keeps_order(self):
        before, asm, output = self.verify('''
fn trace(x: u64) -> u64 {
    print(x)
    return x
}
fn run(h: u64, x: u64, y: u64, z: u64) -> u64 {
    total = h
    for i in 0..127 {
        total = combine(total, i + (total >> 9), x, y, z)
    }
    return total
}
fn combine(a: u64, b: u64, c: u64, d: u64, e: u64) -> u64 {
    v = (a - (b * c)) ^ d
    return (v ^ (v >> 17)) + e
}
fn pair(a: u64, b: u64) -> u64 { return (a - b) * 0x9000000000000003 }
fn main() {
    print(7 + pair(trace(13), trace(11)))
    print(run(~0, 7, 23, 45))
}
''')
        for name in ('pair', 'combine'):
            self.assertIn('bl user_9600_' + name, before)
            self.assertNotIn('bl user_9600_' + name, asm)
            self.assertIn('user_9600_' + name + ':', asm)
        loop = asm.split('user_9600_run:', 1)[1].split('ret', 1)[0]
        self.assertNotIn('str x0, [sp, #-16]!', loop)
        mask = (1 << 64) - 1
        h = mask
        for i in range(127):
            v = ((h - (i + (h >> 9)) * 7) ^ 23) & mask
            h = ((v ^ (v >> 17)) + 45) & mask
        self.assertEqual(list(map(int, output.split())), [13, 11, (7 + 2 * 0x9000000000000003) & mask, h])

    def test_inline_wide_literal_and_reused_intermediates(self):
        _, asm, output = self.verify('''
fn scale(x: u64) -> u64 { return x * 0x9123456789abcdef + 0xff88aacc22221111 }
fn scramble(x: u64) -> u64 {
    v = (x ^ (x >> 7)) * 0xffffffffffffffff
    w = (v + (v >> 31)) * 0x123456788888ffff
    return w ^ (w >> 10)
}
fn main() {
    for i in 0..200 { print(scramble(scale(i))) }
}
''')
        self.assertNotIn("bl user_9600_scale", asm)
        self.assertNotIn("bl user_9600_scramble", asm)
        mask = (1 << 64) - 1
        expected = []
        for i in range(200):
            x = (i * 0x9123456789abcdef + 0xff88aacc22221111) & mask
            v = (-(x ^ (x >> 7))) & mask
            w = ((v + (v >> 31)) * 0x123456788888ffff) & mask
            expected.append(w ^ (w >> 10))
        self.assertEqual(list(map(int, output.split())), expected)

    def test_leaf_reuses_first_argument_before_reading_other_locals(self):
        before, asm, output = self.verify('''
fn trace(x: u64) -> u64 {
    print(x)
    return x
}
fn adjust(value: u64, step: u64, factor: u64) -> u64 {
    tmp = (value + (value >> 5)) * step
    return (tmp ^ (tmp >> 13)) * factor + step
}
fn pair(value: u64, off: u64) -> u64 {
    return (value ^ (value >> 7)) - off
}
fn run(a: u64, b: u64) {
    print(a + adjust(trace(43), a, b))
    print(pair(b, b))
    print(adjust(b, trace(a), b))
    print(pair(trace(2), trace(3)))
}
fn main() { run(7, ~0) }
''')
        mask = (1 << 64) - 1
        def adjust(x):
            tmp = ((x + (x >> 5)) * 7) & mask
            return (7 - (tmp ^ (tmp >> 13))) & mask
        for name in ('pair', 'adjust'):
            call = 'bl user_9600_' + name
            self.assertEqual(before.count(call), 2)
            self.assertEqual(asm.count(call), 1)
        self.assertEqual(list(map(int, output.split())), [
            43, (7 + adjust(43)) & mask, ((mask ^ (mask >> 7)) - mask) & mask,
            7, adjust(mask), 2, 3, mask,
        ])

    def test_multi_argument_leaf_refusals(self):
        _, asm, output = self.verify('''
fn trace(x: u64) -> u64 {
    print(x)
    return x
}
fn triple(a: u64, b: u64, c: u64) -> u64 { return (a - b) * c }
fn guarded(a: u64, b: u64) -> u64 { return (a - b) / b }
fn reuse(a: u64, b: u64) -> u64 { return (a - b) * a }
fn main() {
    print(triple(7, 4, trace(13)))
    print(reuse(9, 4))
    print(guarded(17, 0))
}
''', failure=True)
        for name in ('triple', 'guarded', 'reuse'):
            self.assertIn('bl user_9600_' + name, asm)
        self.assertEqual(output, '13\n39\n45\n')

    def test_promoted_arguments_and_stack_abi(self):
        for count in (3, 4, 6, 12, 13):
            with self.subTest(count=count):
                params = ", ".join(f"v{i}: u64" for i in range(count))
                body = "\n".join(f"print(v{i})" for i in range(count))
                args = ", ".join("abc"[i % 3] for i in range(count))
                _, asm, output = self.verify(f"""
fn receive({params}) {{ {body} }}
fn run(a: u64, b: u64, c: u64) {{ receive({args}) }}
fn main() {{ run(1, 2, 3) }}
""")
                run = asm.split("user_9600_run:")[1].split("bl user_9600_receive")[0]
                self.assertEqual("str x0, [sp, #-16]!" in run, count > 12)
                self.assertEqual(output, "".join(f"{i % 3 + 1}\n" for i in range(count)))

    def test_scoped_vector_owner_reuse(self):
        # The first swap leaves an empty local. The second hands the
        # outgoing rows to locals. Their record snapshots must survive
        # reuse of both payloads by a later call with matching sizes.
        base, _, output = self.verify("""
struct Saved { items: vector, label: byteVector }
fn head(data: vector) -> u64 { return data[0] }
fn first(data: byteVector) -> u64 { return data[0] }
fn put(mut rows: vectors, mut labels: byteVectors, seed: u64) -> Saved {
    a = vector(16)
    b = byteVector(128)
    push(mut a, seed)
    push(mut b, seed + 1)
    swapRow(mut rows[0], mut a)
    swapRow(mut labels[0], mut b)
    saved = Saved(a, b)
    saved.label = b
    return saved
}
fn moved(mut rows: vectors) {
    row = vector(16)
    push(mut row, 97)
    other = move row
    swapRow(mut rows[0], mut other)
}
fn overwrite() {
    a = vector(16)
    b = byteVector(128)
    push(mut a, 300)
    push(mut b, 211)
}
fn main() {
    rows = vectors(1)
    labels = byteVectors(1)
    empty = put(mut rows, mut labels, 11)
    saved = put(mut rows, mut labels, 27)
    overwrite()
    print(empty.items.len)
    print(head(rows[0]))
    print(first(labels[0]))
    moved(mut rows)
    overwrite()
    print(head(rows[0]))
    old = saved.items
    copy = saved.label
    print(head(old))
    print(first(copy))
}
""")
        self.assertEqual(base.count(".Lvector_drop_v1_"), 4)
        self.assertEqual(output, "0\n27\n28\n97\n11\n12\n")

    def test_local_vector_headers(self):
        # Two buffers fit in 128 bytes, but two additional managed
        # headers would need another 96. Keep both vectors live.
        self.runtime.write_text(self.runtime.read_text().replace(".skip 234881024", ".skip 128"))
        base, asm, output = self.verify("""
fn fill(n: u64) {
    nums = vector(n)
    chars = byteVector(n)
    for i in 0..n {
        push(mut nums, 500 + i)
        push(mut chars, 50 + i)
    }
    if nums[n - 1] == 507 && chars[n - 1] == 57 { print("ok") }
}
fn main() { fill(8) }
""")
        for code in (base, asm):
            self.assertNotIn("bl vc_vector_capacity\n", code)
            self.assertNotIn("bl vc_byte_vector\n", code)
        self.assertEqual(output, "ok\n")

    def test_local_vector_moves_swaps_and_early_exits(self):
        _, _, output = self.verify("""
struct Saved { items: vector, label: byteVector }
fn first(row: vector) -> u64 { return row[0] }
fn indirect(f: fn(vector) -> u64, data: vector) -> u64 { return f(data) }
fn failStep() -> Result<u64> { return failure("stop") }
fn work(mut rows: vectors, mut labels: byteVectors, skip: bool) -> Result<Saved> {
    for i in 0..4 {
        a = vector(0)
        b = byteVector()
        digits = text(10 + i)
        other = vector(1)
        push(mut other, i)
        c = move a
        d = move b
        for j in 0..17 {
            push(mut c, 100 * i + j)
            push(mut d, 40 + i)
            if digits.len != 2 || other[0] != i { fail("lost enclosing local") }
        }
        if indirect(first, c) != 100 * i { fail("lost callback loan") }
        swapRow(mut rows[0], mut c)
        swapRow(mut labels[0], mut d)
        if i == 0 { continue }
        if skip { print(failStep()?) }
        if i == 2 { return success(Saved(c, d)) }
    }
    return failure("unexpected")
}
fn main() {
    rows = vectors(1)
    labels = byteVectors(1)
    result = work(mut rows, mut labels, false)
    saved = result.value
    print(first(rows[0]))
    items = saved.items
    print(first(items))
    copy = saved.label
    print(copy[16])
    bad = work(mut rows, mut labels, true)
    print(bad.error)
    print(first(rows[0]))
    print(first(items))
}
""")
        self.assertEqual(output, "200\n100\n41\nstop\n100\n100\n")

    def test_local_vector_fallbacks(self):
        _, asm, output = self.verify("""
struct Saved { items: vector, label: byteVector }
fn main() {
    a = vector(2)
    push(mut a, 17)
    b = vector(a)
    print(b[0])
    s = Saved(vector(7), byteVector(5))
    print(s.label.len)
    print(s.items.len)
    invalid = vector(8388608)
}
""", failure=True)
        self.assertIn("bl vc_vector_clone", asm)
        self.assertIn("bl vc_byte_vector", asm)
        self.assertIn("bl vc_vector_capacity", asm)
        self.assertEqual(output, "17\n0\n0\n")

    def test_reuse_owned_mapping_across_calls(self):
        # Keep 6 MiB of live words so a bounded lone-mapping probe
        # cannot help. A second mmap would be a miss.
        runtime = self.runtime.read_text()
        self.runtime.write_text(runtime.replace(".Amap_open:\n", ".Amap_open:\n    cbnz x17, vc_trap\n"))
        base, asm, output = self.verify("""
struct Ends { first: u64, last: u64 }
fn make(n: u64) -> u8[] {
    a = heap(n)
    a[0] = 23
    return move a
}
fn ends(a: u8[]) -> Ends { return Ends(a[0], a[a.len - 1]) }
fn use(n: u64) -> Ends {
    a = make(n)
    b = move a
    result = ends(view(b, 0, n))
    b[n - 1] = 97
    b[n - 2] = 98
    return result
}
fn main() {
    keep = array(786432)
    keep[123] = 42
    for i in 0..3 {
        r = use(1048578 - i)
        print(r.first)
        print(r.last)
    }
    print(keep[123])
}
""")
        for code in (base, asm):
            self.assertEqual(code.count("bl vc_bytes_drop\n"), 1)
        self.assertEqual(output, "23\n0\n23\n0\n23\n0\n42\n")

    def test_owned_mapping_cleanup_and_borrows(self):
        _, _, output = self.verify("""
struct Saved { body: u8[] }
fn produce(n: u64) -> u8[] {
    data = heap(n)
    data[1] = 51
    return move data
}
fn borrow(data: u8[]) -> u64 { return data[1] }
fn change(mut data: u8[]) { data[2] = 72 }
fn abort() -> Result<u64> { return failure("bad") }
fn run(make: fn(u64) -> u8[], n: u64) -> Result<u64> {
    data = make(n)
    change(mut data)
    print(borrow(data))
    for i in 0..3 {
        other = heap(n)
        print(other[1])
        other[2] = 99
        if i == 0 { continue }
        break
    }
    print(data[2])
    return success(abort()?)
}
fn snapshotOf(n: u64) -> Saved {
    data = produce(n)
    return Saved(data)
}
fn main() {
    n = 1048576
    r = run(produce, n)
    print(r.error)
    saved = snapshotOf(n)
    next = heap(n)
    next[1] = 99
    copy = saved.body
    print(copy[1])
}
""")
        self.assertEqual(output, "51\n0\n0\n72\nbad\n51\n")

    def test_byte_cleanup_requires_hosted_linux(self):
        source = self.work / "owner.vel"
        source.write_text("fn main() { data = heap(1048576) }\n")
        for mode in ([], ["--darwin", "--hosted"], ["--native"]):
            with self.subTest(mode=mode):
                code = self.tool(BIN / "vela-core", *mode, source)
                self.assertNotIn(b"bl vc_bytes_drop", code)

    def test_preserve_traps(self):
        for expression in ("arr[i]", "10 / (3 - i)"):
            with self.subTest(expression=expression):
                _, asm, _ = self.verify("""
fn main() {
    arr = array(3)
    for i in 0..100 { print(""" + expression + """) }
}
""", failure=True)
                self.assertNotIn(".Lscalar", asm)


if __name__ == "__main__":
    unittest.main()
