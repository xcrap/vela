"""Compare complete and partial numeric batches, including uncommitted slots."""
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

fn probe(doc: string, start: u64, capacity: u64) {
    values = array(capacity)
    for i in 0..capacity { values[i] = ~i }
    run = json.portableNumbers(doc, start, mut values)
    print(run.value)
    print(run.end)
    for value in values { print(value) }
    for i in 0..capacity { values[i] = ~i }
    rows = json.portableNumberRows(doc, start, mut values)
    print(rows.value)
    print(rows.end)
    for value in values { print(value) }
}

fn main() {
    doc = readFile(arg(1))?
    if arg(2) == "list" {
        values = array(doc.len + 1)
        batch = json.portableNumbers(doc, 0, mut values)
        print(batch.end)
        for i in 0..batch.value { print(values[i]) }
        return
    }
    probe(doc, ~0, 3)
    probe(doc, doc.len, 5)
    probe(doc, doc.len + 1, 5)
    for n in 0..9 { probe(doc, 0, n) }
    for i in 1..doc.len { probe(doc, i, 5) }
}
"""


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class NumberBatches(NativeCase):
    def test_fixed_lines(self):
        src = self.base / "fixed.vel"
        src.write_text("""
import json

fn probe(data: u8[], start: u64, n: u64) {
    values = array(n)
    for i in 0..n { values[i] = ~i }
    run = json.portableFixedLines(data, start, mut values)
    print(run.value)
    print(run.end)
    for value in values { print(value) }
}

fn main() {
    doc = readBlob(arg(1))?
    data = heap(doc.len)
    for i in 0..doc.len { data[i] = doc[i] }
    probe(data, ~0, 3)
    probe(data, data.len, 3)
    probe(data, 0, 0)
    for i in 0..data.len { probe(data, i, 4) }
    if data.len > 0 { probe(view(data, 1, data.len - 1), 0, 3) }
}
""")
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        label = "user_9600_json_portableFixedLines"
        self.assertIn(label + ":", asm)
        for name, listing in (("fast", asm), ("slow", asm.replace("user_9600_json_", "user_9600_slow_"))):
            path = self.base / "fixed.s"
            path.write_text(listing)
            exe = self.base / name
            self.run_cmd(LINK, path, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            self.assertEqual(bytes.fromhex("41 80 7c 35 00 0a 0f 85") in exe.read_bytes(), name == "fast")

        path = self.base / "input"
        for data in (b"", b"0\n-0.00\n0.1\n93\n5.5\n4.0", b"2\n1.2e7\n1.\n.1\n--2\n01\n+1\n-\n",
                     b"2\n1\r\n3\n\xff\n\x00\n", b"-65.613616999999977\n43.420273000000009\n"*7,
                     b"1\n-12.34567890123456789\n-123.4567890123456789\n12345678901234567890\n"):
            path.write_bytes(data)
            self.assertEqual(self.run_cmd(self.base / "fast", path).stdout,
                             self.run_cmd(self.base / "slow", path).stdout)

    def test_numeric_batches(self):
        src = self.base / "probe.vel"
        src.write_text(SOURCE)
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        # Disabling the managed JSON entries also removes the native
        # conversion used by the fallback for a partially consumed list.
        for label, listing in (("fast", asm), ("slow", asm.replace("user_9600_json_", "user_9600_slow_"))):
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / label
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            image = exe.read_bytes()
            # A failed local conversion restores all three arguments.
            self.assertEqual(bytes.fromhex("5e 4c 89 eb 4c 89 e7 41 5e 41 5d") in image, label == "fast")
            if label == "fast":
                baseline = self.base / "sse2"
                baseline.write_bytes(image.replace(bytes.fromhex("41 0f b6 87 18 02 00 00"),
                                                   bytes.fromhex("b8 01 00 00 00 90 90 90")))
                baseline.chmod(0o700)

        path = self.base / "input"
        row = "[1,-0],[-100.12345678901234,0.000000000000000001],[3,4]"
        docs = [row[:i] for i in range(len(row) + 1)]
        docs += ["1 , -0,\r\n\t2.25  ,  3,  4.5e+02,0", "0e+0,-0E-9,1,1e500",
                 "1,2.1e-01,3.141592653589793238462643383,42", "1,2,5e-324,3.5",
                 "1\v,2", "1,\f2", "1, -", "1, --2", "1, 2,", "1,,3", "1,🌊", "1,  2 ,false"]
        for width in (0, 1, 7, 8, 9, 15, 16, 17):
            indent = " " * width
            docs.extend(["1,\n" + indent, "1\r" + indent + ", \n" + indent + "-0.5",
                         "1,\t" + indent + "\v5", "1,\r" + indent + "7 , 9"])
        for token in ("0", "01", "1.", "1E", "-1e+", "1e-400", "0.001", "0.12.3",
                      "9007199254740993", "9223372036854775807", "9223372036854775808", "9" * 21):
            docs += ["[1],[-0," + token + "],[3]", "1, -0, " + token + ",4"]
        # Vary the position of each delimiter across the vector and
        # scalar tail. Check all writes, even after the last complete row.
        for width in range(1, 22):
            whole = "123456789012345678901"[:width]
            docs += [f"[{whole},-{whole}.5],[{whole},1,2,3,4]",
                     f"{whole}, {whole}E+2, {whole}.25, -0.5 "]
        for doc in docs:
            path.write_text(doc)
            expected = self.run_cmd(self.base / "slow", path).stdout
            for label in ("fast", "sse2"):
                self.assertEqual(self.run_cmd(self.base / label, path).stdout, expected, (label, doc))

        # Check each rounded value independently, including the negative
        # zero bit, for full arrays with many more than 256 elements.
        rng = random.Random(127)
        numbers = ["-0", "0", "-0.00", "1.7976931348623157e308"]
        for width in range(1, 20):
            for places in range(width):
                digits = str(rng.randrange(10**(width-1), 10**width))
                if places:
                    digits = digits[:-places] + "." + digits[-places:]
                numbers.extend((digits, "-" + digits))
        # A subnormal after a long prefix must preserve the initial
        # cursor and all values when retrying the list in portable code.
        for tokens in (numbers, numbers + ["1e-320", "-0", "42"]):
            doc = ", ".join(tokens)
            path.write_text(doc)
            expected = [len(doc)] + [struct.unpack("<Q", struct.pack("<d", float(n)))[0] for n in tokens]
            for label in ("fast", "sse2", "slow"):
                actual = self.run_cmd(self.base / label, path, "list").stdout
                self.assertEqual(list(map(int, actual.split())), expected, label)


if __name__ == "__main__":
    unittest.main()
