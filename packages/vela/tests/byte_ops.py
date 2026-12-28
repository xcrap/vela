"""Checked byte algorithms and the read-only byte reduction."""
import json
from pathlib import Path
import random
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class ByteOps(NativeCase):
    def test_hex_and_sum(self):
        program = self.build("""
import hex
fn main() {
    input = arg(1)
    output = heap(input.len / 2)
    if !hex.decode(input, mut output) { print("invalid") }
    print(hex.encode(output))
    sum = 0xffffffffffffffff
    for b in output { sum = sum + b }
    print(sum)
}
""")
        asm = self.run_cmd(VELA, "asm", "example.vel").stdout
        self.assertIn("bl _vx_sum_bytes", asm)
        for n in (0,1,15,16,17,31,32,63,64,65,257,8191,8192,8193,32769):
            data = bytes((i * 13 + 19) & 255 for i in range(n)) if n < 8000 else b"\xff" * n
            got = self.run_cmd(program, data.hex().upper()).stdout.splitlines()
            self.assertEqual(got, [data.hex(), str((sum(data) - 1) % (1 << 64))])
        for bad in ["a", "ffX0", "gg"*16, "F"*31+"G", "A"*32+"ZZ", "Å", "~~", "[]"]:
            lines = self.run_cmd(program, bad).stdout.splitlines()
            self.assertEqual(lines[:2], ["invalid", "00" * (len(bad.encode()) // 2)])

    def test_fixed_size_and_loans(self):
        code = """
import hex
fn main() {
    out = [10, 20]
    print(hex.decode("aa", mut out))
    print(out[1])
}
"""
        self.assertEqual(self.run_cmd(self.build(code)).stdout, "false\n20\n")
        for bad, error in [("out", "borrow_mode"), ("mut table", "type_mismatch")]:
            source = code.replace("out = [", "table = array(2)\n    out = [").replace("mut out", bad)
            (self.base / "bad.vel").write_text(source)
            proc = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
            self.assertEqual(json.loads(proc.stdout)["code"], error)

    def test_progression_and_fallbacks(self):
        template = """
fn fill(n: u64, seed: u64) {
    data = heap(n)
    state = seed
    for mut item in data {
        state = state * MULT + 1013904223
        item = (state >> SHIFT) & MASK
        EFFECT
    }
    print(state)
    digest = 0
    for b in data { digest = digest * 257 + b }
    print(digest)
}
"""
        lengths = (0, 1, 63, 64, 65, 257, 8193)
        limit = (1 << 64) - 1
        calls = [f"fill({n}, {limit - n})" for n in lengths]
        for a, shift, mask, effect in [(1664525, 0, 255, False), (limit - 2, 7, 85, False),
                                       (1664525, 24, 255, False), (1664525, 25, 255, False),
                                       (1664525, 16, 255, True)]:
            source = (template.replace("MULT", str(a)).replace("SHIFT", str(shift))
                      .replace("MASK", str(mask)).replace("EFFECT", "state = state + 1" if effect else ""))
            exe = self.build(source + "fn main() {\n" + "\n".join(calls) + "\n}")
            asm = self.run_cmd(VELA, "asm", "example.vel").stdout
            self.assertEqual("bl _vx_byte_progression" in asm, shift <= 24 and not effect)
            expected = []
            for n in lengths:
                state, digest = limit - n, 0
                for _ in range(n):
                    state = (state * a + 1013904223) & limit
                    digest = (digest * 257 + ((state >> shift) & mask)) & limit
                    state = (state + int(effect)) & limit
                expected.extend([state, digest])
            self.assertEqual(list(map(int, self.run_cmd(exe).stdout.split())), expected)

    def test_byte_span_bounds_and_side_effects(self):
        source = """
fn total(data: u8[], start: u64, stop: u64) -> u64 {
    sum = 0xffffffffffffffff
    for i in start..stop { sum = sum + data[i] }
    return sum
}
fn main() {
    a = [1, 255, 7, 5]
    print(total(a, 1, 4))
    print(total(a, 6, 6))
    print(total(a, 8, 7))
    print(total(a, 2, 5))
}
"""
        exe = self.build(source)
        self.assertIn("bl _vx_sum_bytes", self.run_cmd(VELA, "asm", "example.vel").stdout)
        run = self.run_cmd(exe, status=70)
        self.assertIn("out of bounds", run.stderr)
        self.assertEqual(run.stdout.splitlines(), ["266", str(2**64 - 1), str(2**64 - 1)])
        exe = self.build(source.replace("sum = sum +", "print(i)\n        sum = sum +"))
        self.assertNotIn("bl _vx_sum_bytes", self.run_cmd(VELA, "asm", "example.vel").stdout)
        self.assertEqual(self.run_cmd(exe, status=70).stdout.splitlines()[-3:], ["2", "3", "4"])

    def test_scan(self):
        exe = self.build("""
import scan
fn main() {
    s = arg(1)
    a = heap(s.len)
    for i in 0..s.len { a[i] = s[i] }
    lines = scan.lineLengths(a)
    for n in lines { print(n) }
    print(scan.find(a, 0, arg(2)))
    print(scan.find(a, 1, arg(2)))
    print(scan.find(a, 0xffffffffffffffff, arg(2)))
}
""")
        rng = random.Random(505)
        for length in (0,1,15,16,17,63,64,65,128,129,511,8193):
            s = "".join(rng.choices("abaab\n", k=length))
            for needle in ["", "b", "abaab", "a" * 36]:
                data = s.split("\n")
                if not data[-1]:
                    data.pop()
                found = [s.find(needle, i) for i in (0,1)]
                expected = list(map(len,data)) + [n if n >= 0 else length for n in found] + [length]
                self.assertEqual(list(map(int,self.run_cmd(exe,s,needle).stdout.split())), expected)

    def test_search_candidates(self):
        # Multiple candidates share the filter bytes. Only one matches in
        # full. Check every possible unaligned start across both SIMD widths.
        exe = self.build("""
import scan
fn main() {
    src = arg(1)
    data = heap(src.len)
    for i in 0..src.len { data[i] = src[i] }
    for i in 0..src.len + 2 { print(scan.find(data, i, arg(2))) }
}
""")
        for needle in ["ab", "abc", "abac", "abcd", "abcde", "abcdef",
                       "abcdefg", "abcdefgh", "abcdefghi", "öxê", "a" * 31 + "b"]:
            prefix = needle[:-1] + "~"
            s = (prefix * 20 + needle + prefix * 3 + needle).encode()
            expected = []
            for start in range(len(s) + 2):
                at = s.find(needle.encode(), start)
                expected.append(len(s) if at < 0 else at)
            got = self.run_cmd(exe, s.decode(), needle).stdout.splitlines()
            self.assertEqual(list(map(int, got)), expected, needle)

    def test_unsigned(self):
        exe = self.build("""
import scan
fn main() {
    s = arg(1)
    a = heap(s.len + 2)
    for i in 0..s.len { a[i + 1] = s[i] }
    n = scan.unsigned(a, 1, s.len + 1)
    padded = heap(s.len + 32)
    for i in 0..s.len { padded[i + 3] = s[i] }
    padded[s.len + 3] = 255
    fast = scan.unsigned(padded, 3, s.len + 3)
    if fast.ok != n.ok || fast.value != n.value { fail("padded scan disagrees") }
    print(n.ok)
    print(n.value)
    bad = scan.unsigned(a, 1, a.len + 1)
    print(bad.ok)
}
""")
        inputs = ["", "18446744073709551615", "18446744073709551616", "000"*10+"9",
                  "1234567/", "+1", "99È", "0", "00001", "1234567a1234567b"]
        inputs += ["0123456789012345678"[:i] + "/" + "9"*(18-i) for i in range(19)]
        inputs += ["1234567890123456789"[:n] for n in range(1,20)]
        for s in inputs + ["9"*k for k in range(1,23)]:
            ok = s.isascii() and s.isdigit() and int(s) < 1<<64
            self.assertEqual(self.run_cmd(exe, s).stdout.splitlines(),
                             [str(ok).lower(), str(int(s) if ok else 0), "false"], s)


if __name__ == "__main__":
    unittest.main(verbosity=2)
