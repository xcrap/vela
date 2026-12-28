"""Differential string tests for the native formatter and substring search."""
import json
from pathlib import Path
import random
import subprocess
import tempfile
import unittest


VELA = Path(__file__).resolve().parents[3] / "vela"
MAX = (1 << 64) - 1


def literal(s):
    return json.dumps(s, ensure_ascii=False)


class Formatting(unittest.TestCase):
    def execute(self, functions, statements, expected, inspect=False):
        with tempfile.TemporaryDirectory(prefix="vela-format-") as directory:
            source = Path(directory) / "format.vel"
            program = functions + "\nfn main() {\n" + "\n".join(statements) + "\n}\n"
            source.write_text(program, encoding="utf-8")

            def invoke(command):
                proc = subprocess.run([VELA, command, source], cwd=directory,
                                      capture_output=True, encoding="utf-8", timeout=30)
                self.assertEqual(proc.returncode, 0, proc.stderr)
                return proc.stdout

            # split on newline only, so whitespace and empty strings survive.
            actual = invoke("run").split("\n")
            self.assertEqual(len(actual), len(expected) + 1)
            self.assertEqual(actual[-1], "")
            for i, value in enumerate(expected):
                self.assertEqual(actual[i], str(value), f"native output line {i+1}")
            if inspect:
                return invoke("asm")

    def test_decimal_boundaries(self):
        # The formatter estimates decimal width from bit length and corrects
        # across a power of ten. Both sets of boundaries need coverage.
        values = {0, MAX, 10000000000000000001, 10101010101010101010}
        for base, digits in [(2, 64), (10, 20)]:
            for i in range(digits):
                values.update(base**i + delta for delta in (-1, 0, 1))
        # Exercise every 4-digit group, including runs of leading zeros.
        for magnitude in [10**16, 10**17, 10**18, 10**19]:
            for offset in [1, 10_000, 10**8, 10**12]:
                for group in [0, 1, 99, 100, 999, 1000, 9999]:
                    values.add(magnitude + group * offset)
        rng = random.Random(211)
        values.update(rng.getrandbits(64) for _ in range(80))
        cases = sorted(values)
        functions = """
fn show(n: u64) {
    plain = text(n)
    print(plain)
    print(plain.len)
    print(text(n))
    label = "Açores / " + text(n)
    print(label)
    print(label.len)
    print(contains(label, text(n)))
}
"""
        expected = []
        for n in cases:
            label = f"Açores / {n}"
            expected.extend([n, len(str(n)), n, label, len(label.encode()), "true"])
        asm = self.execute(functions, [f"show({n})" for n in cases], expected, inspect=True)
        self.assertIn("bl _vx_text", asm)
        self.assertIn("bl _vx_format_into", asm)

    def test_prefix_copy_boundaries(self):
        # The fast prefix copy handles 8..16 *bytes*, including overlapping
        # eight-byte writes. Exercise both stack locals and escaping results.
        prefixes = ["p" * n for n in range(20)] + ["São 🌋", "ç" * 8, "🌀" * 17]
        lines = []
        expected = []
        for i, prefix in enumerate(prefixes):
            lines.extend([f"local{i} = {literal(prefix)} + text(n)",
                          f"print(local{i})", f"print(escape({literal(prefix)}, n))"])
        for n in (0, 10, 123456789, MAX):
            for prefix in prefixes:
                expected.extend([f"{prefix}{n}"] * 2)
        functions = """
fn escape(prefix: string, n: u64) -> string { return prefix + text(n) }
fn copies(n: u64) {
""" + "\n".join(lines) + "\n}"
        asm = self.execute(functions, [f"copies({n})" for n in (0, 10, 123456789, MAX)],
                           expected, inspect=True)
        self.assertIn("bl _vx_format_into", asm)
        self.assertIn("bl _vx_append_num", asm)

    def test_stack_reuse_and_escaping_owners(self):
        functions = """
struct Ticket { label: string }
fn returnText(n: u64) -> string {
    value = "returned " + text(n)
    return value
}
fn returnRecord(n: u64) -> Ticket {
    value = "ticket " + text(n)
    return Ticket(value)
}
fn localCycle(n: u64) {
    for i in 0..5 {
        a = "á " + text(n + i)
        b = "two " + text(i)
        print(a)
        print(b)
        print(a.len)
    }
}
fn tightFrame(n: u64) {
    storage = bytes(16384)
    storage[16383] = 77
    fallback = "large " + text(n)
    print(fallback)
    print(storage[16383])
}
"""
        expected = []
        for i in range(5):
            a = f"á {(MAX + i) & MAX}"
            expected.extend([a, f"two {i}", len(a.encode())])
        expected.extend([f"large {MAX}", 77, f"returned {MAX}", "returned 0", "ticket 17"])
        statements = [f"first = returnText({MAX})", "alias = first", "first = returnText(0)",
                      "record = returnRecord(17)", f"localCycle({MAX})", f"tightFrame({MAX})",
                      "print(alias)", "print(first)", "print(record.label)"]
        asm = self.execute(functions, statements, expected, inspect=True)
        # Verify the test actually exercised both ownership paths.
        cycle = asm.split("_localCycle:", 1)[1].split("    ret", 1)[0]
        self.assertIn("bl _vx_format_into", cycle)
        for name in ("returnText", "returnRecord", "tightFrame"):
            body = asm.split(f"_{name}:", 1)[1].split("    ret", 1)[0]
            self.assertNotIn("bl _vx_format_into", body)
            self.assertIn("bl _vx_append_num", body)

    def check_search(self, cases):
        source = "fn has(s: string, needle: string) { print(contains(s, needle)) }"
        calls = [f"has({literal(s)}, {literal(needle)})" for s, needle in cases]
        expected = [str(needle.encode() in s.encode()).lower() for s, needle in cases]
        self.execute(source, calls, expected)

    def test_two_byte_search_at_every_offset(self):
        # Each NEON block consumes 17 valid bytes to test 16 candidate starts.
        cases = []
        for size in (0, 1, 2, 3, 15, 16, 17, 18, 31, 32, 33, 34, 47, 48, 49, 50, 64, 65, 66):
            cases.extend([("a" * size, "ab"), ("b" * size, "ab")])
            for start in range(size - 1):
                cases.append(("." * start + "ab" + "." * (size - start - 2), "ab"))
        self.check_search(cases)

    def test_unicode_overlaps_and_disjoint_needles(self):
        cases = [
            ("", ""), ("ç", ""), ("", "ç"), ("a", "ab"), ("a", "a"),
            ("aaaaaa", "aa"), ("ababa", "aba"), ("aaab", "aab"), ("xabxab", "ab"),
            ("café", "e\u0301"), ("cafe\u0301", "é"), ("Açores", "ç"),
            ("são miguel", "São"), ("🌋" * 12 + "🌊", "🌋🌊"), ("🌊🌊", "🌋"),
            ("0" * 33 + "1", "10"), ("1" + "." * 64 + "7", "17"),
            ("x" * 32 + "a", "ab"), ("x" * 16 + "za", "az"),
        ]
        for offset in (0, 1, 14, 15, 16, 17, 30, 31, 32, 33, 63, 64):
            s = "." * offset + "ç" + "🌊" * 8
            cases.extend([(s, "ç"), (s, "ã"), (s, "ç🌊")])
        self.check_search(cases)


if __name__ == "__main__":
    unittest.main(verbosity=2)
