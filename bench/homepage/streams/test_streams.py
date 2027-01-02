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
# Apple Silicon times the column reader and keeps the portable program beside it.
# vela-small is the loop that small.py measures.
VELA = [DRIVERS["vela"][0], *(exe for exe in ("vela-stream", "vela-small") if OUT and (OUT / exe).exists())]

# Finished controls that still hash. Their rivals are part of published claims.
CONTROLS = [[name, *command[1:]] for lang, command in DRIVERS.items() for suffix in ("lanes", "kernel", "once", "kernel-once", "each")
            if OUT and (OUT / (name := f"{lang}-{suffix}")).exists()]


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

    @unittest.skipUnless(CONTROLS, "build the controls first")
    def test_controls(self):
        rng = random.Random(41)
        words = ["a", "é", "京", "🌊", "\\", '"', "\n", "plain text ", "0123456789abcdef"]
        documents = [b'"x"', b'["' + b"q" * 40 + b'"]', b"[]", b'{"":""}']
        # Cross the queue of 1,024 strings, the 64 KiB buffer and every lane
        # width, with and without escapes. Repeat text so stale bytes show.
        for lengths in (range(0, 200), [32] * 1023, [33] * 1024, [64] * 1025, [40] * 3000, [65535, 65536, 65537, 5, 200000],
                        [30000, 30000, 30000, 31, 32, 33], *[[50 * k + 32 for k in range(n)] for n in range(1, 18)]):
            plain = ["xyz0123"[i % 7] * n for i, n in enumerate(lengths)]
            documents.append(json.dumps(plain).encode())
            documents.append(json.dumps([s[:-1] + "\n" if s else s for s in plain]).encode())
            documents.append(json.dumps({s[:60]: s for s in plain}).encode())
        for _ in range(60):
            texts = ["".join(rng.choices(words, k=rng.randrange(40))) for _ in range(rng.randrange(60))]
            documents.append(json.dumps([texts, {t: t for t in texts}], ensure_ascii=rng.random() < 0.5).encode())
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "fixture"
            for document in documents:
                data.write_bytes(document)
                want = expected(document, 3)
                for exe, *mode in CONTROLS:
                    run = subprocess.run([OUT / exe, *mode, data, "3"], capture_output=True, timeout=20)
                    self.assertEqual((run.returncode, run.stdout), (0, want), (exe, document[:100], run.stderr))

    @unittest.skipUnless(OUT, "supply the build directory")
    def test_large_regular_file(self):
        # The final number begins past the Linux readFile limit. Reading
        # only a prefix must neither pass nor miss an invalid trailing byte.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "doc"
            body = b'[1,' + b' ' * (16 << 20) + b'-3.5e+02]'
            path.write_bytes(body)
            for program in VELA:
                self.assertEqual(subprocess.check_output([OUT / program, path, "2"]), expected(body, 2))
            for invalid in (b'x', b'\xff'):
                path.write_bytes(body + invalid)
                for program in VELA:
                    proc = subprocess.run([OUT / program, path, "1"], capture_output=True)
                    self.assertGreater(proc.returncode, 0)

    @unittest.skipUnless(OUT, "build the stream programs first")
    def test_large_unfinished_values(self):
        # Exercise the portable reader without requiring the Apple-only
        # measurement controls. Completed and cut-off values use the same
        # two sizes and both regular and varied object layouts.
        import broken
        reader = OUT / ("vela-stream" if "vela-stream" in VELA else DRIVERS["vela"][0])
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "records.json"
            for label, good in broken.valid():
                path.write_bytes(good)
                self.assertEqual(subprocess.check_output([reader, path, "1"], timeout=20),
                                 expected(good, 1), label)
            for label, bad in broken.documents():
                path.write_bytes(bad)
                result = subprocess.run([reader, path, "1"], capture_output=True, timeout=20)
                self.assertEqual((result.returncode, result.stdout), (1, b""), label)

    @unittest.skipUnless(OUT, "build the stream programs first")
    def test_parsers(self):
        with tempfile.TemporaryDirectory() as d:
            data = Path(d) / "fixture"

            def check(text, languages):
                data.write_bytes(text.encode("utf-8"))
                want = expected(data.read_bytes(), 3)
                commands = [[exe] for exe in VELA] if "vela" in languages else []
                commands += [DRIVERS[lang] for lang in languages if lang != "vela"]
                if set(languages) == set(DRIVERS):
                    commands += CONTROLS
                for exe, *mode in commands:
                    run = subprocess.run([OUT / exe, *mode, data, "3"], capture_output=True, timeout=20)
                    self.assertEqual(run.returncode, 0, (exe, run.stderr))
                    self.assertEqual(run.stdout, want, (exe, text[:100]))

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

            # Resume the general traversal at every kind of nested value.
            # Count duplicate keys and preserve signed zero at batch edges.
            members = r'"a":true, "a":-0, "b":null, "c":false, "d":"\u0078", "e":[], "f":{}'
            for sep in ('', ' ', '\r\n\t'):
                for value in ('["x", "y",{"z":0}]', '{"n":[-1,2]}', '1e308', '-2.5e-324',
                              '123456789012345678901', '"京"', '0.125'):
                    check('{' + members + ',' + sep + '"g":' + value + ',' + members + '}', ["vela"])
            check('[' * 127 + '{' + '"k":123,"k":"v","k":false}' + ']' * 127, ["vela"])
            for count in (1, 2, 15, 16, 17, 255, 256, 257, 513):
                strings = json.dumps(['"\\京🌊'] * count, ensure_ascii=count % 2 == 0)
                numbers = "[" + ",".join(["-0.12345678901234567e-240"] * count) + "]"
                for batch in (strings, numbers):
                    check('{"a":' + batch + ',"b":[0, {}],"c":' + batch + '}', ["vela"])
                    check("[" * 126 + '{"a":' + batch + '}' + "]" * 126, ["vela"])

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

            # Columns hold a fixed number of spans and numbers. Cross every
            # likely capacity with one kind of value, then with all of them,
            # so a full column meets each grammar position.
            for count in (255, 256, 257, 511, 512, 513, 1023, 1024, 1025, 2047, 2048, 2049, 4097):
                check("[" + ",".join(["-1.5"] * count) + "]", ["vela"])
                check("[" + ",".join(['"s\\n"'] * count) + "]", ["vela"])
                check("{" + ",".join(['"k":[]'] * count) + "}", ["vela"])
                check("[" + ",".join(['{"k\\t":"v","n":7}'] * count) + "]", ["vela"])
            # Put each kind of token on every offset of a 64-byte block, with
            # a block boundary inside strings, escapes, numbers and literals.
            unit = r'{"aé":[-12.5e1,true,null,"\\\"","\ud83c\udf0a"],"":{"b":false}}'
            for shift in range(66):
                check(" " * shift + "[" + unit + "," + unit + "]", ["vela"])
                check('["' + "x" * shift + '",' + unit + ',"' + "y" * (64 - shift % 64) + '"]', ["vela"])
            # Interleaved hashing refills lanes at different times. Use every
            # length around the block sizes, in rising and mixed order, and
            # leave one to nine strings in the last batch.
            sizes = list(range(0, 140))
            check(json.dumps(["ab" * (n // 2) + "c" * (n % 2) for n in sizes]), DRIVERS)
            rng.shuffle(sizes)
            check(json.dumps([chr(33 + n % 90).replace("\\", "x").replace('"', "y") * n for n in sizes]), DRIVERS)
            for count in range(1, 10):
                check(json.dumps([str(i) * (40 * i + 1) for i in range(count)]), DRIVERS)
            check(json.dumps(["é\n" * n for n in range(0, 90)]), DRIVERS)

            malformed = [b"", b"   ", b"[1,]", b"[+2]", b"[00]", b"[1.]", b"[1e]", b'["\xc0\x80"]',
                         b'{"a":0 "b":1}', b'{"a":false,}', b'{"a":"\\ud800"}', b'{}[]',
                         b'["\\u0000"]', b"[1e999]", b"[" * 129 + b"]" * 129, b"[{}",
                         b"[-]", b"1e+", b"-01", b"-.3", b"1.0.0", b"1.e10", b"1_0", b"1e1_2",
                         b'{"k":}', b'{"x":1]', b"{true:1}", b"null false", b"[,]", b"[1, ]",
                         b'["\\uDC00"]', b'["\\uD800\\u1234"]', b'["\\uFFFF\\"]',
                         b'{"k":[' * 64 + b"{}" + b"]}" * 64]
            prefix = ('{' + members + ',').encode()
            for tail in (b'null:0}', b'"a":1e+}', b'"b":"abc" trailing}', b'"b":-01}',
                         b'"c":[1,]}', b'"d":true,}', b'"e":', b'"x": [ "ok", "a" 0 ]}'):
                malformed.append(prefix + tail)
            for child in (b'[]', b'["x"]', b'[1.234e45]'):
                malformed.append(b"[" * 127 + b'{"a":' + child + b'}' + b"]" * 127)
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
            # Errors after a full column must still reject the whole document.
            for count in (1023, 1024, 2047, 2048, 2049):
                for item in (b"1", b'"s"', b'{"k":0}', b"[]"):
                    body = b",".join([item] * count)
                    malformed.extend([b"[" + body + b",]", b"[" + body, b"[" + body + b"}", b"[" + body + b"]]",
                                      b"[" + body + b",01]", b"[" + body + b',"\\x"]'])
            # Claims about parsing rest on this control, so it has to reject the same.
            checked = VELA + [exe for exe, *_ in CONTROLS if exe == "vela-each"]
            for bad in malformed:
                data.write_bytes(bad)
                for exe in checked:
                    run = subprocess.run([OUT / exe, data, "1"], capture_output=True, timeout=20)
                    self.assertEqual(run.returncode, 1, (exe, bad[:200], run.stderr))
                    self.assertNotIn(b"iters=", run.stdout, (exe, bad[:200]))


if __name__ == "__main__":
    unittest.main()
