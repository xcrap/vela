"""Rebuild the bootstrap subset and run code without external build tools."""
import hashlib
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest

from toolchain import BIN, EMULATE, MACHINE, ROOT, X86

HERE = Path(__file__).resolve().parent
FRONT = [HERE.parent / (module + ".vel") for module in
         "scanner declarations types syntax literals tree position layout".split()] + [HERE / "linux.vel", HERE / "decimal.vel", HERE / "fingerprint.vel"]


class Core(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)
        cls.core = cls.work / "core"
        cls.link = cls.work / "link"
        shutil.copy2(BIN / "vela-core", cls.core)
        shutil.copy2(BIN / "vela-core-link", cls.link)
        cls.kernel = cls.work / "kernel.s"
        common = b"".join((HERE / f).read_bytes() for f in ("kernel.s", "collections.s", "io.s", "values.s", "checks.s"))
        cls.kernel.write_bytes((HERE / "program.s").read_bytes() + common)
        common += b"\n.bss\n.p2align 3\n.Kblobs:\n.Kblobs_end:\n" + (HERE / "arena.s").read_bytes()
        cls.compiler_kernel = cls.work / "compiler-kernel.s"
        cls.compiler_kernel.write_bytes((HERE / "compiler.s").read_bytes() + common)
        cls.link_kernel = cls.work / "link-kernel.s"
        cls.link_kernel.write_bytes((HERE / "linker.s").read_bytes() + common)
        empty = cls.work / "tools"
        empty.mkdir()
        cls.runner = []
        if EMULATE:
            (empty / "qemu-aarch64").symlink_to(Path(shutil.which("qemu-aarch64")).resolve())
            cls.runner = ["qemu-aarch64", "-L", "/"]
        cls.env = dict(os.environ, PATH=str(empty))

    def compare_env(self):
        # The detached historical compiler needs only an emulator. When
        # comparing the Vela stages, allow the launcher's shell tools in
        # a separate directory. Keep the core execution path isolated.
        if os.environ.get("VELA_COMPARE_SEED") != str(ROOT / "vela"):
            return self.env
        tools = self.work / "compare-tools"
        if not tools.exists():
            tools.mkdir()
            for name in ("sh cat chmod cmp cp dirname flock grep head ln mkdir mktemp "
                         "mv rm sha256sum tail touch uname").split():
                (tools / name).symlink_to(shutil.which(name))
        return dict(self.env, PATH=str(tools) + os.pathsep + self.env["PATH"],
                    VELA_DRIVER="reference", VELA_STAGE="2", VELA_REFERENCE_ARM64="1")

    def invoke(self, *args, status=0):
        proc = subprocess.run([*self.runner, *args], env=self.env, cwd=self.work,
                              capture_output=True, timeout=30)
        self.assertEqual(proc.returncode, status, proc.stderr)
        return proc.stdout

    def compile(self, compiler, source, tag, *modules, linker=False):
        output = Path(tempfile.mkdtemp(dir=self.work)) / tag
        asm = output.with_suffix(".s")
        asm.write_bytes(self.invoke(compiler, source, *modules))
        kernel = self.compiler_kernel if source == HERE / "compiler.vel" else self.kernel
        self.invoke(self.link, asm, "-o", output, "--kernel", self.link_kernel if linker else kernel)
        output.chmod(0o700)
        data = output.read_bytes()
        self.assertEqual(struct.unpack_from("<HH", data, 16), (3, MACHINE))
        for i in range(struct.unpack_from("<H", data, 56)[0]):
            kind, flags = struct.unpack_from("<II", data, 64 + i * 56)
            self.assertNotIn(kind, (2, 3))
            self.assertNotEqual(flags & 3, 3)
        return output

    def test_check_fingerprints(self):
        source = self.work / "fingerprints.vel"
        source.write_text("""import fingerprint

fn main() {
    input = heap(1025)
    for i in 0..1025 { input[i] = i & 255 }
    for n in 0..1026 { print(fingerprint.of(input, n)) }
}
""")
        probe = self.compile(self.core, source, "digest", HERE / "fingerprint.vel")
        data = bytes(range(256)) * 5
        self.assertEqual(self.invoke(probe).decode().splitlines(),
                         [hashlib.sha256(data[:n]).hexdigest() for n in range(1026)])

    def test_self_reproduction(self):
        compiler = self.core
        src = ROOT / "packages/vela/native"
        modules = [src / (m + ".vel") for m in "assembler elf layout encode expand a64args a64mem a64simd".split()]
        entry = src / "main.vel"
        if X86:
            entry = src / "x86link.vel"
            modules.extend(src / (m + ".vel") for m in
                           "x86 x86control x86integer x86memory x86float x86fixed x86linux x86scan x86decimal x86varint x86bytes x86sort x86hex x86json x86quote x86compact x86writer x86validate x86parsefloat x86members x86unicode x86text x86row x86choose x86period x86indexed x86loop x86fill x86reuse x86arena x86append x86drain".split())
        initial_linker = self.link.read_bytes()
        for n in range(3):
            previous = compiler
            compiler = self.compile(previous, HERE / "compiler.vel", "generation" + str(n), *FRONT)
            self.link = self.compile(previous, entry, "assembler" + str(n), *modules, linker=True)
            self.assertEqual(compiler.read_bytes(), self.core.read_bytes())
            self.assertEqual(self.link.read_bytes(), initial_linker)

    def test_changed_program(self):
        program = self.work / "test.vel"
        program.write_text('''
fn sum(n: u64) -> u64 {
    if n == 0 { return 0 }
    return n + sum(n - 1)
}
fn fill(mut data: u64[], n: u64) {
    i = 0
    while i < data.len {
        data[i] = sum(i + n)
        i = i + 1
    }
}
fn main() {
    data = array(7)
    if data[6] != 0 { fail("new array") }
    fill(mut data, 4)
    if data.len == 7 || data[9] != 0 { print("São // " + text(data[6])) }
    print(18446744073709551615 + 1)
    print(18446744073709551615 % 17)
    if false && 1 / 0 == 0 { fail("short circuit") }
}
''')
        app = self.compile(self.core, program, "demo")
        self.assertEqual(self.invoke(app), "São // 55\n0\n0\n".encode())

    def test_all_bootstrap_modules(self):
        modules = sorted(HERE.parent.glob("*.vel"))
        self.assertEqual(len(modules), 45)
        self.assertEqual(self.invoke(self.core, "--syntax", *modules), b"Parsed 45 files\n")
        source = self.work / "combined.vel"
        source.write_text("".join(f"import {m.stem}\n" for m in modules) + """
fn main() {
    print(integers.vela_fold_integer(0, 3, 5))
    print(typecheck.vela_result_kind('I'))
}
""")
        app = self.compile(self.core, source, "combined", *modules)
        self.assertEqual(self.invoke(app), b"8\n2\n")

    def test_modules_and_scopes(self):
        source = self.work / "main.vel"
        a = self.work / "a.vel"
        b = self.work / "b.vel"
        # Independent declarations with matching names. Resolve imports
        # through a dependency supplied after its consumer.
        a.write_text("""
import b
struct Pair { n: u64, m: u64 }
fn calc(x: u64) -> Pair { return Pair(x, b.calc(x)) }
""")
        b.write_text("fn calc(x: u64) -> u64 { return x * 2 }\n")
        source.write_text("""
import a
fn inner(mut d: u8[]) -> u64 {
    d[0] = 9
    return d[0]
}
fn outer(mut d: u8[], x: u64) { d[0] = d[0] + x }
fn main() {
    p = a.calc(21)
    q = p
    p.m = p.m + p.n
    print(p.m)
    print(q.m)
    d = bytes(1)
    outer(mut d, inner(mut d))
    outer(mut d, d[0])
    print(d[0])
    for i in 0..4 {
        if i == 2 { continue }
        while true {
            print(i)
            break
        }
    }
}
""")
        app = self.compile(self.core, source, "scope", a, b)
        self.assertEqual(self.invoke(app), b"63\n42\n36\n0\n1\n3\n")
        for code, modules in (
            ("import missing\nfn main() {}", []),
            ("import a\nfn main() {}", [a]),
            ("import a\nfn main() { print(b.calc(2)) }", [a, b]),
            ("import b\nfn main() { print(b.absent()) }", [b]),
            ("import b\nfn main() {}", [b, b]),
            ("import b\nimport b\nfn main() {}", [b]),
            ("fn main() {}", [b]),
            ("fn main() { break }", []),
            ("fn main() { continue }", []),
            ("fn main() { x = array(1)\nfor i in x { x[0] = i } }", []),
        ):
            with self.subTest(code=code):
                source.write_text(code)
                self.invoke(self.core, source, *modules, status=1)
        source.write_text("import a\nfn main() {}\n")
        b.write_text("import a\nfn calc(x: u64) -> u64 { return x }\n")
        self.invoke(self.core, source, a, b, status=1)
        source.write_text("fn main() { print(1 }\n")
        self.invoke(self.core, "--syntax", source, status=1)

    def test_collections_and_owned_bytes(self):
        path = self.work / "map.vel"
        path.write_text("""
fn extend(mut v: vector) -> u64 {
    for i in 0..64 { push(mut v, i) }
    return 99
}
fn owned() -> u8[] {
    data = heap(3)
    data[1] = 255
    return move data
}
fn main() {
    d = dict()
    words = stringVector()
    v = vector()
    for i in 0..8 { push(mut v, i) }
    v[1] = extend(mut v)
    print(v[1])
    print(v.len)
    for i in 0..2048 {
        name = "key" + text(i)
        d[name] = i
        push(mut words, name)
    }
    for i in 0..2048 {
        if keyAt(d, i) != words[i] || valueAt(d, i) != i || d[words[i]] != i { fail("order") }
    }
    if !hasKey(d, "key0") || hasKey(d, "absent") || d["absent"] != 0 { fail("presence") }
    d["key0"] = 17
    print(d.len)
    print(d["key0"])
    if !contains("São", "ão") || contains("abc", "bcx") || !contains("", "") { fail("search") }
    bad = slice("São", 0, 2)
    if bad.ok { fail("mid-scalar slice") }
    payload = owned()
    writeBlob(arg(1), freeze(payload))?
}
""")
        app = self.compile(self.core, path, "map")
        dest = self.work / "payload.bin"
        self.assertEqual(self.invoke(app, dest), b"99\n72\n2048\n17\n")
        self.assertEqual(dest.read_bytes(), b"\x00\xff\x00")
        self.assertEqual(dest.stat().st_mode & 0o077, 0)
        dest.write_text("unchanged")
        self.invoke(app, dest, status=1)
        self.assertEqual(dest.read_text(), "unchanged")
        alias = self.work / "alias"
        alias.symlink_to(self.work, target_is_directory=True)
        self.invoke(app, alias / "new.bin", status=1)
        self.assertFalse((self.work / "new.bin").exists())

    def test_invalid_collections(self):
        source = self.work / "invalid.vel"
        for code in (
            "fn main() { d = dict()\nd[1] = 2 }",
            "fn main() { v = vector()\npush(mut v, false) }",
            "fn main() { v = stringVector()\nu = v }",
            "fn f(d: dict) { d[\"x\"] = 1 }\nfn main() {}",
            "fn f(mut b: u8[]) -> u8[] { return move b }\nfn main() {}",
            "fn f(mut v: vector, b: vector) {}\nfn main() { v = vector()\nf(mut v, v) }",
        ):
            with self.subTest(code=code):
                source.write_text(code)
                self.invoke(self.core, source, status=1)
        for body in ("d = dict()\nprint(keyAt(d, 0))", "v = vector()\nprint(v[~0])"):
            with self.subTest(body=body):
                source.write_text("fn main() {\n" + body + "\n}")
                app = self.compile(self.core, source, "trap")
                self.invoke(app, status=70)

    def test_integer_folding(self):
        # Compile the production module intact. Use integer arithmetic for the
        # reference so the signed cases never round through floating point.
        sign = 1 << 63
        mask = 2 * sign - 1
        edge = [0, 1, 2, 3, 7, 31, 32, 63, 64, 65, 127, 128, 255, 256,
                1 << 32, sign - 1, sign, sign + 1, mask - 1, mask]
        init = "".join(f"v[{i}] = {x}\n" for i, x in enumerate(edge))
        program = self.work / "fold.vel"
        program.write_text((HERE.parent / "integers.vel").read_text() + """
fn main() {
    v = array(20)
""" + init + """
    op = 0
    while op < 23 {
        print(vela_op_comparison(op))
        print(vela_op_reverse(op))
        print(vela_op_invert(op))
        i = 0
        while i < v.len {
            j = 0
            while j < v.len {
                if op < 3 || op > 6 || v[j] != 0 {
                    print(vela_fold_integer(op, v[i], v[j]))
                }
                j = j + 1
            }
            i = i + 1
        }
        op = op + 1
    }
    print(1 | 2 ^ 7 & 5 << 1 + 1)
    print(vela_flag(3 < 4 == 7 > 6))
}
""")
        app = self.compile(self.core, program, "fold")
        results = iter(map(int, self.invoke(app).splitlines()))
        for op in range(23):
            self.assertEqual(next(results), int(op >= 13))
            self.assertEqual(next(results), 15 + ((op - 15) ^ 2) if op >= 15 else op)
            inverse = [mask] * 13 + [14, 13, 18, 17, 16, 15, 22, 21, 20, 19]
            self.assertEqual(next(results), inverse[op])
            for a in edge:
                for b in edge:
                    if b == 0 and 3 <= op <= 6:
                        continue
                    x, y = (a ^ sign) - sign, (b ^ sign) - sign
                    q = abs(x) // abs(y) if y else 0
                    if (x < 0) != (y < 0):
                        q = -q
                    shift = b & 63
                    expected = [a + b, a - b, a * b, a // b if b else 0, a % b if b else 0,
                                q, x - q * y, a << shift, a >> shift, x >> shift,
                                a & b, a | b, a ^ b, a == b, a != b, a < b, a <= b,
                                a > b, a >= b, x < y, x <= y, x > y, x >= y]
                    self.assertEqual(next(results), expected[op] & mask, (op, a, b))
        self.assertEqual(list(results), [7, 1])

    def test_buffers_records_and_ranges(self):
        path = self.work / "checked.vel"
        path.write_text("""
struct Reply {
    name: string
    length: u64
    data: u8[]
}
fn count(left: u8[], right: u8[]) -> u64 { return left.len + right.len }
fn main() {
    b = heap(2)
    for i in 0..b.len { b[i] = 0xfe + i }
    for i in 3..1 { fail("descending") }
    for i in 1..1 { fail("empty") }
    reply = Reply("bytes", count(b, b), b)
    b[1] = 0
    saved = reply.data
    print(reply.name)
    print(reply.length)
    print(saved[1])
    print(b[1])
}
""")
        app = self.compile(self.core, path, "valid")
        self.assertEqual(self.invoke(app), b"bytes\n4\n255\n0\n")
        for i, body in enumerate(("b = heap(1)\nb[0] = 256", "b = bytes(2)\nb[2] = 0",
                                  "b = heap(18446744073709551615)\nprint(b.len)")):
            with self.subTest(body=body):
                path.write_text("fn main() {\n" + body + "\n}")
                app = self.compile(self.core, path, "bounds" + str(i))
                self.invoke(app, status=70)
        for sample in (
            "fn main() { for i in 0..2 { i = 9 } }",
            "fn main() { for i in 0..2 {} print(i) }",
            "fn main() { array = array(1)\nb = array }",
            "fn main() { x = heap(1)\ny = x }",
            "fn main() { print(0x10000000000000000) }",
            "fn main() { print(0xq) }",
            "fn main() { print('ab') }",
            "fn main() { print(~true) }",
            "fn main() { print(i64(false)) }",
            "fn main() { print(1 >> i64(0)) }",
            "fn bad(a: u8[]) { a[0] = 7 }\nfn main() {}",
            "fn bad(mut a: u8[], b: u8[]) {}\nfn main() { x = heap(1)\nbad(mut x, x) }",
            "fn bad(a: u8[], mut b: u8[]) {}\nfn main() { x = heap(1)\nbad(x, mut x) }",
            "struct A { n: u64 n: u64 }\nfn main() {}",
            "struct A { n: u8[] }\nfn main() { a = A(array(1)) }",
            "struct A { n: dict }\nfn main() {}",
            "struct A { n: u64 }\nfn main() { a = A(false) }",
            "struct A { n: u64 }\nfn main() { a = A(1)\nprint(a.x) }",
        ):
            with self.subTest(sample=sample):
                path.write_text(sample)
                self.invoke(self.core, path, status=1)

    def test_traps_and_source_errors(self):
        path = self.work / "example.vel"
        for i, body in enumerate(("data = array(1)\nprint(data[1])", "print(4 / 0)",
                                  "x = array(18446744073709551615)\nprint(x.len)")):
            path.write_text("fn main() {\n" + body + "\n}")
            app = self.compile(self.core, path, "trap" + str(i))
            self.invoke(app, status=70)
        for sample in (b"", b"\xff", b"\xc0\x80", b"\x00", b"x" * 1048577,
                       b"fn main() { print(missing) }", b"fn main() { print(18446744073709551616) }",
                       b"fn main() { x = 1\nx = false }", b"fn main() { print(1 }",
                       b"fn a(x: u64[]) { x[0] = 4 }\nfn main() {}",
                       b"fn a(mut x: u64[]) {}\nfn b(y: u64[]) { a(mut y) }\nfn main() {}"):
            with self.subTest(sample=sample[:40]):
                path.write_bytes(sample)
                self.invoke(self.core, path, status=1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
