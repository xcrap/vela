"""Compare managed JSON output and repeated rows with their Vela bodies."""
from pathlib import Path
import platform
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase, VELA

LINK = ROOT / ".build/x86_64/vela-core-link"
RUNTIME = ROOT / "packages/vela/bootstrap/core/runtime.sh"

SOURCE = r"""
import json
import builder
import scan

fn direct(doc: string, data: Blob) {
    // One projected counter and an untouched scratch column. Begin after
    // a sentinel and expose the whole buffer, including unused tail words.
    plan = vector()
    push(mut plan, 0x3a226b227b000105) // {"k": then column 1 and width 5
    row = array(2)
    row[1] = 77
    out = array(8)
    cursor = array(1)
    cursor[0] = 1
    for i in 0..out.len { out[i] = i + 99 }
    print(json.portableRepeats(doc, data, 0, 1, plan, mut row, mut out, mut cursor))
    print(cursor[0])
    for value in row { print(value) }
    for value in out { print(value) }
}

fn main() {
    doc = arg(1)
    mode = arg(2)
    if mode == "direct" || mode == "other" {
        if mode == "direct" { direct(doc, scan.asBytes(doc)?) }
        else { direct(doc, scan.asBytes("other input bytes")?) }
        return
    }
    if mode == "rows" {
        fields = dict()
        fields["count"] = 0
        fields["list"] = 0
        fields["x"] = 0
        values = array(17)
        for i in 0..values.len { values[i] = 100 + i }
        print(json.numericRows(doc, "items", 1, mut fields, mut values))
        for value in values { print(value) }
        return
    }
    out = byteVector()
    if mode != "grow" {
        for i in 0..512 { push(mut out, ' ') }
        clear(mut out)
    }
    push(mut out, '!')
    if mode == "range" {
        print(json.portableAppendRange(mut out, doc, 2, doc.len - 1))
    } else if mode == "bad" {
        print(json.portableAppendRange(mut out, doc, 0, doc.len + 1))
    } else {
        print(json.appendValue(mut out, doc, 1))
    }
    push(mut out, '?')
    print(builder.finish(out)?)
}
"""


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class JsonWriter(NativeCase):
    def test_writer(self):
        src = self.base / "probe.vel"
        src.write_text(SOURCE)
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", RUNTIME).stdout)
        # Exact paths must complete even with a trap at the ordinary entry.
        trapped = asm
        for op in ("portableAppendRange", "appendValue", "portableRepeats"):
            label = "user_9600_json_" + op + ":"
            self.assertIn(label, asm)
            trapped = trapped.replace(label, label + "\nb vc_trap")
        for target, listing in (("fast", asm), ("exact", trapped),
                                ("slow", asm.replace("user_9600_json_", "user_9600_slow_"))):
            program = self.base / "probe.s"
            program.write_text(listing)
            exe = self.base / target
            self.run_cmd(LINK, program, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)

        def compare(doc, mode, exact=False):
            want = self.run_cmd(self.base / "slow", doc, mode).stdout
            self.assertEqual(self.run_cmd(self.base / "fast", doc, mode).stdout, want, doc)
            if exact:
                self.assertEqual(self.run_cmd(self.base / "exact", doc, mode).stdout, want, doc)

        for n in range(1, 68):
            compare("__" + ("0123456789" * 7)[:n] + "_", "range", True)
        compare("___", "range")
        compare("__" + "京" * 5000 + "_", "range")
        self.run_cmd(self.base / "fast", "x", "bad", status=70)
        for value in ("2", "0", "-1.0", "1.25E+03", "0e-1", "01", '"京🌊"', '""',
                      "0" * 32, "1" * 120, '"x' + "abc" * 25 + '"'):
            compare("_" + value + "!", "value", True)
        for value in ("", " ", "-", "-x", "1.", "1e", "1.e1", "1e-", "false", "null",
                      " 17", " [ 1, 2 ]", '"unterminated', '"\n"', r'"\q"', r'"\ud800"',
                      r'"\u0000"', r'"\ud83c\udf0a"', '"' + "a" * 530 + '"'):
            compare("_" + value, "value")
            compare("_" + value, "grow")

        row = '{"count":12,"list":["京","abc"],"x":12345678}'

        def rows(*records):
            return '{"items":[' + ','.join(records) + ']}'

        for value in ('[]', '[""]', '["a","b","c"]', '["' + "x" * 120 + '"]'):
            other = row.replace('["京","abc"]', value)
            compare(rows(row, other, row, other), "rows", True)
        for value in ('[', '[,]', '["a",]', '["a" "b"]', '["a"]x', '["a\nb"]', r'["\q"]',
                      r'["\n"]', '[1,2]', '[{"a":1}]', '["a", "b"]', '[ ]', 'true', 'null'):
            compare(rows(row, row, row.replace('["京","abc"]', value), row), "rows")
        for i in range(len(row)):
            compare(rows(row, row, row[:i]), "rows")
        compare(rows(*([row] * 6)), "rows")

        # Cover the full short-escape alphabet, invalid codes and SIMD
        # boundaries. Escaped keys still need normal field-name decoding.
        for code in range(1, 128):
            char = chr(code)
            valid = char in '"\\/bfnrt'
            value = '"abc\\' + char + 'def"'
            compare("_" + value, "value", valid)
            other = row.replace('["京","abc"]', value)
            compare(rows(row, other, row), "rows", valid)
        for n in (0, 14, 15, 16, 31, 32, 63):
            value = '["' + "a" * n + r'\"\\b"]'
            compare(rows(row, row.replace('["京","abc"]', value)), "rows", True)
        escaped = row.replace('count', r'\u0063ount')
        compare(rows(row, escaped, row), "rows")
        compare(rows(escaped, escaped, escaped), "rows", True)

        # A miss after completed rows must preserve the previous end and
        # cursor. Exhausting output space leaves the scratch row intact.
        unit = '{"k":12345678}'
        compare(','.join([unit] * 3), "direct", True)
        compare(','.join([unit] * 4), "direct")
        compare(unit, "other")
        for tail in ('{"z":12345678}', '{"k":02}', '{"k":18446744073709551616}',
                     '{"k":12345678.0}', '{"k":12345678', ' ', '  ' + unit, '[]'):
            compare(unit + ',' + unit + ',' + tail, "direct")


if __name__ == "__main__":
    unittest.main()
