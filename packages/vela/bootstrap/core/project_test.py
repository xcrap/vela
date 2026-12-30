"""Cross-module bootstrap execution, optionally compared to VELA_COMPARE_SEED."""
import os
import re
import shutil
import subprocess
import unittest

import test as core_test


BOOT = core_test.HERE.parent

# Drive the production scanner, declaration grammar and body parser on the
# same buffers. Report every node word and decoded byte, including positions
# and links. Malformed input reports the grammar's error and token index.
PARSER = """
import scanner
import declarations
import syntax

fn main() {
    input = readFile(arg(1))?
    data = heap(input.len)
    for i in 0..input.len { data[i] = input[i] }
    tokens = array(2 * data.len + 2)
    batch = scanner.vela_scan_batch(data, 0, mut tokens)
    if (tokens[batch.words-2] & ~(1 << 63)) != data.len {
        print(100)
        return
    }
    header = array(data.len + 5)
    nodes = array(10 * data.len + 15)
    decoded = heap(data.len)
    state = array(8)
    state[1] = 1
    count = 0
    while true {
        entry = declarations.vela_parse_declaration(data, tokens, state[0], count == 0, mut header)
        if entry.problem != 0 {
            print(200 + entry.problem)
            print(entry.next)
            return
        }
        if header[0] == 0 { break }
        state[0] = entry.next
        if header[0] == 1 { continue }
        count = count + 1
        if header[0] == 3 || header[0] == 5 {
            root = syntax.vela_parse_syntax(data, tokens, mut nodes, mut decoded, mut state, header[0] == 5)
            if root == 0 {
                print(state[5])
                print(state[0])
                print(state[6])
                return
            }
        }
    }
    print(0)
    print(count)
    print(state[1] - 1)
    print(state[2])
    for i in 5..5 * state[1] { print(nodes[i]) }
    for i in 0..state[2] { print(decoded[i]) }
}
"""


def tags(kinds):
    return int.from_bytes(kinds.encode("ascii"), "little")


class Projects(core_test.Core):
    def project(self, tag, body, names):
        source = self.work / (tag + ".vel")
        source.write_text(body)
        modules = []
        for name in names:
            module = self.work / (name + ".vel")
            shutil.copyfile(BOOT / module.name, module)
            modules.append(module)
        binary = self.compile(self.core, source, tag, *modules)
        seed = os.environ.get("VELA_COMPARE_SEED")
        reference = None
        if seed:
            reference = self.work / (tag + "-reference")
            result = subprocess.run([seed, "build", source, "--no-foreign", "-o", reference],
                                    cwd=self.work, env=dict(self.compare_env(), VELA_LINKER=str(core_test.ROOT / ".build/vela-link")),
                                    capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return binary, reference

    def execute(self, pair, *args):
        binary, reference = pair
        output = self.invoke(binary, *args)
        if reference:
            self.assertEqual(output, self.invoke(reference, *args))
        return list(map(int, output.splitlines()))

    def test_parser(self):
        # Non-topological ordering, including a types module shared between
        # declarations and syntax. No modules are concatenated into main.
        app = self.project("parse", PARSER, ("syntax", "scanner", "literals", "declarations", "tree", "types"))
        fixture = self.work / "input.txt"

        def parse(source):
            fixture.write_bytes(source)
            return self.execute(app, fixture)

        # The multiplication is the right child of addition. Check all five
        # words of each node even when no seed compiler is supplied.
        self.assertEqual(parse(b"const x = 1 + 2 * 3"),
                         [0, 1, 5, 0,
                          1, 10, 1, 0, 0, 1, 14, 2, 0, 0, 1, 18, 3, 0, 0,
                          13 | ord("*") << 8, 16, 2, 3, 0, 13 | ord("+") << 8, 12, 1, 4, 0])
        source = b'import app\nfn run(n: u64) {\n for i in 0..n { app . send(i, "hi\xc3\xa9\\n") }\n}'
        words = parse(source)
        self.assertEqual(words[:2], [0, 1])
        self.assertEqual(bytes(words[4 + 5 * words[2]:]), b"app.sendhi\xc3\xa9\n")
        self.assertEqual(words[4 + 5 * (words[2] - 1)] & 255, 48)  # block
        for name in ("position", "scanner", "syntax"):
            with self.subTest(module=name):
                data = (BOOT / (name + ".vel")).read_bytes()
                words = parse(data)
                declarations = len(re.findall(rb"^(?:fn|struct|const|enum) ", data, re.M))
                self.assertEqual(words[:2], [0, declarations])
                self.assertEqual(len(words), 4 + 5 * words[2] + words[3])
                self.assertGreater(words[2], declarations)
        for source, problem in ((b"fn f() { @ }", 100), (b"fn f() { print(1 }", 1),
                                (b"const bad = 0xff_", 11), (b"const a = 1 2", 16),
                                (b"fn f() {}\nimport late", 204)):
            with self.subTest(source=source):
                self.assertEqual(parse(source)[0], problem)

    def test_arm_emission(self):
        # Exercise the shared memory and immediate helpers across three
        # backends. Both floating and conditions define condition(), and
        # arithmetic and floating both define pair().
        cases = [
            ("arithmetic", 0, "x##x", (9, 8192, 0, 21), "add x21, x9, #2, lsl #12"),
            ("arithmetic", 2, "x##x", (10, 17, 0, 11), "add x11, x10, x10, lsl #4"),
            ("arithmetic", 5, "x##x", (9, 4, 0, 8),
             "cmp x9, #0\nadd x2, x9, #3\ncsel x2, x9, x2, ge\nasr x8, x2, #2"),
            ("arithmetic", ord("M"), "x#xs", (10, 8, 11, 16),
             "add x16, x11, x10, lsl #3\nstr x16, [sp, #16]"),
            ("arithmetic", 12, "s##d", (16, (1 << 64)-1, 0, 20),
             "ldr x0, [sp, #16]\nmvn x16, x0\nfmov d20, x16"),
            ("conditions", 15, "#xxxx", (5, 12, 9, 10, 19), "cmp x12, #5\ncsel x19, x9, x10, hi"),
            ("conditions", 22, "x#xxs", (13, 4096, 8, 9, 32),
             "cmp x13, #1, lsl #12\ncsel x16, x8, x9, ge\nstr x16, [sp, #32]"),
            ("floating", 0, "ddd", (16, 17, 18), "fadd d18, d16, d17"),
            ("floating", 15, "ddx", (16, 17, 12), "fcmp d16, d17\ncset x12, mi"),
            ("floating", 2, "vvv", (3, 26, 5), "fmul v5.2d, v3.2d, v26.2d"),
            ("floating", ord("r"), "vdv", (2, 19, 3), "fmul v3.2d, v2.2d, v19.d[0]"),
            ("floating", ord("L"), "x#v", (9, 3, 7), "ldur q7, [x9, #24]"),
            ("floating", ord("U"), "x#d", (10, 0, 17), "ucvtf d17, x10"),
            ("floating", ord("P"), "d#x", (21, 0, 19),
             "cnt v0.8b, v21.8b\naddv b0, v0.8b\numov w19, v0.b[0]"),
        ]
        lines = []
        expected = []
        for module, op, kinds, values, assembly in cases:
            if module == "conditions":
                args = [tags(kinds) | op << 40 | ord("S") << 48]
                function = "vela_arm_select"
            else:
                args = [op, tags(kinds)]
                function = "vela_arm_" + module
            params = ", ".join(map(str, [*args, *values]))
            lines.append(f"n = {module}.{function}({params}, mut buf)")
            lines.append("show(buf, n)")
            code = "".join("    " + line + "\n" for line in assembly.splitlines()).encode()
            expected.extend([len(code), *code])
        source = """
import arithmetic
import conditions
import floating

fn show(buf: u8[], n: u64) {
    if n > buf.len { fail("unexpected emitter rejection") }
    print(n)
    for i in 0..n { print(buf[i]) }
}
fn main() {
    buf = bytes(576)
""" + "\n".join(lines) + "\n}\n"
        app = self.project("emit", source, ("arithmetic", "conditions", "floating", "alu",
                                            "integers", "memory", "immediates"))
        self.assertEqual(self.execute(app), expected)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(Projects(name) for name in vars(Projects) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
