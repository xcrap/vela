"""Checked decimal prefixes, word boundaries and vector text validation."""
import json
import os
import platform
from pathlib import Path
import random
import re
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class Scanning(NativeCase):
    def test_integer_prefixes(self):
        exe = self.build("""
import scan

fn number(s: string, start: u64) -> scan.Integer {
    return scan.integer(s, start)
}

fn main() {
    s = readFile(arg(1))?
    start = 0
    for i in 0..s.len {
        if s[i] == '\\n' {
            hit = number(s, start)
            print(text(hit.value) + " " + text(hit.end - start))
            start = i + 1
        }
    }
    beyond = scan.integer(s, 0xffffffffffffffff)
    print(beyond.end)
    last = scan.integer("-24", 0)
    print(last.value)
    tail = "123456789"
    for i in 0..tail.len + 1 {
        hit = number(tail, i)
        print(text(hit.value) + " " + text(hit.end - i))
    }
}
""")
        cases = ["", " ", "+", "-", "-0", " +1", "3.14", "--7", "１２",
                 "9" * 100, "-00000000000000000000000000000000009",
                 "-9223372036854775808", "-9223372036854775809",
                 "+9223372036854775807", "+9223372036854775808"]
        # Classify the first byte independently, including punctuation
        # adjacent to both signs. The next seven bytes are all digits.
        for first in range(1, 128):
            if first != 10:
                cases.extend((chr(first) + "7654321:", chr(first) + "1234567890123456789!"))
        cases.extend(["🌊12345678", "++12345678", "-+12345678", "-9999999", "+0000000"])
        # Exhaust the packed four-digit group and check both delimiters
        # and a fifth digit. A non-digit in any lane must resume the
        # scalar scan at the original position, including after a sign.
        for value in range(10_000):
            sign = ("", "+", "-")[value % 3]
            cases.append(f"{sign}{value:04d}:" if value % 2 else f"{sign}{value:04d}7:")
        # A borrow after subtracting packed ASCII zeroes can alter the
        # higher lanes. Stop at the first non-digit in either group.
        for pos in range(8):
            for bad in ("/", ":", "q", "é", "🌊", "\x01", "\x7f"):
                cases.extend(sign + "1" * pos + bad + "78901234" for sign in ("", "-", "+"))
        for value in range(10_000):
            cases.append(f"-9999{value:04d}:" if value % 2 else f"+0000{value:04d}7:")
        rng = random.Random(127)
        # Exercise every stop position and many terminators in the 8-byte load.
        for n in range(24):
            for end in ("", ":", " ", "/", "🌊", "ã", "\r"):
                for sign in ("", "+", "-"):
                    digits = "".join(str(rng.randrange(10)) for _ in range(n))
                    cases.append(sign + digits + end)
        path = self.base / "numbers"
        path.write_text("\n".join(cases) + "\n")
        expected = []
        for line in cases:
            match = re.match(r"[+-]?[0-9]+", line)
            if match and -(2**63) <= (value := int(match[0])) < 2**63:
                expected.append(f"{value} {match.end()}")
            else:
                expected.append("0 0")
        expected.extend([str(2**64 - 1), "-24"])
        expected.extend(f"{'123456789'[i:] or '0'} {9-i}" for i in range(10))
        self.assertEqual(self.run_cmd(exe, path).stdout.splitlines(), expected)
        if (sys.platform == "linux" and platform.machine() == "x86_64"
                and os.environ.get("VELA_DRIVER") == "self-hosted"):
            # Ensure the test reached the pairwise multiply, not only
            # the ordinary parser.
            image = exe.read_bytes()
            self.assertIn(bytes.fromhex("69 c0 01 0a 00 00 c1 e8 08 25 ff 00 ff 00"), image)
            self.assertIn(bytes.fromhex("42 8b 14 13 81 ea 30 30 30 30"), image)

    def test_scan_types_and_index(self):
        src = self.base / "example.vel"
        src.write_text('import scan\nfn main() { hit = scan.integer("123", 0) }')
        index = json.loads(self.run_cmd(VELA, "map", src, "--json").stdout)
        by_name = {s["name"]: s for s in index["symbols"]}
        main, record = by_name["main"], by_name["scan.Integer"]
        self.assertEqual(by_name["scan.Unsigned"]["used_by"], [])
        self.assertEqual(main["builtins"], ["scan.integer"])
        self.assertEqual(main["types"], ["scan.Integer"])
        self.assertEqual(record["used_by"], ["main"])
        for call, code in [('scan.words(3)', 'type_mismatch'),
                           ('scan.integer("5")', 'arity'),
                           ('scan.integer("3", -1)', 'type_mismatch')]:
            src.write_text('import scan\nfn main() { x = ' + call + ' }')
            result = self.run_cmd(VELA, "check", src, "--json", status=1)
            self.assertEqual(json.loads(result.stdout)["code"], code)

    def test_raw_utf8_ranges(self):
        exe = self.build("""
import scan
fn main() {
    data = [0xff, 0, 'a', 0xf0, 0x9f, 0x8c, 0x8a, 0xed, 0xa0, 0x80]
    for start in 0..12 {
        for stop in 0..12 {
            print(scan.utf8(data, start, stop))
        }
    }
    print(scan.utf8(data, 0, 0xffffffffffffffff))
    print(scan.utf8(data, 0xffffffffffffffff, 0))
    empty = heap(0)
    print(scan.utf8(empty, 0, empty.len))
}
""")
        data = bytes([255, 0, 97, 240, 159, 140, 138, 237, 160, 128])
        expected = []
        for start in range(12):
            for stop in range(12):
                try:
                    data[start:stop].decode()
                    valid = start <= stop <= len(data)
                except UnicodeDecodeError:
                    valid = False
                expected.append(str(valid).lower())
        expected.extend(["false", "false", "true"])
        self.assertEqual(self.run_cmd(exe).stdout.splitlines(), expected)

    def test_utf8_adjacent_nibbles(self):
        # Exercise every second-byte boundary after an exceptional lead.
        # Include adjacent continuations after a legal two-byte sequence.
        cases = []
        for lead in [0xc0, 0xc1, 0xc2, 0xdf, 0xe0, 0xed, 0xef, 0xf0, 0xf4, 0xf5]:
            for second in [0x7f, 0x80, 0x8f, 0x90, 0x9f, 0xa0, 0xbf, 0xc0]:
                tail = bytes([0x80]) * (int(lead >= 0xe0) + int(lead >= 0xf0))
                cases.append(bytes([lead, second]) + tail)
        cases.extend([b"\xc2\x80\x80", b"\xf0\x90\x80", b"\0"])
        commands = []
        expected = []
        for seq in cases:
            commands.extend(f"    data[{63 + i}] = {b}" for i, b in enumerate(seq.ljust(4, b"a")))
            commands.append("    print(scan.utf8(data, 0, data.len))")
            try:
                seq.decode()
                expected.append("true")
            except UnicodeDecodeError:
                expected.append("false")
        src = "import scan\nfn main() {\n    data = bytes(128)\n" + "\n".join(commands) + "\n}"
        self.assertEqual(self.run_cmd(self.build(src)).stdout.splitlines(), expected)

    def test_utf8_dense_and_ascii_transitions(self):
        # Unaligned raw slice, two dense 4 KiB batches, and a final ASCII run.
        # Each damaged byte must be observed even if later blocks are valid.
        code = """
import scan
fn main() {
    data = heap(9001)
    for i in 0..4104 {
        data[1 + 2 * i] = 0xc3
        data[2 + 2 * i] = 0xa9
    }
    print(scan.utf8(data, 1, data.len))
    print(scan.utf8(data, 1, 8208))
    positions = array(8)
    positions[0] = 17
    positions[1] = 81
    positions[2] = 127
    positions[3] = 4111
    positions[4] = 4113
    positions[5] = 4177
    positions[6] = 8101
    positions[7] = 8207
    for pos in positions {
        data[pos] = 0xf6
        print(scan.utf8(data, 1, data.len))
        data[pos] = 0xc3
    }
    data[8207] = 0xe2
    print(scan.utf8(data, 1, data.len))
    data[8207] = 0xc3
    print(scan.utf8(data, 1, data.len))
}
"""
        self.assertEqual(self.run_cmd(self.build(code)).stdout.splitlines(),
                         ["true"] + ["false"] * 10 + ["true"])

    def test_utf8_ascii_columns(self):
        # Non-ASCII runs cross the first vector and the boundary between
        # packed batches. A separating ASCII byte must never disappear.
        code = """
import scan
fn main() {
    data = heap(2130)
    for mut ch in data { ch = 32 }
    for i in 0..132 {
        data[16 * i + 16] = 0xc3
        data[16 * i + 17] = 0xb1
    }
    print(scan.utf8(data, 1, data.len))
    print(scan.utf8(data, 1, 1041))
    data[1041] = 32
    data[1042] = 0xb1
    print(scan.utf8(data, 1, data.len))
    data[1041] = 0xb1
    data[1042] = 32
    data[481] = 0
    print(scan.utf8(data, 1, data.len))
    data[481] = 0xb1
    data[482] = 0
    print(scan.utf8(data, 1, data.len))
    data[482] = 0x80
    print(scan.utf8(data, 1, data.len))
}
"""
        self.assertEqual(self.run_cmd(self.build(code)).stdout.splitlines(),
                         ["true", "false", "false", "false", "true", "false"])

    def test_equal_borrows_and_compares_complete_buffers(self):
        src = """
import scan
fn check(n: u64) {
    a = heap(n)
    b = heap(n)
    for i in 0..n {
        a[i] = i & 255
        b[i] = i & 255
    }
    if !scan.equal(a, a) || !scan.equal(a, b) { fail("equal data") }
    longer = heap(n + 1)
    if scan.equal(a, longer) { fail("different lengths") }
    if n > 0 {
        differ(a, mut b, 0)
        differ(a, mut b, n / 3)
        differ(a, mut b, n / 2)
        differ(a, mut b, n - 1)
    }
}
fn differ(a: u8[], mut b: u8[], offset: u64) {
    b[offset] = a[offset] ^ 128
    if scan.equal(a, b) { fail("missed difference") }
    b[offset] = a[offset]
}
fn main() {
    check(0)
    check(1)
    for n in 63..66 { check(n) }
    for n in 255..258 { check(n) }
    for n in 65535..65538 { check(n) }
    check(196609)
    print("ok")
}
"""
        self.assertEqual(self.run_cmd(self.build(src)).stdout, "ok\n")

    def test_raw_byte_borrows(self):
        src = self.base / "invalid.vel"
        for body, code in [
            ("a = heap(7)\nb = array(7)\nprint(scan.equal(a, b))", "type_mismatch"),
            ("a = heap(7)\nprint(scan.equal(a, mut a))", "borrow_mode"),
            ("a = heap(7)\nb = move a\nprint(scan.equal(b, a))", "use_after_move"),
            ("a = array(7)\nprint(scan.utf8(a, 0, 1))", "type_mismatch"),
            ("a = heap(7)\nprint(scan.utf8(mut a, 0, 1))", "borrow_mode"),
            ("a = heap(7)\nb = move a\nprint(scan.utf8(a, 0, 1))", "use_after_move"),
            ("a = heap(7)\nfor mut b in a { print(scan.utf8(a, 0, 1)) }", "borrow_conflict"),
        ]:
            src.write_text("import scan\nfn main() {\n" + body + "\n}")
            result = self.run_cmd(VELA, "check", src, "--json", status=1)
            self.assertEqual(json.loads(result.stdout)["code"], code)

    def test_utf8_and_word_boundaries(self):
        cases = [b"", b" ", b"one", b"one \t\r\f\v\ntwo", "Pico\u00a0Faial 🌊".encode()]
        for n in [0, 1, 13, 14, 15, 16, 29, 30, 31, 45, 46, 47, 61, 62, 63, 64, 65, 127]:
            for ch in [b"\x00", b"\x80", b"\xc0\xbf", b"\xc1\xbf", b"\xc2\x80",
                       b"\xe0\x9f\xbf", b"\xe0\xa0\x80", b"\xed\x9f\xbf", b"\xed\xa0\x80",
                       b"\xf0\x8f\xbf\xbf", b"\xf0\x90\x80\x80", b"\xf4\x8f\xbf\xbf",
                       b"\xf4\x90\x80\x80", b"\xf5\x80\x80\x80", b"\xff"]:
                cases.append(b"a" * n + ch + b"b " * 64)
            for partial in [b"\xc2", b"\xe2\x82", b"\xf0\x9f\x8c"]:
                cases.append(b" " * n + partial)
        # Include the 255-block byte counter limit and multiple full batches.
        for n in [4079, 4080, 4081, 16319, 16320, 16321, 32768, 65549]:
            cases.extend([b"\n" * n, (b"x\t" * n)[:n], b"y" * n])
        exe = self.build(r"""
import scan
fn main() {
    for i in 0..COUNT {
        loaded = readFile("case" + text(i))
        if loaded.ok {
            s = loaded.value
            lines = 0xffffffffffffffff
            scalars = 0
            for b in s { if b == '\n' { lines = lines + 1 } }
            for b in s { if (b & 192) != 128 { scalars = scalars + 1 } }
            print(text(scan.words(s)) + " " + text(lines) + " " + text(scalars))
        } else {
            print("invalid")
        }
    }
}
""".replace("COUNT", str(len(cases))))
        expected = []
        for i, data in enumerate(cases):
            (self.base / f"case{i}").write_bytes(data)
            try:
                chars = len(data.decode())
            except UnicodeDecodeError:
                chars = None
            if chars is None or b"\0" in data:
                expected.append("invalid")
                continue
            lines = (data.count(b"\n") - 1) % (2**64)
            expected.append(f"{len(data.split())} {lines} {chars}")
        self.assertEqual(self.run_cmd(exe).stdout.splitlines(), expected)

    def test_read_stream(self):
        exe = self.build('fn main() { print(readFile("/dev/stdin")?) }')
        sample = "Faial 🌊\n".encode() * 5000
        result = subprocess.run([exe], input=sample, capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, sample + b"\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
