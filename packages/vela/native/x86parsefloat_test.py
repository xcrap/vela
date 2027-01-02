"""Differential checks for one-pass conversion of unsigned JSON magnitudes."""
from pathlib import Path
import platform
import random
import struct
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase, VELA

LINK = ROOT / ".build/x86_64/vela-core-link"
RUNTIME = ROOT / "packages/vela/bootstrap/core/runtime.sh"
SOURCE = """
import json

fn probe(doc: string, start: u64) {
    number = json.portableNumber(doc, start)
    print(number.value)
    print(number.end)
}

fn main() {
    doc = readFile(arg(1))?
    probe(doc, 0)
    for i in 0..doc.len {
        if doc[i] == '|' { probe(doc, i + 1) }
    }
    if arg(2) == "direct" { return }
    probe(doc, doc.len)
    probe(doc, ~0)
}
"""


def midpoints():
    # Exact binary64 halfway values and one decimal unit on either side.
    # Include both parities, a carry, 64/65-bit denominators and every
    # position at which the last packed block can end.
    for shift in (24, 53, 54, 74, 91, 92, 93, 94, 95, 96):
        for mantissa in (1 << 52, (1 << 52) + 1, (1 << 53) - 1):
            for padding in range(17):
                midpoint = (2 * mantissa + 1) * 5**shift * 10**padding
                for delta in (-1, 0, 1):
                    digits = str(midpoint + delta)
                    q = len(digits) - 1 - shift - padding
                    yield f"{digits[0]}.{digits[1:]}e{q:+}"
                    yield f"{digits}e-{shift + padding}"


def valid():
    yield from midpoints()
    yield from ("0", "0e+99999", "1.25E-03", "1.25e000007", "1.0", "1e-999999",
                "9" * 19, "9" * 20, "9" * 1300 + "e-1200", "1e" + "9" * 300,
                "0." + "0" * 800 + "1e800", "1.7976931348623157e308",
                "1.7976931348623159e308", "2.2250738585072014e-308",
                "2.4703282292062327e-324", "2.4703282292062328e-324")
    # Rounded mantissa carries at powers of two, plus halfway cases on
    # either side of the signed integer conversion limit.
    for width in range(53, 65):
        for delta in (-3, -1, 0, 1, 3):
            yield str((1 << width) + delta)
            yield f"{(1 << width) + delta}e-15"
    for places in range(5):
        for odd in (1, 3):
            midpoint = ((1 << 53) + odd) * 5**places
            for delta in (-1, 0, 1):
                yield f"{midpoint + delta}e-{places}"
    for zeros in range(49):
        for width in (18, 19, 20):
            yield "0." + "0" * zeros + "9" * width + "e+15"
    # Both sides of the subnormal/normal boundary and extreme exponents.
    for q in range(-344, -304):
        for n in (1, 2, 5, 22250738585072014, 9999999999999999999):
            yield f"{n}e{q}"
    rng = random.Random(632)
    for whole in range(1, 20):
        for places in (1, 15, 16, 17, 18, 19, 20, 33, 75):
            digits = str(rng.randrange(10**(whole + places - 1), 10**(whole + places)))
            yield f"{digits[:whole]}.{digits[whole:]}e{rng.randrange(-340, 310):+}"
    for q in range(-344, 311):
        yield f"1E{q:+}"
        for _ in range(4):
            digits = str(rng.randrange(10**18, 10**19))
            point = rng.randrange(1, len(digits))
            yield f"{digits[:point]}.{digits[point:]}e{q+len(digits)-point:+}"


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class JsonNumbers(NativeCase):
    def check_powers(self, image):
        # Recover every packed multiplier. Verify the one-sided error
        # bound with exact integers independently of the linker's recurrence.
        anchor = struct.pack("<4Q", 1 << 63, 1022, 5 << 61, 1025)
        zero = image.index(anchor)
        for q in range(-342, 309):
            high, low = struct.unpack_from("<QQ", image, zero + 16 * q)
            exponent, = struct.unpack_from("<h", image, zero + 16 * q + 8)
            self.assertGreaterEqual(high, 1 << 63)
            scale = 127 + 1022 - exponent
            a = 10**max(q, 0) << max(scale, 0)
            b = 10**max(-q, 0) << max(-scale, 0)
            factor = (high << 64) | (low & ~65535)
            self.assertLessEqual(factor * b, a, q)
            self.assertLess(a, (factor + (1 << 18)) * b, q)

    def test_decimal_lines(self):
        src = self.base / "lines.vel"
        src.write_text("""
import json

fn probe(data: u8[], start: u64, n: u64) {
    values = array(n)
    for i in 0..n { values[i] = ~i }
    run = json.portableDecimalLines(data, start, mut values)
    print(run.value)
    print(run.end)
    for value in values { print(value) }
}

fn main() {
    doc = readBlob(arg(1))?
    data = heap(doc.len)
    for i in 0..doc.len { data[i] = doc[i] }
    probe(data, ~0, 2)
    probe(data, data.len, 1)
    probe(data, 0, 0)
    probe(data, 0, 1)
    probe(data, 0, 6)
    if data.len != 0 { probe(view(data, 1, data.len - 1), 0, 4) }
}
""")
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        for label in ("native", "portable"):
            listing = self.base / "lines.s"
            listing.write_text(asm if label == "native" else asm.replace("user_9600_json_", "user_9600_slow_"))
            exe = self.base / label
            self.run_cmd(LINK, listing, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)

        path = self.base / "data"
        for doc in (b"", b"0\n-0.00\n0.1\n93\n5.5\n4.0", b"2\n1.e7\n1.\n.1\n--2\n01\n+1\n-\n",
                    b"2\n1\r\n3\n\xff\n", b"-65.6136169999999779999999999999\n3.1e+08\n0.1\n",
                    b"1.012345678901234567891e-123\n0.0000000000000000001234\n3.14e-\n",
                    b"-1.00000000000000011102230246251565404236316680908203125\n4e999\n",
                    b"1.00000000000000011102230246251565404236316680908203125\xff\n"):
            path.write_bytes(doc)
            self.assertEqual(self.run_cmd(self.base / "native", path).stdout,
                             self.run_cmd(self.base / "portable", path).stdout, doc)

    def test_rounding(self):
        src = self.base / "probe.vel"
        src.write_text(SOURCE)
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        programs = []
        for name in ("portable", "native"):
            listing = self.base / "probe.s"
            listing.write_text(asm if name == "native" else asm.replace("user_9600_json_", "user_9600_slow_"))
            exe = self.base / name
            self.run_cmd(LINK, listing, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            programs.append(exe)
        image = programs[-1].read_bytes()
        self.check_powers(image)
        # Force the SSE2 path through the same partially filled groups.
        dispatch = bytes.fromhex("41 0f b6 87 18 02 00 00")
        self.assertIn(dispatch, image)
        sse2 = self.base / "sse2"
        sse2.write_bytes(image.replace(dispatch, bytes.fromhex("b8 01 00 00 00 90 90 90")))
        sse2.chmod(0o700)
        programs.append(sse2)
        path = self.base / "input.txt"
        tokens = list(valid())
        path.write_text("|".join(tokens))
        expected = []
        end = -1
        for token in tokens:
            end += 1 + len(token)
            bits, = struct.unpack("<Q", struct.pack("<d", float(token)))
            expected.extend((bits, end))
        expected.extend((0, 0, 0, 0))
        for program in programs:
            result = self.run_cmd(program, path)
            self.assertEqual(list(map(int, result.stdout.split())), expected, program.name)

        # Trap if an ordinary exponent or a long decimal prefix
        # re-enters the portable body, even if it would round correctly.
        label = "user_9600_json_portableNumber:"
        self.assertIn(label, asm)
        listing.write_text(asm.replace(label, label + "\nb vc_trap"))
        direct = self.base / "direct"
        self.run_cmd(LINK, listing, "-o", direct, "--kernel", kernel)
        direct.chmod(0o700)
        path.write_text("0|1e100|1E-90|2.25e+01|5e-324|0.0000000000000000000000000009876543e+14")
        self.run_cmd(direct, path, "direct")
        path.write_text("|".join(midpoints()))
        self.assertEqual(self.run_cmd(direct, path, "direct").stdout,
                         self.run_cmd(programs[0], path, "direct").stdout)

        # The prefix reader leaves delimiter handling to the caller.
        invalid = ["", "01", "00.1", "2.", "2.e+3", "+5", "-1", ".", "1.e",
                   "2e", "1E-", "1E+", "2e++3", "2e-+3", "1.0e2.3", "1_2"]
        for pos in range(20, 65):
            for char in ("!", "é", "E+", "."):
                invalid.append("1." + "9" * pos + char + "0" * (65 - pos))
                invalid.append("9" * pos + char + "0" * (65 - pos))
        for pos in range(22):
            for char in ("!", "é", "E", ".", ":", "/", " ", "\n"):
                invalid.append("1" * pos + char + "0" * (22 - pos))
        long = str(((1 << 53) + 1) * 5**53) + "000000e-59"
        cuts = [long[:i] for i in range(len(long) + 1)]
        for doc in ("|".join(invalid), "0.", "1e", "2.5e-", "1.23456789012345678", *cuts):
            path.write_text(doc)
            slow, fast, narrow = [self.run_cmd(program, path).stdout for program in programs]
            self.assertEqual(fast, slow)
            self.assertEqual(narrow, slow)


if __name__ == "__main__":
    unittest.main()
