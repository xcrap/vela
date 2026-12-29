"""Run unmodified production bootstrap modules through the standalone subset."""
import json
import os
import re
import subprocess
import unittest

import test as core_test


BOOT = core_test.HERE.parent
MASK = (1 << 64) - 1
# Byte offsets in these patterns are independent of Python's Unicode indexing.
TRIVIA = re.compile(rb"(?:[ \t\r\n]+|//[^\r\n]*)*")
TOKEN = re.compile(
    rb"""[A-Za-z_]\w*|[0-9][0-9_]*(?:\.[0-9][0-9_]*)?(?:[eE][+-]?)?\w*"""
    rb"""|"(?:[^"\\\r\n]|\\.)*"|'(?:[^'\\\r\n]|\\.)*'"""
    rb"""|\.\.|==|!=|<=|>=|<<|>>|&&|\|\||->|[!%&()*+,./:<=>?\[\]^{}|~-]"""
)


def scan(data):
    result = []
    end = 0
    while True:
        skip = TRIVIA.match(data, end)
        start = skip.end()
        result.append(start | (int(bool(re.search(rb"[\r\n]", skip.group()))) << 63))
        token = TOKEN.match(data, start)
        if not token:
            result.append(0)
            return result
        end = token.end()
        result.append(end - start)


READ_BYTES = """
fn main() {
    input = readFile(arg(1))?
    data = heap(input.len)
    for i in 0..input.len { data[i] = input[i] }
"""


class Modules(core_test.Core):
    def probe(self, module, body):
        source = self.work / (module + ".vel")
        source.write_bytes((BOOT / source.name).read_bytes() + b"\n" + body.encode())
        # The standalone tests need no host compiler. Optionally compare
        # input acceptance with a separately prepared reference driver.
        if os.environ.get("VELA_COMPARE_SEED"):
            checked = subprocess.run([os.environ["VELA_COMPARE_SEED"], "check", source, "--json"],
                                     env=self.env, cwd=self.work, capture_output=True, timeout=30)
            self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
            self.assertTrue(json.loads(checked.stdout)["ok"])
        return self.compile(self.core, source, module)

    def numbers(self, app, data=None):
        args = []
        if data is not None:
            path = self.work / "input.txt"
            path.write_bytes(data)
            args.append(path)
        return list(map(int, self.invoke(app, *args).splitlines()))

    def test_scanner(self):
        app = self.probe("scanner", READ_BYTES + """
    tokens = array(2 * data.len + 2)
    batch = vela_scan_batch(data, 0, mut tokens)
    print(batch.offset)
    print(batch.words)
    for i in 0..batch.words { print(tokens[i]) }
}
""")
        samples = [b"", b"// comment\r\n\t", b"0..4 123.5e-2 // end\n_foo >= 0x8f",
                   b'"a\\"b" + \'\\n\' != 42', b"valid @ bad", b'"unterminated']
        for name in ("scanner", "position", "registers", "typecheck", "driver", "alu"):
            samples.append((BOOT / (name + ".vel")).read_bytes())
        samples.append((core_test.HERE / "compiler.vel").read_bytes())
        for data in samples:
            with self.subTest(sample=data[:42]):
                expected = scan(data)
                got = self.numbers(app, data)
                self.assertEqual(got[:2], [0, len(expected)])
                self.assertEqual(len(got), len(expected) + 2)
                for i, word in enumerate(expected):
                    self.assertEqual(got[i + 2], word, f"scanner word {i}")

    def test_position(self):
        app = self.probe("position", READ_BYTES + """
    for end in 0..data.len + 2 {
        pos = vela_position(data, 0, end, 3, 5)
        print(pos.line)
        print(pos.column)
    }
}
""")
        data = "São\r\n☀️\t🌊\nend".encode()
        expected = []
        for end in range(len(data) + 2):
            try:
                prefix = data[:end].decode()
            except UnicodeDecodeError:
                expected.extend([0, 0])
                continue
            lines = prefix.split("\n")
            expected.extend([len(lines) + 2, len(lines[-1]) + (5 if len(lines) == 1 else 1)]
                            if end <= len(data) else [0, 0])
        self.assertEqual(self.numbers(app, data), expected)

    def test_registers(self):
        # The first wave crosses a call at instruction 3, exhausting the
        # preserved registers. Later intervals exercise reuse and FP homes.
        intervals = [(1, 3 + i % 3, i % 2) for i in range(14)]
        intervals += [(2, 2, 1), (2, 2, 0), (3, 3, 0)]
        intervals += [(4, 6, i % 2) for i in range(22)]
        intervals += [(6, 6, 1), (7, 7, 0), (7, 7, 1)]
        timeline = [0] * 14
        live = []
        for i, (start, end, fp) in enumerate(intervals):
            live.extend([start, end, fp, 0 if i == 0 or intervals[i-1][0] != start else 4*i-3])
            timeline[2*start-2] = 4*i+1
        for t in range(3, 8):
            timeline[2*t-1] = 3
        init = "".join(f"{name}[{i}] = {value}\n" for name, row in (("timeline", timeline), ("live", live))
                       for i, value in enumerate(row) if value)
        app = self.probe("registers", """
fn main() {
    timeline = array(14)
    live = array(""" + str(len(live)) + """)
    ends = array(80)
""" + init + """
    print(vela_allocate_registers(mut live, timeline, mut ends, 28))
    for i in 0..live.len / 4 { print(live[4*i+2]) }
}
""")
        assigned = {}
        for i in sorted(range(len(intervals)), key=lambda k: (intervals[k][0], -k)):
            start, end, fp = intervals[i]
            first = 24 if start <= 3 <= end else (4 if fp else 16)
            used = {slot for k, slot in assigned.items() if intervals[k][1] >= start}
            assigned[i] = next(j for j in range(first, 80) if j not in used)
        expected = [max(0, max(assigned.values()) - 33)] + [assigned[i] for i in range(len(intervals))]
        self.assertEqual(self.numbers(app), expected)

    def test_typecheck(self):
        app = self.probe("typecheck", """
fn main() {
    kinds = bytes(128)
    for i in 0..128 { kinds[i] = i }
    for i in 0..128 {
        print(vela_result_kind(kinds[i]))
        for bits in 0..4 {
            print(vela_valid_type(kinds[i], (bits & 1) != 0, (bits & 2) != 0))
        }
    }
}
""")
        expected = []
        for kind in range(128):
            payload = 2 if kind in b"RBUIFLE" else int(kind == ord("T"))
            expected.append(payload)
            for bits in range(4):
                missing = kind == ord("R") and not bits & 2
                expected.append(1 if missing else 2 if bits & 1 and payload != 2 else 0)
        self.assertEqual(self.numbers(app), expected)

    def test_driver(self):
        app = self.probe("driver", """
fn main() {
    input = readFile(arg(1))?
    count = 0
    for i in 0..input.len {
        if input[i] == 10 { count = count + 1 }
    }
    data = heap(input.len - count)
    offsets = array(count + 1)
    param = 0
    for i in 0..input.len {
        if input[i] == 10 {
            param = param + 1
            offsets[param] = i + 1 - param
        } else { data[i - param] = input[i] }
    }
    plan = array(8)
    status = vela_driver(data, offsets, mut plan)
    print(status)
    if status == 0 {
        for i in 0..plan.len { print(plan[i]) }
    }
}
""")
        cases = [
            ("check main.vel --json", [0, 1, 0, 0, 0, 0, 0, 0, 1]),
            ("asm --no-runtime a.vel -o a.s", [0, 2, 0, 0, 0, 4, 0, 1, 0]),
            ("run a.vel --native app.cfg -- one two", [0, 1, 0, 0, 3, 0, 5, 0, 0]),
            ("build a.vel --target aarch64-linux-gnu --sysroot root -o exe", [0, 1, 3, 5, 0, 7, 0, 0, 0]),
            ("build a.vel --target aarch64-linux-freestanding -o boot", [0, 1, 3, 0, 0, 5, 0, 1, 0]),
            ("build a.vel --target wasm32-unknown-unknown", [ord("W")]),
            ("run a.vel --sysroot root", [ord("s")]),
            ("build a.vel --target missing", [ord("t")]),
            ("asm", [ord("i")]), ("typo a.vel", [MASK]),
        ]
        for command, expected in cases:
            with self.subTest(command=command):
                self.assertEqual(self.numbers(app, (command.replace(" ", "\n") + "\n").encode()), expected)

    def test_alu(self):
        # Arithmetic plans are (kind, immediate, signed-division bias).
        cases = [
            (0, 4095, 1, 4095, 0), (1, 4096, 2, 1, 0), (0, 4097, 0, 0, 0),
            (1, 4095 * 4096, 2, 4095, 0), (0, 1 << 24, 0, 0, 0),
            (2, 8, 7, 3, 0), (2, 9, 8, 3, 0), (3, 1 << 63, 6, 63, 0),
            (4, 1, 4, 0, 0), (4, 16, 5, 15, 0), (4, 0, 0, 0, 0),
            (5, 4096, 11, 12, 4095), (6, 8192, 11, 13, 0), (5, 1 << 63, 0, 0, 0),
            (7, 65, 3, 1, 0), (8, MASK, 3, 63, 0), (9, 64, 3, 0, 0),
            (10, 0xff, 10, 255, 0), (11, 0x55, 0, 0, 0), (12, MASK, 9, 0, 0),
        ]
        calls = "".join(f"probe({op}, {k})\n" for op, k, *_ in cases)
        app = self.probe("alu", """
fn probe(op: u64, k: u64) {
    output = array(2)
    print(vela_arm_alu(op, k, mut output))
    print(output[0])
    print(output[1])
}
fn main() {
""" + calls + "}\n")
        self.assertEqual(self.numbers(app), [field for case in cases for field in case[2:]])


def load_tests(loader, tests, pattern):
    # Reuse Core's detached compiler and ELF checks, not its other suites.
    return unittest.TestSuite(Modules(name) for name in vars(Modules) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
