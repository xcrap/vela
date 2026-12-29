"""Run the Vela literal converter independently of compiler tokenization."""
from decimal import Decimal, localcontext
import random
import struct
import unittest

import test as core_test


INF = 0x7ff0000000000000
BAD = (1 << 64) - 1
MODULE = core_test.HERE / "decimal.vel"
PROBE = r"""
import decimal

fn main() {
    input = readFile(arg(1))?
    start = 0
    for i in 0..input.len {
        if input[i] == 10 {
            token = slice(input, start, i)?
            print(decimal.bits(token))
            start = i + 1
        }
    }
}
"""


def reference(token):
    return struct.unpack(">Q", struct.pack(">d", float(token)))[0]


def exact(bits):
    return Decimal.from_float(struct.unpack(">d", struct.pack(">Q", bits))[0])


class DecimalLiterals(core_test.Core):
    def compare(self, pairs):
        source = self.work / "probe.vel"
        source.write_text(PROBE)
        app = self.compile(self.core, source, "probe", MODULE)
        inputs = self.work / "numbers"
        inputs.write_text("".join(token + "\n" for token, _ in pairs))
        actual = self.invoke(app, inputs).splitlines()
        self.assertEqual(len(actual), len(pairs))
        for (token, expected), output in zip(pairs, actual):
            self.assertEqual(int(output), expected, token[:96])

    def test_midpoints(self):
        # Compute exact halfway values from adjacent binary64 numbers.
        # Move one decimal unit to each side well beyond the retained
        # prefix to exercise the sticky tail, including the zero tie.
        cases = []
        with localcontext() as ctx:
            ctx.prec = 2600
            epsilon = Decimal("1e-1800")
            for lo in (0, 1, 2, (1 << 52) - 2, (1 << 52) - 1, 1 << 52,
                       (2 << 52) - 1, (1023 << 52) - 1, 1023 << 52,
                       (1023 << 52) + 1, INF - 2, INF - 1):
                hi = exact(lo + 1) if lo + 1 < INF else Decimal(2 ** 1024)
                mid = (exact(lo) + hi) / 2
                for value, expected in ((mid - epsilon, lo), (mid, lo + (lo & 1)),
                                        (mid + epsilon, lo + 1)):
                    token = format(value, "f")
                    if "." not in token:
                        token += ".0"
                    self.assertEqual(reference(token), expected)
                    cases.append((token, expected))
        self.compare(cases)

    def test_differential(self):
        tokens = [
            "0.0", "7e0", "2.5e-2", "7_000.0_1E+0_2", "0.1",
            "3.14159265358979323846264338327950288", "9007199254740993.0",
            "9007199254740995.0", "1.7976931348623157e308",
            "1.7976931348623158e308", "1.7976931348623159e308",
            "2.2250738585072014e-308", "4.9406564584124654e-324",
            "2.4703282292062327e-324", "2.4703282292062328e-324",
        ]
        rng = random.Random(47)
        for _ in range(500):
            n = rng.choice((1, 9, 17, 18, 19, 53, 150, 767, 768, 769, 920))
            digits = str(rng.randrange(1, 10)) + "".join(rng.choices("0123456789", k=n))
            point = rng.randrange(1, n + 1)
            exponent = rng.randrange(-327, 313) - point + 1
            tokens.append(f"{digits[:point]}.{digits[point:]}e{exponent:+}")
        self.compare([(token, reference(token)) for token in tokens])

    def test_all_exponents(self):
        # Seventeen significant digits round-trip a finite binary64.
        # Cover both ends of each normal exponent and subnormal powers.
        patterns = [1 << n for n in range(52)]
        for exponent in range(1, 2047):
            patterns.extend((exponent << 52, ((exponent + 1) << 52) - 1))
        cases = []
        for pattern in patterns:
            number = struct.unpack(">d", struct.pack(">Q", pattern))[0]
            cases.append((format(number, ".16e"), pattern))
        self.compare(cases)

    def test_long_exponents_and_compensating_zeros(self):
        zeros = "0" * 140000
        huge = "9" * 140000
        self.compare([
            ("7e+" + huge, INF), ("7e-" + huge, 0), ("0.0e" + huge, 0),
            ("1e-" + huge + "x", BAD), ("1e" + zeros + "3", reference("1e3")),
            ("125" + zeros + "e-140002", reference("1.25")),
            ("0." + zeros + "125e140001", reference("1.25")),
        ])

    def test_malformed(self):
        self.compare([(token, BAD) for token in (
            "", ".", ".e1", "e5", "1.5e", "1e+", "1e-", "1e2.0", "1e2e3",
            "1.2.3", "0x1.0", "_1.0", "1_.0", "1._0", "1.0_", "1.2__3",
            "1e_1", "1e+_1", "1e1_", "1e1__1", "NaN", "inf", "-1.0",
        )])


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(DecimalLiterals(name) for name in vars(DecimalLiterals)
                              if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
