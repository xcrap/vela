"""Offline boundary cases for a previously built stream comparison."""
import itertools
import json
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from run import DRIVERS, expected, orders

OUT = Path(sys.argv.pop(1)).resolve() if __name__ == "__main__" and len(sys.argv) > 1 else None


class Checks(unittest.TestCase):
    def test_orders(self):
        labels = list(DRIVERS)
        cycle = orders(labels, 4)
        for column in zip(*cycle):
            self.assertCountEqual(column, labels)
        neighbors = [p for row in cycle for p in zip(row, row[1:])]
        self.assertCountEqual(neighbors, itertools.permutations(labels, 2))
        self.assertEqual(orders(["a", "b"], 2), [["a", "b"], ["b", "a"]])
        with self.assertRaises(ValueError):
            orders(labels, 3)

    def test_reference(self):
        self.assertEqual(expected(b'{"x":0,"x":1}', 2).split()[:7],
                         b"iters=2 objs=2 arrs=0 keys=4 strs=0 nums=4 trues=0".split())
        self.assertTrue(expected(b"-0", 1).endswith(b"num_bits_sum=8000000000000000\n"))
        with self.assertRaises(ValueError):
            expected(b"NaN", 1)

    @unittest.skipUnless(OUT, "supply the build directory")
    def test_parsers(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "fixture"

            def check(text, languages):
                data.write_bytes(text.encode("utf-8"))
                want = expected(data.read_bytes(), 3)
                for lang in languages:
                    exe, *mode = DRIVERS[lang]
                    run = subprocess.run([OUT / exe, *mode, data, "3"], capture_output=True, timeout=20)
                    self.assertEqual(run.returncode, 0, (lang, run.stderr))
                    self.assertEqual(run.stdout, want, (lang, text[:100]))

            check('{"x":{"é": [1.01, 2, null, true, false, {}, []]}, "x": "🌊", '
                  '"\\u2603":"\\ud83c\\udf0a\\n\\t\\""}', DRIVERS)
            # Exercise exact integer rounding, subnormals, exponents, signs,
            # and decimal tie boundaries independently of aggregate hashes.
            for literal in ["-0", "-0.0", "1.25", "0.49999999999999999", "5e-324",
                            "9007199254740993", "-9007199254740995", "1.7976931348623157E308",
                            "123456789012345678", "12345678901234567.8", "18446744073709551615",
                            "3.1415926535897932384626433832795028841971"]:
                check("[" + literal + "]", ["vela"])
            # Rounding the integer coefficient before division gives a
            # different binary64 value on each side of these powers of two.
            # Isolate each number so opposite errors cannot cancel in the sum.
            for literal in ("16383.999999999999", "16384.000000000013",
                            "127.99999999999999", "128.00000000000005",
                            "15.999999999999999", "16.000000000000009",
                            "0.9999999999999999", "1.0000000000000003",
                            "0.015624999999999999", "0.015625000000000009"):
                check("[" + literal + ",null,false,true]", ["vela"])
            for position in range(1, 19):
                for n in range(9007199254740990, 9007199254740996):
                    raw = str(n).zfill(position + 1)
                    token = raw[:-position] + "." + raw[-position:]
                    check("[" + token + "]", ["vela"])
            check(r'["\ud83c\udf0a\u0080\u2600",{"\u00e9":"\u20ac\u03a9"}]', ["vela"])
            # Force every transition around an escaped field, including
            # multiple escaped scalars, adjacent quotes and reused keys.
            for length in (0, 1, 7, 8, 15, 16, 17, 32, 63, 64):
                name = 'x' * length + r'\u00e9\u20ac\ud83d\ude00\\\"'
                check('{"' + name + '": "", "' + name + '" : [0.12345678,'
                      '-1.0000000000000001, {"":"'+ name + '"}, [], true]}', ["vela"])
            check('[' + ', '.join('[-0,' + str(n) + '.0123456789012]' for n in range(100)) + ']', ["vela"])
            # Exercise partial rows, exact and overfull batches, and
            # fallback to the ordinary reader between two complete rows.
            for length in (1, 255, 256, 257, 513):
                row = "[" + ",".join(["-0.12345678901234567"] * length) + "]"
                check("[" + row + ",[1,2.50],[3.1e2]," + row + ",[],[true]]", ["vela"])
            for token in ("-0", "16.000000000000009", "1.0000000000000003",
                          "0.49999999999999999", "9223372036854775808", "1.2e-322"):
                check("[[1],[" + token + "],[-0.0,12.34]]", ["vela"])
            for width in range(1, 20):
                for suffix in ('', 'e2', 'E-3'):
                    check('1.' + ('1234567890' * 2)[:width] + suffix, ["vela"])
            # Keep enough trailing data to exercise a full 16-byte
            # fractional scan, even for an exponent in the first few lanes.
            for width in range(1, 17):
                prefix = "7." + "3" * width
                check("[" + prefix + "E-2,true,null,false,[]]", ["vela"])
            rng = random.Random(37)
            values = []
            for n in range(1, 19):
                for i in range(100):
                    digits = str(rng.randrange(10**(n - 1), 10**n))
                    split = rng.randrange(1, n + 1)
                    values.append(("-" if i % 2 else "") + digits[:split] +
                                  ("." + digits[split:] if split < n else ""))
            check("[" + ",".join(values) + "]", DRIVERS)

            # Consecutive escaped keys and values alternate scalar widths.
            # Check repeated traversals for scratch bytes leaking into hashes.
            check("{" + ",".join([r'"\n":"\ud83d\ude00\r"', r'"\t":"\u20ac\u00e9"',
                                   r'"\n":"\u0001"', r'"":"\n"'] * 512) + "}", ["vela"])

            # Shift every special byte across a word boundary. Decode both
            # key spellings, including duplicates and surrogate pairs.
            pairs = []
            for n in range(34):
                prefix = "A" * n
                for suffix in ['"', "\\", "\n\r\b\t\f/", "\x01\x7f", "é京🌊", "\U0010ffff"]:
                    value = prefix + suffix + " !#]" * 4
                    plain = json.dumps(value, ensure_ascii=False)
                    escaped = json.dumps(value).replace("/", r"\/")
                    pairs.extend([plain + ":" + escaped, escaped + ":" + plain])
            check("{" + ",".join(pairs) + "}", ["vela"])
            # Long runs with non-ASCII bytes end at each lane of the
            # final SIMD block. Escaped quotes must not terminate a field.
            for length in range(16):
                prefix = "A" * length + "é京🌊" * 455
                check('["' + prefix + r'\n\"\\\/\u00E9' + prefix + '","' + prefix + '"]', ["vela"])
            check("[" * 128 + '""' + "]" * 128, ["vela"])
            check('{"k":[' * 64 + "true" + "]}" * 64, ["vela"])
            for leaf in ["{}", "[]"]:
                check("[" * 127 + leaf + "]" * 127, ["vela"])
            for width in [*range(17), 255, 4097]:
                gap = "\n" + " " * width + "\t\r"
                doc = '{"a": [1, {}, [], false], "b": null}'.replace(" ", gap)
                check(gap + doc + gap, ["vela"])

            # Fit 85 triples into the 257-word scratch buffer, then force
            # fallback. Keep duplicate names, non-ASCII and every tag.
            for count in (1, 84, 85, 86):
                fields = ['"京":' + ('[]', '{}', '999999999999999999')[i % 3] for i in range(count)]
                obj = '{' + ',\r\n'.join(fields) + '}'
                check('[' + obj + ',[1,2],[-0],{"n":1,"f":0.5},' + obj + ']', ["vela"])
            for width in (0, 15, 16, 17, 31, 32, 63):
                gap = "\n" + " " * width + "\t"
                check(gap.join(['{', '"a"', ':', '42', ',', '"a"', ':', '[]', '}']), ["vela"])
            for leaf in ('{"n":0}', '{"n":[]}'):
                check("[" * 126 + leaf + "]" * 126, ["vela"])
            check("[" * 127 + '{"n":0}' + "]" * 127, ["vela"])

            # Test the 19-digit cutoff and each short or partial digit
            # group both at EOF and with a full following word available.
            for n in range(1, 25):
                token = ("9876543210" * 3)[:n]
                for literal in (token, "-0." + token, token + ".123e-2"):
                    check(literal, ["vela"])
                    check("[" + literal + ",null,false]", ["vela"])

            # Compare signed binary64 conversion around the transition
            # from a packed coefficient to the complete range reader.
            for digits in [18, 19, 20, 21]:
                raw = ("9876543210" * 3)[:digits]
                for split in range(1, digits):
                    decimal = raw[:split] + "." + raw[split:]
                    check("[-0.0,-" + decimal + "," + decimal + "e-2]", ["vela"])

            malformed = [b"", b"   ", b"[1,]", b"[+2]", b"[00]", b"[1.]", b"[1e]", b'["\xc0\x80"]',
                         b'{"a":0 "b":1}', b'{"a":false,}', b'{"a":"\\ud800"}', b'{}[]',
                         b'["\\u0000"]', b"[1e999]", b"[" * 129 + b"]" * 129, b"[{}",
                         b"[-]", b"1e+", b"-01", b"-.3", b"1.0.0", b"1.e10", b"1_0", b"1e1_2",
                         b'{"k":}', b'{"x":1]', b"{true:1}", b"null false", b"[,]", b"[1, ]",
                         b'["\\uDC00"]', b'["\\uD800\\u1234"]', b'["\\uFFFF\\"]',
                         b'{"k":[' * 64 + b"{}" + b"]}" * 64]
            malformed.append(b"[" * 127 + b'{"a":[]}' + b"]" * 127)
            for tail in (b'01}', b'1e}', b'1.}', b'0,}', b'[]x}', b'1, "b":}', b'1}[]', b'[]'):
                malformed.append(b'{"a":3, "a":' + tail)
            for width in (15, 16, 31, 32):
                malformed.append(b'{"a":0,' + b' ' * width + b'\x0b"b":1}')
            for tail in (b"[1,]", b"[--1]", b"[1.]", b"[01]", b"[1e9999]", b"[1", b"[]]", b"[2] [3]"):
                malformed.append(b"[[0,-2.5]," + tail + b"]")
            malformed.extend([b'{"k":[1],[2]}', b"[1],[2]", b"[[1],[2],]"])
            for width in range(1, 17):
                prefix = b"[7." + b"3" * width
                for exponent in (b"e", b"E+", b"e-"):
                    malformed.append(prefix + exponent + b",true,null,false,[]]")
            for i in range(32):
                prefix = b"x" * (i + 8)
                for bad in [b"\x01", b"\x1f", b"\n", b"\\q", b"\\udfff", b"\\u0000"]:
                    malformed.append(b'["' + prefix + bad + b'abcdefghi"]')
                for bad in [b"/", b":", b"_", "é".encode()]:
                    malformed.append(b"[1" + b"2" * i + bad + b"34567891]")
                malformed.append(b"[0,\n" + b" " * (8 + i) + b"\x0btrue]")
            malformed.extend([b'{"k": [' + b"\n" + b" " * 4097 + b",null]}",
                              b"1e+-1", b"1e--1", b"1e2.3", b"1.0E", b"-0e+",
                              b'["' + b"x" * 4096 + b"\\", b'["' + b"a" * 4095 + b'\\u12"]'])
            for code in range(1, 128):
                if code not in b'"\\/bfnrtu':
                    malformed.append(b'["ok\\n\\' + bytes([code]) + b'x"]')
            for tail in (b'\\', b'\\n', b'\\u', b'\\u123', b'\\ud800\\u1234', b'\\ud800'):
                malformed.append(b'"prefix\\n\\r' + tail)
            for bad in malformed:
                data.write_bytes(bad)
                run = subprocess.run([OUT / "vela-json", data, "1"], capture_output=True, timeout=20)
                self.assertEqual(run.returncode, 1, (bad, run.stderr))
                self.assertNotIn(b"iters=", run.stdout, bad)


if __name__ == "__main__":
    unittest.main()
