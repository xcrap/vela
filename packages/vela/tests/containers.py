"""Checked array and dictionary operations, including optimized and fallback loops."""
from pathlib import Path
import json
import subprocess
import tempfile
import unittest

VELA = Path(__file__).resolve().parents[3] / "vela"


class Containers(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.file = Path(work.name) / "main.vel"

    def invoke(self, src, cmd="run", status=0):
        self.file.write_text(src, encoding="utf-8")
        args = [VELA, cmd, self.file]
        if cmd == "check":
            args.append("--json")
        p = subprocess.run(args, text=True, capture_output=True, timeout=30)
        self.assertEqual(p.returncode, status, p.stdout + p.stderr)
        return p

    def test_word_map_reassigned_key(self):
        # The key before the addition and the key after it share a register
        # but identify two different entries. Preserve the ordinary lookup.
        src = """
fn main() {
    m = wordMap()
    m[3] = 9
    k = 3
    k = m[k] + 1
    m[k] = k
    print(m[3])
    print(m[10])
}
"""
        self.assertEqual(self.invoke(src).stdout, "9\n10\n")
        self.assertNotIn("    bl _vx_word_add\n", self.invoke(src, "asm").stdout)
        wrap = src.replace("m[3] = 9", "m[3] = 0xffffffffffffffff").replace("print(m[10])", "print(hasKey(m, 0))")
        self.assertEqual(self.invoke(wrap).stdout, "18446744073709551615\ntrue\n")

    def test_sums_and_mutation(self):
        code = """
fn fill(mut values: u64[]) {
    i = 0
    for mut item in values {
        item = 0xffffffffffffffff - i
        i = i + 1
    }
}
fn total(values: u64[]) -> u64 {
    sum = 11
    for v in values { sum = sum + v }
    for i in 0..values.len { sum = values[i] + sum }
    return sum
}
fn main() {
    for n in 0..74 {
        a = array(n)
        fill(mut a)
        b = move a
        print(total(b))
    }
}
"""
        values = [int(x) for x in self.invoke(code).stdout.splitlines()]
        self.assertEqual(values, [(11-n*(n+1)) % (1 << 64) for n in range(74)])
        self.assertEqual(self.invoke(code,"asm").stdout.count("bl _vx_sum_words"), 2)

    def test_vector_sum_streams_and_tail(self):
        # Distinct values expose dropped and repeated words at partition edges.
        lengths = [0, 1, 15, 16, 17, 31, 32, 33, 255, 256, 257, 65535, 65536, 65537]
        code = """
fn show(n: u64) {
    data = array(n)
    seed = 41
    for i in 0..n {
        seed = seed * 6364136223846793005 + 1
        data[i] = seed
    }
    sum = 0xffffffffffffffff
    for item in data { sum = sum + item }
    print(sum)
}
fn main() {
""" + "".join(f"    show({n})\n" for n in lengths) + "}\n"
        mask = (1 << 64) - 1
        seed, total = 41, mask
        expected = [total]
        for i in range(1, max(lengths) + 1):
            seed = (seed * 6364136223846793005 + 1) & mask
            total = (total + seed) & mask
            if i in lengths:
                expected.append(total)
        self.assertIn("bl _vx_sum_words", self.invoke(code, "asm").stdout)
        self.assertEqual(list(map(int, self.invoke(code).stdout.split())), expected)

    def test_bounds_and_fallbacks(self):
        cases = [
            ('a = array(0)\nprint(a[0])', 'array index'),
            ('a = array(2)\na[2] = 4', 'array index'),
            ('a = dict()\nprint(keyAt(a, 0))', 'dictionary index'),
            ('a = array(4)\nx = 0\nfor i in 0..5 { x = x + a[i] }', 'array index'),
        ]
        for body, message in cases:
            code = 'fn main() {\n' + body + '\n}'
            self.assertIn(message, self.invoke(code, status=70).stderr)
            self.assertNotIn('bl _vx_sum_words', self.invoke(code, 'asm').stdout)

    def test_dynamic_keys_survive_stack_slot_reuse_and_resize(self):
        code = """
fn increment(mut counts: dict, key: string, delta: u64) {
    counts[key] = counts[key] + delta
}
fn main() {
    counts = dict()
    counts[""] = 0
    for i in 0..1051 {
        key = "Ilha " + text(i)
        counts[key] = counts[key] + i
    }
    moved = move counts
    print(moved.len)
    print(hasKey(moved, ""))
    print(hasKey(moved, "missing"))
    print(moved["missing"])
    for i in 1..moved.len {
        label = keyAt(moved, i)
        if label != "Ilha " + text(i - 1) { fail("key order") }
        increment(mut moved, label, 0xffffffffffffffff)
        if moved[label] != i - 2 { fail("corrupt value") }
    }
    print(moved.len)
}
"""
        self.assertEqual(self.invoke(code).stdout, '1052\ntrue\nfalse\n0\n1052\n')
        asm = self.invoke(code, "asm").stdout
        self.assertIn('bl _vx_dict_add', asm)
        self.assertIn('bl _vx_format_into', asm)

    def test_periodic_writes_and_fallbacks(self):
        for slot, position in [
            ("(i * 13 + 5) & 31", lambda i: (i * 13 + 5) & 31),
            ("(i * 4) & 22", lambda i: (i * 4) & 22),
            ("i & 0", lambda i: 0),
            ("(i >> 2) & 31", lambda i: (i >> 2) & 31),
        ]:
            src = """
fn digest(first: u64, last: u64) -> u64 {
    values = array(32)
    for i in first..last { values[SLOT] = i * 7 }
    sum = 0
    for v in values { sum = sum * 137 + v }
    return sum
}
fn main() {
    for n in 0..103 { print(digest(3, n)) }
}
""".replace("SLOT", slot)
            expected = []
            for n in range(103):
                words = [0] * 32
                for i in range(3,n):
                    words[position(i)] = i*7
                total = 0
                for word in words:
                    total = (total*137 + word) % (1 << 64)
                expected.append(total)
            self.assertEqual(list(map(int,self.invoke(src).stdout.split())), expected)
        fallback = """fn main() {
    values = array(4)
    for i in 0..100 { values[i & 3] = values[i & 3] + 1 }
    print(values[1])
}"""
        self.assertEqual(self.invoke(fallback).stdout,"25\n")
        invalid = fallback.replace('array(4)', 'array(2)').replace('values[i & 3] + 1', 'i')
        self.assertIn('array index',self.invoke(invalid,status=70).stderr)

    def test_intern_and_forward_keys(self):
        src = """
fn insert(mut ids: dict, mut counts: dict) {
    source = dict(1)
    for i in 0..2500 {
        key = "Pico 🌋 " + text(i)
        source[key] = i
    }
    for i in 0..source.len {
        next = i + 1
        name = keyAt(source, i)
        ids[name] = next
    }
    for i in 0..source.len {
        name = keyAt(source, i)
        counts[name] = counts[name] + i
    }
}
fn main() {
    ids = dict(4)
    counts = dict()
    insert(mut ids, mut counts)
    total = 0
    for i in 0..ids.len {
        name = keyAt(counts, i)
        total = total + internKey(mut ids, name)
    }
    for i in 0..ids.len {
        label = "Pico 🌋 " + text(i)
        if keyAt(ids, i) != label || valueAt(ids, i) != i + 1 { fail("position") }
        if counts[label] != i || internKey(mut ids, label) != i { fail("missing key") }
    }
    print(total)
    print(internKey(mut ids, ""))
    print(valueAt(ids, 2500))
    print(ids.len)
}
"""
        self.assertEqual(self.invoke(src).stdout, f"{sum(range(2500))}\n2500\n0\n2501\n")
        asm = self.invoke(src, "asm").stdout
        for op in ("add", "set", "intern"):
            self.assertIn(f"bl _vx_dict_{op}_at", asm)
        code = """fn main() {
    a = dict()
    b = dict()
    key = keyAt(a, 0)
    b[key] = 4
}"""
        self.assertIn("dictionary index", self.invoke(code, status=70).stderr)
        fallback = code.replace("b[key] = 4", 'print(key)\n    b[key] = 4')
        self.assertNotIn("bl _vx_dict_set_at", self.invoke(fallback, "asm").stdout)

    def test_dictionary_index_range(self):
        src = """
fn index(mut dest: dict, first: u64, last: u64) {
    source = dict(3000)
    for i in 0..3000 { source["á:" + text(i)] = 9000 - i }
    for i in first..last {
        key = keyAt(source, i)
        dest[key] = i
    }
}
fn main() {
    dest = dict(3000)
    index(mut dest, 9, 9)
    index(mut dest, 9999, 2)
    index(mut dest, 7, 3000)
    if dest.len != 2993 { fail("len") }
    for i in 7..3000 {
        key = "á:" + text(i)
        if keyAt(dest, i-7) != key || dest[key] != i { fail("key") }
    }
    small = dict()
    index(mut small, 0, 130)
    small["á:42"] = 99
    index(mut small, 42, 250)
    print(small.len)
    print(small["á:42"])
    for i in 3..small.len {
        key = keyAt(small, i)
        small[key] = i
    }
    print(small["á:249"])
}
"""
        self.assertEqual(self.invoke(src).stdout, "250\n42\n249\n")
        bad = src.replace("7, 3000)", "7, 3001)")
        self.assertIn("dictionary index", self.invoke(bad, status=70).stderr)
        asm = self.invoke(src, "asm").stdout
        self.assertIn("bl _vx_dict_index_range", asm)
        # Another store or a different value must retain the ordinary loop.
        for change in ('dest[key] = i + 1', 'print(key)\n        dest[key] = i'):
            changed = src.replace("dest[key] = i", change).split("fn main()")[0]
            changed += "fn main() { d = dict()\n index(mut d, 0, 3) }"
            self.assertNotIn("bl _vx_dict_index_range", self.invoke(changed, "asm").stdout)


    def test_word_map_resize_and_reduction(self):
        src = """
fn add(mut values: wordMap, key: u64) {
    values[key] = values[key] + 1
}
fn total(values: wordMap, first: u64, last: u64) -> u64 {
    sum = 0xffffffffffffffff
    for i in first..last { sum = sum + values[i] }
    return sum
}
fn main() {
    data = wordMap()
    print(hasKey(data, 0))
    data[0] = 0
    print(hasKey(data, 0))
    limit = 0xffffffffffffffff
    data[limit] = limit
    add(mut data, limit)
    print(hasKey(data, limit))
    print(data[limit])
    for i in 0..4096 {
        data[i * 16] = i
        data[i * 16 + 1] = limit - i
        add(mut data, i * 16)
    }
    m = move data
    print(m.len)
    print(total(m, 0, 0))
    print(total(m, 11, 5))
    print(total(m, 0, 65535))
    print(total(m, 16, 32001))
    print(total(m, limit - 1, limit))
    for i in 0..4096 {
        if m[i * 16] != i + 1 || m[i * 16 + 1] != limit - i { fail("lookup") }
        if hasKey(m, i * 16 + 2) { fail("unexpected hit") }
    }
}
"""
        maximum = 2 ** 64 - 1
        self.assertEqual(self.invoke(src).stdout.splitlines(),
                         ["false", "true", "true", "0", "8193", str(maximum),
                          str(maximum), str(maximum), "2000", str(maximum)])
        asm = self.invoke(src, "asm").stdout
        self.assertIn("bl _vx_word_add", asm)
        self.assertIn("bl _vx_word_sum", asm)
        effect = src.replace("sum = sum + values[i]", "print(i)\n        sum = sum + values[i]")
        self.assertNotIn("bl _vx_word_sum", self.invoke(effect, "asm").stdout)

    def test_map_limits(self):
        for kind in ["wordMap", "dict"]:
            src = f"fn main() {{ m = {kind}(0xffffffffffffffff) }}"
            self.assertIn("allocation failed", self.invoke(src, status=70).stderr)
        bad = "fn main() { d = dict()\nprint(valueAt(d, 1)) }"
        self.assertIn("dictionary index", self.invoke(bad, status=70).stderr)
        for src, code in [
            ('fn f(a: wordMap) { a[0] = 1 }', "read_only"),
            ('fn f(a: wordMap) { print(a["a"]) }', "type_mismatch"),
            ('fn f(a: wordMap) { print(keyAt(a, 0)) }', "type_mismatch"),
            ('fn f(a: dict) { print(internKey(mut a, "k")) }', "read_only"),
            ('fn f(a: dict) { print(internKey(a, "k")) }', "borrow_mode"),
            ('fn f() { a = wordMap()\nb = move a\nprint(a.len) }', "use_after_move"),
            ('fn f() -> wordMap { a = wordMap()\nreturn move a }', "buffer_escape"),
            ('fn f(mut a: wordMap, b: wordMap) {}\nfn g() { a = wordMap()\nf(mut a,a) }', "borrow_conflict"),
        ]:
            with self.subTest(src=src):
                self.assertEqual(json.loads(self.invoke(src, "check", status=1).stdout)["code"], code)

    def test_wrong_modes(self):
        for signature, body, code in [
            ('', 'a = dict()\nb = move a\nprint(a.len)', 'use_after_move'),
            ('', 'a = array(1)\nb = a', 'buffer_copy'),
            ('', 'a = array(0xffffffffffffffff)', 'invalid_constant'),
            ('fn f(mut a: dict,b: dict){}', 'm = dict()\nf(mut m, m)', 'borrow_conflict'),
            ('fn f(d: dict) { d["x"] = 1 }', '', 'read_only'),
            ('fn f(mut a: u64[]) {}', 'a = heap(8)\nf(mut a)', 'type_mismatch'),
            ('fn f(a: u64[]) { a[0] = 1 }', '', 'read_only'),
            ('', 'a = array(2)\nfor mut x in a { print(a.len) }', 'borrow_conflict'),
        ]:
            with self.subTest(body=body):
                p = self.invoke(signature+'\nfn main() {\n'+body+'\n}', 'check', 1)
                self.assertEqual(json.loads(p.stdout)['code'], code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
