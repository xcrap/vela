"""Every failed inline check names its source position and, for an index, both
operands of the comparison. The reporter runs here on the host. Its Linux and
freestanding forms are compared with that one, and their tables are decoded."""
from pathlib import Path
import re
import shutil
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA

LINUX = sys.platform == "linux"
LINK = LINUX or shutil.which("ld.lld") or Path("/opt/homebrew/opt/lld@22/bin/ld.lld").is_file()
MARK = "§"  # stands before the token a report must point to
WORST = 2**64 - 1


def locate(source):
    before = source[:source.index(MARK)]
    return before.count("\n") + 1, len(before) - (before.rfind("\n") + 1) + 1


class Report:
    """Read the constant tables that a reporter for one assembly file uses."""

    def __init__(self, asm):
        table, _, text = asm.partition("\nLfaults:\n")[2].partition("Lfault_text:\n")
        self.records = [[int(n) for n in row.split(",")] for row in re.findall(r"\.long (.*)", table)]
        self.words = [int(n) for n in re.findall(r"\.quad (.*)", table)]
        rows = re.match(r"(?:\s*\.byte .*\n)+", text)[0]
        self.text = bytes(int(n) for n in re.findall(r"\d+", rows))

    def string(self, at):
        return self.text[at:self.text.index(0, at)].decode()

    def sites(self):
        for line, column, file, message, _ in self.records:
            place = f" at {self.string(file)}:{line}:{column}" if file else ""
            yield self.string(message & 0xffff) + place


def reporter(asm):
    """The stubs and reporter alone, with target spellings removed."""
    body = asm[asm.index("\nLtraps:\n"):]
    body = body[:re.search(r"ldr x0, \[sp, w0, uxtw #3\]\n    ret\n", body).end()]
    return re.sub(r"@PAGE(OFF)?|:lo12:|\b_(?=write|exit)", "", body)


class Crashes(NativeCase):
    def setUp(self):
        super().setUp()
        self.program = self.base / "program"

    def compile(self, source, name="example.vel"):
        path = self.base / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source.replace(MARK, ""))
        # A name relative to the working directory, as a person types it.
        self.run_cmd(VELA, "build", name, "-o", self.program)

    def crash(self, *args, stdout=""):
        result = self.run_cmd(self.program, *map(str, args), status=70)
        self.assertEqual(result.stdout, stdout)
        self.assertEqual(result.stderr[:15], "runtime error: ")
        self.assertEqual(result.stderr[-1:], "\n")
        return result.stderr[15:-1]

    def check(self, source, message, detail="", *args, name="example.vel"):
        line, column = locate(source)
        self.compile(source, name)
        expected = f"{message} at {name}:{line}:{column}{detail}"
        self.assertEqual(self.crash(*args), expected)

    def test_exact_line(self):
        # The position is written out here, independently of locate().
        self.compile("fn main() {\n    buf = heap(4)\n    n = buf.len + 5\n    print(buf[n])\n}\n")
        self.assertEqual(self.crash(), "byte index out of bounds at example.vel:4:15 (index 9, length 4)")

    def test_each_inline_check(self):
        cases = [
            ("b = heap(4)\n    print(b[§n])", "byte index out of bounds", " (index 7, length 4)"),
            ("b = heap(4)\n    b[§n] = 1", "byte index out of bounds", " (index 7, length 4)"),
            ("b = bytes(4)\n    print(b[§n])", "byte index out of bounds", " (index 7, length 4)"),
            ('s = arg(1)\n    print(s[§n])', "byte index out of bounds", " (index 7, length 7)"),
            ("w = array(3)\n    print(w[§n])", "array index out of bounds", " (index 7, length 3)"),
            ("w = array(3)\n    w[§n] = n", "array index out of bounds", " (index 7, length 3)"),
            ("w = array(3)\n    print(w[n §+ 1])", "array index out of bounds", " (index 8, length 3)"),
            ("v = vector()\n    push(mut v, n)\n    print(v[§n])", "vector index out of bounds", " (index 7, length 1)"),
            ("v = vector()\n    push(mut v, n)\n    v[§n] = 1", "vector index out of bounds", " (index 7, length 1)"),
            ("b = heap(1)\n    v = n * 100\n    b[0] = §v", "byte exceeds 255", " (value 700)"),
            ("v = byteVector()\n    x = n * 100\n    push(mut v, §x)", "byte exceeds 255", " (value 700)"),
            ("d = n - 7\n    print(5 / §d)", "division by zero", ""),
            ("d = n - 7\n    print(5 % §d)", "division by zero", ""),
            ("v = vector()\n    print(§pop(mut v))", "pop from empty vector", ""),
            ("x = n - 8\n    b = heap(§x)\n    print(b.len)", "buffer is too large", ""),
            ("x = n - 8\n    v = vector(§x)\n    print(v.len)", "vector is too large", ""),
        ]
        for body, message, detail in cases:
            with self.subTest(body=body):
                source = f"fn main() {{\n    text = arg(1)\n    n = text.len\n    {body}\n}}\n"
                self.check(source, message, detail, "1234567")

    def test_boundaries_and_extremes(self):
        source = """fn main() {
    text = arg(1)
    size = arg(2)
    n = text.len - 1
    b = heap(size.len)
    b[§n] = 1
    print(b[n])
}
"""
        # The last element is accepted. The length itself is the first bad index.
        self.compile(source)
        self.assertEqual(self.run_cmd(self.program, "xxx", "yyy").stdout, "1\n")
        for index, length in [(3, 3), (0, 0), (WORST, 0), (WORST, 5)]:
            with self.subTest(index=index, length=length):
                got = self.crash("x" * ((index + 1) % 2**64), "y" * length)
                self.assertEqual(got, f"byte index out of bounds at example.vel:6:7 (index {index}, length {length})")

    def test_constant_operands(self):
        # 4095 fits a compare. 5001 and the last value need a register.
        for index in [0, 4095, 4096, 5001, 2**32, WORST]:
            with self.subTest(index=index):
                self.check(f"""fn main() {{
    text = arg(1)
    b = heap(text.len)
    print(b[§{index}])
}}
""", "byte index out of bounds", f" (index {index}, length 0)", "")

    def test_spilled_operands(self):
        # More live values than registers, in both operand positions. They
        # stay live across calls, so the rest go to the stack.
        count = 24
        source = "fn main() {\n    text = arg(1)\n    n = text.len\n"
        source += "".join(f"    b{i} = heap(n + {i})\n    v{i} = n * {i + 40}\n" for i in range(count))
        source += "".join(f"    if n == {i + 1} {{ print(b{i}[v{i}]) }}\n" for i in range(count))
        source += "".join(f"    print(v{i} + b{i}[0])\n" for i in range(count)) + "}\n"
        self.compile(source)
        asm = self.run_cmd(VELA, "asm", "example.vel").stdout
        self.assertRegex(asm, r"    ldr x0, \[sp.*\n    ldr x1, \[sp.*\n    cmp x0, x1\n    b.hs Ltrap")
        lines = source.splitlines()
        for i in range(count):
            n = i + 1
            row = next(k for k, line in enumerate(lines) if f"print(b{i}[v{i}])" in line)
            column = lines[row].index(f"[v{i}]") + 2
            with self.subTest(i=i):
                self.assertEqual(self.crash("x" * n), f"byte index out of bounds at example.vel:{row + 1}:"
                                 f"{column} (index {n * (i + 40)}, length {n + i})")

    def test_operand_in_a_vector_register(self):
        source = """fn root(b: u8[], x: u64) -> u64 {
    i = floatBits(sqrt(fromBits(x)))
    return b[§i]
}
fn main() {
    text = arg(1)
    b = heap(text.len)
    print(root(b, 0))
    print(root(b, 4616189618054758400))
}
"""
        self.compile(source)
        self.assertRegex(self.run_cmd(VELA, "asm", "example.vel").stdout,
                         r"    fmov x0, d\d+\n    cmp x0, x\d+\n    b.hs Ltrap")
        line, column = locate(source)
        result = self.run_cmd(self.program, "xxxx", status=70)
        self.assertEqual(result.stderr, f"runtime error: byte index out of bounds at example.vel:{line}:{column}"
                                        f" (index {0x4000000000000000}, length 4)\n")

    def test_paired_reads_name_the_failing_one(self):
        source = """fn high(w: u64[], k: u64) -> u64 {
    i = k * 2
    a = w[i]
    b = w[i + 1]
    return a - b + w.len + i
}
fn main() {
    text = arg(1)
    w = array(5)
    print(high(w, text.len))
}
"""
        self.compile(source)
        asm = self.run_cmd(VELA, "asm", "example.vel").stdout
        self.assertRegex(asm, r"add x\d+, x\d+, #1\n    cmp x\d+, x\d+\n    b.hs Ltrap\d+\n    ldp ")
        self.assertEqual(self.run_cmd(self.program, "x").stdout, "7\n")
        place = "array index out of bounds at example.vel:"
        self.assertEqual(self.crash("xx"), place + "4:13 (index 5, length 5)")
        self.assertEqual(self.crash("xxx"), place + "3:11 (index 6, length 5)")

    def test_wide_read(self):
        source = """import scan
fn main() {
    text = arg(1)
    at = text.len
    size = arg(2)
    b = heap(size.len)
    print(scan.little64(b, §at))
}
"""
        message = "64-bit read out of bounds"
        self.check(source, message, " (index 3, length 10)", "xxx", "y" * 10)
        self.assertEqual(self.run_cmd(self.program, "xx", "y" * 10).stdout, "0\n")
        self.check(source, message, " (length 7)", "", "y" * 7)

    def test_unicode_columns(self):
        self.check('fn main() {\n    b = heap(2)\n    n = b.len\n    if contains("São 🏝 ã", "ã") { print(b[§n]) }\n}\n',
                   "byte index out of bounds", " (index 2, length 2)")

    def test_inlined_callee(self):
        source = """fn get(a: u8[], i: u64) -> u64 { return a[§i] }
fn main() {
    b = heap(4)
    n = get(b, 3)
    print(get(b, n + b.len))
}
"""
        self.check(source, "byte index out of bounds", " (index 4, length 4)")
        self.assertNotIn("    bl _get\n", self.run_cmd(VELA, "asm", "example.vel").stdout)

    def test_a_check_is_one_compare_and_branch(self):
        # The report must cost nothing until a check fails.
        # bench/hot_code.py compares whole programs between two compilers.
        self.compile("fn get(a: u8[], i: u64) -> u64 { return a[i] }\nfn main() {\n    b = heap(1)\n    print(get(b, 0))\n}\n")
        asm = self.run_cmd(VELA, "asm", "example.vel").stdout
        # Darwin exports an alias before the local instruction label.
        label = "vx_user.get" if LINUX else "_get"
        body = asm.split(f"\n{label}:\n", 1)[1]
        body = re.sub(r"Ltrap\d+", "Ltrap", body[:body.index("    ret\n")])
        self.assertEqual(body.split("\n")[:7], [
            "    mov x8, x0", "    mov x9, x1", "    mov x10, x2",
            "    cmp x10, x9", "    b.hs Ltrap", "    ldrb w9, [x8, x10]", "    mov x0, x9"])

    def test_unrolled_loop(self):
        source = """fn main() {
    text = arg(1)
    b = heap(text.len)
    state = 1
    total = 0
    for i in 0..64 {
        state = state * 5 + 1
        total = total + b[state §& 15]
    }
    print(total)
}
"""
        state = 1
        while state & 15 < 13:
            state = state * 5 + 1
        self.check(source, "byte index out of bounds",
                   f" (index {state & 15}, length 13)", "x" * 13)
        self.assertEqual(self.run_cmd(self.program, "x" * 16).stdout, "0\n")

    def test_hoisted_sum_omits_the_index(self):
        # One check of the upper bound precedes the whole loop. That is not the
        # first failing index, so only the position is stated.
        source = """fn main() {
    text = arg(1)
    b = heap(4)
    total = 0
    for i in 0..text.len { total = total + b[§i] }
    print(total)
}
"""
        self.check(source, "byte index out of bounds", "", "xxxxx")
        self.assertEqual(self.run_cmd(self.program, "xxxx").stdout, "0\n")

    def test_batched_rows_fall_back_to_the_checked_loop(self):
        source = """fn main() {
    text = arg(1)
    n = text.len
    w = array(14)
    for i in 0..n {
        w[i * 4] = w[i * 4] + w[i * 4 + 1]
        w[i * 4 + §2] = w[i * 4 + 3]
    }
    print(w[0])
}
"""
        self.compile(source)
        self.assertEqual(self.run_cmd(self.program, "xxx").stdout, "0\n")
        got = self.crash("xxxx")
        self.assertRegex(got, r"^array index out of bounds at example.vel:7:\d+ \(index 1[45], length 14\)$")

    def test_file_names_follow_the_entry(self):
        library = "fn get(a: u8[], i: u64) -> u64 {\n    return a[§i]\n}\n"
        line, column = locate(library)
        entry = "import {0}\nfn main() {{\n    b = heap(2)\n    print({0}.get(b, b.len))\n}}\n"
        end = f":{line}:{column} (index 2, length 2)"
        for folder in ("", "deep/er/"):
            for module, path in (("side", "side.vel"), ("pack", "packages/pack/pack.vel")):
                with self.subTest(folder=folder, module=module):
                    target = self.base / folder / path
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(library.replace(MARK, ""))
                    self.compile(entry.format(module), folder + "main.vel")
                    self.assertEqual(self.crash(), "byte index out of bounds at " + folder + path + end)
                    built = self.program.read_bytes()
                    for private in {str(self.base), str(self.base.resolve())}:
                        self.assertNotIn(private.encode(), built)
        # An absolute entry is the user's own spelling, and its imports follow.
        main = self.base / "main.vel"
        self.run_cmd(VELA, "build", main, "-o", self.program)
        self.assertEqual(self.crash(), f"byte index out of bounds at {self.base}/packages/pack/pack.vel{end}")
        self.run_cmd(VELA, "build", "./deep/../main.vel", "-o", self.program)
        self.assertEqual(self.crash(), f"byte index out of bounds at ./deep/../packages/pack/pack.vel{end}")

    def test_file_names_cannot_control_the_terminal(self):
        # The compiler replaces the characters, so the program holds only the
        # printed form. The second name outgrows the reporter's limit by it.
        source = "fn main() {\n    b = heap(2)\n    print(b[§b.len])\n}\n"
        line, column = locate(source)
        end = f":{line}:{column} (index 2, length 2)"
        noise = "\x1b[2J\u202e\x07"
        self.compile(source, f"a{noise}é/b{noise}.vel")
        shown = "\ufffd[2J\ufffd\ufffd"
        self.assertEqual(self.crash(), f"byte index out of bounds at a{shown}é/b{shown}.vel{end}")
        self.assertNotIn(noise.encode(), self.program.read_bytes())
        self.compile(source, "/".join(["\x1b" * 200] * 3) + "/main.vel")
        name = self.crash().removeprefix("byte index out of bounds at ").removesuffix(end)
        self.assertRegex(name, "^[\ufffd/]+/main\\.vel$")
        self.assertIn(len(name.encode()), range(1022, 1025))

    def test_built_in_modules_keep_their_name(self):
        self.compile("import http\nfn main() { print(http.supportsVersion(\"HTTP/3\")) }\n")
        sites = set(Report(self.run_cmd(VELA, "asm", "example.vel").stdout).sites())
        files = {s.split(" at ")[1].split(":")[0] for s in sites if " at " in s}
        self.assertTrue(any(f.startswith("@std/") for f in files), files)
        self.assertFalse([f for f in files if f.startswith("/")])

    def test_far_checks(self):
        # A function this large reaches its cold code with inverted branches.
        body = "".join(f"    b[(n + {i}) % 9] = {i % 251}\n" for i in range(1500))
        source = f"fn main() {{\n    text = arg(1)\n    n = text.len\n    b = heap(9)\n{body}    print(b[§n])\n}}\n"
        self.check(source, "byte index out of bounds", " (index 12, length 9)", "x" * 12)
        self.assertRegex(self.run_cmd(VELA, "asm", "example.vel").stdout, r"b\.lo 1f\n    b Ltrap\d+\n1:")

    def test_every_program_size(self):
        # Near branches reach one mebibyte. Close to that size the stubs no
        # longer fit behind the last function and move between two others.
        def program(functions):
            lines = []
            for f in range(functions):
                lines += [f"fn step{f}(b: u8[], w: u64[], x: u64) -> u64 {{", "    s = x"]
                for k in range(20):
                    lines += [f"    s = s + b[(s ^ {k}) & x]", f"    s = s * 3 + w[(s >> {k}) & x]", f"    s = s ^ (s / (x + {k}))"]
                lines += ["    return s", "}"]
            return "\n".join(lines) + ("\nfn main() {\n    b = heap(8)\n    w = array(8)\n    text = arg(1)\n    big = 255\n"
                           f"    if text.len == 1 {{ print(step0(b, w, big)) }}\n    print(step{functions - 1}(b, w, big))\n}}\n")

        moved = 0
        for functions in (560, 620, 660, 700, 740):
            with self.subTest(functions=functions):
                source = program(functions)
                self.compile(source)
                asm = self.run_cmd(VELA, "asm", "example.vel").stdout
                self.assertIn("\nLfaults:\n", asm)
                stubs = asm.index("\nLtraps:\n")
                prefix = "vx_user." if LINUX else "_"
                moved += bool(re.search(rf"^{re.escape(prefix)}step\d+:", asm[stubs:], re.M))
                check = "b[(s ^ 0) & x]"
                for size, start in ((1, source.index(check)), (2, source.rindex(check))):
                    at = start + check.index("&")
                    line, column = locate(source[:at] + MARK)
                    place = f"at example.vel:{line}:{column}"
                    self.assertEqual(self.crash("x" * size), f"byte index out of bounds {place} (index 255, length 8)")
        self.assertGreater(moved, 0, "no program had the stubs between its functions")

    def test_other_targets(self):
        source = """fn get(a: u8[], i: u64) -> u64 { return a[i] }
fn main() {
    b = heap(4)
    w = array(b.len)
    k = get(b, 1) + 9
    w[5001] = 7 / k
    b[0] = k * 100
    print(w[k * 2] + w[k * 2 + 1] + get(b, k))
}
"""
        self.compile(source)
        self.assertEqual(self.crash(), "array index out of bounds at example.vel:6:7 (index 5001, length 4)")
        host = self.run_cmd(VELA, "asm", "example.vel").stdout
        bare = self.run_cmd(VELA, "asm", "example.vel", "--no-runtime").stdout
        self.assertEqual(reporter(bare), reporter(host))
        self.assertIn(".section .text.Ltraps,\"ax\",@progbits\n.p2align 2\nLtraps:\n", bare)
        self.assertIn(".section .rodata.Lfaults,\"a\",@progbits\n.p2align 2\nLfaults:\n", bare)
        expected = [
            "runtime error: byte index out of bounds at example.vel:1:43",
            "runtime error: allocation failed at example.vel:3:9",
            "runtime error: array index out of bounds at example.vel:6:7",
            "runtime error: division by zero at example.vel:6:19",
            "runtime error: byte exceeds 255 at example.vel:7:14",
        ]
        for asm in (host, bare):
            report = Report(asm)
            sites = list(report.sites())
            self.assertEqual(len(sites), len(re.findall(r"^Ltrap\d+:$", asm, re.M)))
            for line in expected:
                self.assertIn(line, sites)
            self.assertEqual(report.words, [5001, 0, 255])
        targets = ["aarch64-linux-freestanding"] if LINK else []
        if LINK or all(shutil.which("aarch64-linux-gnu-" + tool) for tool in ("as", "ld")):
            targets.append("aarch64-linux-gnu")
        for target in targets:
            with self.subTest(target=target):
                self.run_cmd(VELA, "build", "example.vel", "--target", target, "-o", self.program)
                built = self.program.read_bytes()
                self.assertEqual(built[:4], b"\x7fELF")
                self.assertIn(b"\0example.vel\0", built)
                if LINUX:
                    self.assertEqual(self.crash(), "array index out of bounds at example.vel:6:7 (index 5001, length 4)")

    def test_embedded_helpers_have_no_position(self):
        # Offsets in the static target's own buffer helpers are not offsets in
        # the user's file. No report may present them as such.
        if not LINK:
            self.skipTest("ld.lld is not installed")
        self.compile("fn main() {\n    text = arg(1)\n    print(text.len)\n}\n")
        self.run_cmd(VELA, "build", "example.vel", "--target", "aarch64-linux-freestanding", "-o", self.program)
        self.assertNotIn(b"\0example.vel\0", self.program.read_bytes())

    def test_runtime_library_checks_keep_the_short_line(self):
        for body, message in [
            ("m = dict(2)\n    print(keyAt(m, 0))", "dictionary index out of bounds"),
            ("m = dict(2)\n    print(valueAt(m, 3))", "dictionary index out of bounds"),
            # One call empties the vector. A place would cost work before it.
            ("v = vector()\n    push(mut v, 1)\n    text = arg(1)\n    s = 0\n    for i in 0..text.len + 2 { s = s + pop(mut v) }\n    print(s)",
             "pop from empty vector"),
        ]:
            with self.subTest(body=body):
                self.compile(f"fn main() {{\n    {body}\n}}\n")
                self.assertEqual(self.crash(), message)


if __name__ == "__main__":
    unittest.main()
