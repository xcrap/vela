"""Check the limits of arrays and vectors, and the message of each check that ends a program."""
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import unittest

from toolchain import ROOT

ARRAY, LANES, VECTOR, BYTES = (1 << 23) - 1, (1 << 24) - 1, 1 << 22, 1 << 30
TOP = (1 << 64) - 1


class Limits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.folder.cleanup)

    def build(self, source):
        path = Path(self.folder.name) / f"{self.id().rsplit('.', 1)[1]}.vel"
        path.write_text(source)
        program = path.with_suffix("")
        made = subprocess.run([ROOT / "vela", "build", path, "--self-hosted", "-o", program],
                              cwd=ROOT, capture_output=True, text=True, timeout=180)
        self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
        return program

    def expect(self, program, *args, out="", error=None, **options):
        """Without an error the program has to succeed, and nothing may be on stderr."""
        options.setdefault("stdout", subprocess.PIPE)
        done = subprocess.run([program, *map(str, args)], stderr=subprocess.PIPE, text=True, timeout=60, **options)
        self.assertEqual((done.returncode, done.stderr), (70, error + "\n") if error else (0, ""))
        if done.stdout is not None:
            self.assertEqual(done.stdout, out)

    def test_arrays(self):
        """The length comes from outside, so that no compiler can know it."""
        program = self.build("""
fn main() {
    n = number(arg(2))
    print("start")
    if arg(1) == "words" { a = array(n)
        a[n - 1] = 7
        print(a.len + a[n - 1]) }
    if arg(1) == "floats" { b = floats(n)
        b[n - 1] = 7.0
        print(b.len) }
    if arg(1) == "u32s" { c = u32s(n)
        c[n - 1] = u32(7)
        print(c.len) }
    if arg(1) == "f32s" { d = f32s(n)
        d[n - 1] = f32(7.0)
        print(d.len) }
}
fn number(s: string) -> u64 {
    n = 0
    for c in s { n = n * 10 + c - 48 }
    return n
}
""")
        for kind, limit in (("words", ARRAY), ("floats", ARRAY), ("u32s", LANES), ("f32s", LANES)):
            for n in (1, limit - 1, limit):
                with self.subTest(kind=kind, n=n):
                    self.expect(program, kind, n, out=f"start\n{n + 7 if kind == 'words' else n}\n")
            for n in (limit + 1, limit + 2, 1 << 32, 1 << 61, 1 << 63, TOP):
                with self.subTest(kind=kind, n=n):
                    self.expect(program, kind, n, out="start\n", error=f"array length {n}, limit {limit}")

    def test_vectors(self):
        """A vector of words doubles its capacity, so a full one can no longer grow above 2^22 words."""
        for start, limit in ((0, VECTOR), (VECTOR + 5, VECTOR + 5), (ARRAY, ARRAY)):
            for extra in (0, 1):
                with self.subTest(start=start, extra=extra):
                    program = self.build(f"""
fn main() {{
    v = vector({start or ""})
    for i in 0..{limit + extra} {{ push(mut v, i) }}
    print(v.len)
    print(v[v.len - 1])
}}
""")
                    if extra:
                        self.expect(program, error=f"vector length {limit + 1}, limit {limit}")
                    else:
                        self.expect(program, out=f"{limit}\n{limit - 1}\n")

    def test_messages(self):
        program = self.build("""
enum Loan { open, late, paid }
fn main() {
    one = arg(2)
    zero = one.len - 1
    print("start")
    words = vector()
    push(mut words, 5)
    bytes = byteVector()
    push(mut bytes, 5)
    lanes = u32s(1)
    small = f32s(1)
    buffer = heap(1)
    case = arg(1)
    if case == "fine" { print(words[zero] + bytes[zero] + 7 / (zero + 1) + u64(Loan(zero + 2)) + pop(mut words) + pop(mut bytes)) }
    if case == "divide" { print(5 / zero) }
    if case == "remainder" { print(5 % zero) }
    if case == "signed" { print(i64(5) / i64(zero)) }
    if case == "lanes" { print(u32(5) / lanes[0]) }
    if case == "float" { print(1.0 / f64(zero)) }
    if case == "small" { print(f32(1.0) / -small[0]) }
    if case == "enum" { print(u64(Loan(zero + 3))) }
    if case == "enum_top" { print(u64(Loan(zero - 1))) }
    if case == "byte" { buffer[0] = zero + 256 }
    if case == "push_byte" { push(mut bytes, zero + 256) }
    if case == "read" { print(words[zero + 1]) }
    if case == "read_top" { print(words[zero - 1]) }
    if case == "write" { words[zero + 1] = 1 }
    if case == "read_byte" { print(bytes[zero + 1]) }
    if case == "write_byte" { bytes[zero + 2] = 1 }
    if case == "pop" {
        print(pop(mut words))
        print(pop(mut words))
    }
    if case == "pop_byte" {
        print(pop(mut bytes))
        print(pop(mut bytes))
    }
    if case == "view" { print(words.len + lanes.len + small.len + buffer.len + bytes.len) }
}
""")
        zero, index = "division by zero", "index {}, length 1"
        cases = {"divide": zero, "remainder": zero, "signed": zero, "lanes": zero, "float": zero, "small": zero,
                 "enum": "enum number 3, length 3", "enum_top": f"enum number {TOP}, length 3",
                 "byte": "byte exceeds 255", "push_byte": "byte exceeds 255",
                 "read": index.format(1), "read_top": index.format(TOP), "write": index.format(1),
                 "read_byte": index.format(1), "write_byte": index.format(2)}
        for case, error in cases.items():
            with self.subTest(case=case):
                self.expect(program, case, "x", out="start\n", error=error)
        for case in ("pop", "pop_byte"):
            with self.subTest(case=case):
                self.expect(program, case, "x", out="start\n5\n", error="cannot pop an empty vector")
        self.expect(program, "fine", "x", out=f"start\n{5 + 5 + 7 + 2 + 5 + 5}\n")
        self.expect(program, "view", "x", out="start\n5\n")

    def test_memory(self):
        """Full memory has to end the program with a message that needs no memory."""
        program = self.build("""
fn main() {
    n = number(arg(2))
    if arg(1) == "heap" { a = heap(n)
        a[n - 1] = 7
        print(a.len + a[n - 1]) }
    if arg(1) == "top" { a = heap(0 - n)
        print(a.len) }
    if arg(1) == "text" {
        s = "012345678"
        for i in 0..n { s = s + s }
        print(s.len)
    }
    if arg(1) == "arrays" {
        a = array(8388607)
        b = floats(8388607)
        c = array(8388607)
        print(a.len + b.len + c.len)
        d = array(n)
        print(a[0] + c[0] + b.len + d.len)
    }
    if arg(1) == "dropped" {
        total = 0
        for i in 0..n { a = array(8388607)
            a[i] = 1
            total = total + a[i] }
        print(total)
    }
    if arg(1) == "strings" {
        items = stringVector()
        for i in 0..n { push(mut items, "a rather long text with the number " + text(i)) }
        print(items.len)
    }
    if arg(1) == "table" {
        seen = dict()
        for i in 0..n { seen["a rather long key with the number " + text(i)] = i }
        print(seen.len)
    }
    if arg(1) == "buffers" {
        a = heap(1073741824)
        b = heap(1073741824)
        c = heap(1073741824)
        print(a.len + b.len + c.len)
        d = heap(n)
        print(a[0] + b[0] + c[0] + d.len)
    }
}
fn number(s: string) -> u64 {
    n = 0
    for c in s { n = n * 10 + c - 48 }
    return n
}
""")
        small = "out of memory: arrays, vectors and small values share 224 MiB"
        large = "out of memory: buffers of 1 MiB or more share 4 GiB"
        over = "byte length {}, limit " + str(BYTES)
        words, three = f"{3 * ARRAY}\n", f"{3 * BYTES}\n"
        for case, n, out, error in (
                ("heap", BYTES, f"{BYTES + 7}\n", None), ("heap", BYTES + 1, "", over.format(BYTES + 1)),
                ("top", 1, "", over.format(TOP)), ("top", 33, "", over.format(TOP - 32)),
                ("text", 20, f"{9 << 20}\n", None), ("text", 27, "", over.format(9 << 27)),
                ("arrays", 1000, words + f"{ARRAY + 1000}\n", None), ("arrays", ARRAY, words, small),
                ("dropped", 40, "40\n", None),
                ("strings", 1000, "1000\n", None), ("strings", 4000000, "", small),
                ("table", 1000, "1000\n", None), ("table", 4000000, "", small),
                ("buffers", 1 << 20, three + f"{1 << 20}\n", None), ("buffers", BYTES, three, large)):
            with self.subTest(case=case, n=n):
                self.expect(program, case, n, out=out, error=error)
        if sys.platform == "linux":  # macOS does not enforce this limit
            def limit():
                resource.setrlimit(resource.RLIMIT_AS, (700 << 20, 700 << 20))
            self.expect(program, "heap", 1 << 20, out=f"{(1 << 20) + 7}\n", preexec_fn=limit)
            self.expect(program, "heap", BYTES, error="out of memory: the system refused a buffer", preexec_fn=limit)

    def test_output(self):
        """A lost output is an error, but a lost message about it is not another one."""
        program = self.build('fn main() {\n    print("lost")\n}\n')
        with tempfile.TemporaryFile("w+") as file:
            self.expect(program, out=None, stdout=file)
        with open(__file__) as file:  # open for reading only
            self.expect(program, error="cannot write output", stdout=file)
            done = subprocess.run([program], stdout=file, stderr=file, timeout=60)
            self.assertEqual(done.returncode, 70)


if __name__ == "__main__":
    unittest.main(verbosity=2)
