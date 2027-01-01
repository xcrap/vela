"""Preserve JSON token bytes across vector growth and compaction boundaries."""
from pathlib import Path
import platform
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase, VELA


class Compact(NativeCase):
    def test_append_value(self):
        # A marker follows each valid value immediately, even when the next
        # input starts with whitespace. Invalid input is always the last row.
        exe = self.build(r"""
import builder
import json

fn main() {
    doc = readFile(arg(1))?
    i = 0
    row = 0
    while i < doc.len {
        out = byteVector()
        for attempt in 0..2 {
            clear(mut out)
            for k in 0..row % 129 { push(mut out, 'x') }
            end = json.appendValue(mut out, doc, i)
            if end == 0 {
                print(builder.finish(out)?)
                return
            }
            if end >= doc.len || doc[end] != '|' { fail("wrong end offset") }
            print(builder.finish(out)?)
            if attempt == 1 { i = end + 1 }
        }
        row = row + 1
    }
}
""")
        docs = []
        expected = []

        def case(source, compact):
            prefix = "x" * (len(docs) % 129)
            docs.append(source + "|")
            expected.extend([prefix + compact] * 2)

        # Move odd and even runs through every lane, including runs longer
        # than a block. Strings at both sides of each quote contain spaces.
        for n in range(129):
            for pairs in (0, 1, 33):
                for odd in (False, True):
                    run = "\\" * (pairs * 2)
                    suffix = '\\"  b "' if odd else '"'
                    token = '"' + "a" * n + " " + run + suffix
                    other = r'" é🌊 \u0020 \uD834\uDD1E \t "'
                    source = ('\r\n { "k" : [ ' + token + ' ,\t' + other +
                              ' ],\n "k" : -0.0030E+04 }')
                    compact = '{"k":[' + token + ',' + other + '],"k":-0.0030E+04}'
                    case(source, compact)
        # Fill the initial eight slots before a long whitespace run.
        case('[1,2,3,4' + ' \r\n\t' * 4096 + ']', '[1,2,3,4]')
        case('[' + ' \r\n\t' * 257 + 'true, "' + ' ' * 9000 + '" ]',
             '[true,"' + ' ' * 9000 + '"]')
        # Reject the final malformed value without changing the prefix.
        path = self.base / "input"
        for invalid in ("[1,]", '{"key": "bad\\uD800"}', '["' + "z" * 2048 + '", 1e+]'):
            path.write_text("".join(docs) + invalid)
            result = self.run_cmd(exe, path).stdout.splitlines()
            self.assertEqual(result, expected + ["x" * (len(docs) % 129)])

    @unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
    def test_native_entry(self):
        # Compile an ordinary program, then put a trap at the original
        # body to verify valid calls actually use the native prefix.
        src = self.base / "probe.vel"
        src.write_text(r"""
import builder
import json

fn main() {
    doc = readFile(arg(1))?
    out = byteVector()
    push(mut out, '!')
    if arg(2) == "bounds" {
        print(json.portableAppendCompact(mut out, doc, 0, doc.len + 1))
        return
    }
    if arg(2) == "empty" {
        print(json.portableAppendCompact(mut out, doc, ~0, 3))
        print(builder.finish(out)?)
        return
    }
    // Begin inside a string, just after its opening quote.
    i = (1 << 63) | 2
    while i != doc.len {
        i = json.portableAppendCompact(mut out, doc, i, doc.len)
        if i != doc.len { i = json.portableCompactByte(mut out, doc, i, doc.len) }
    }
    print(builder.finish(out)?)
}
""")
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", ROOT / "packages/vela/bootstrap/core/runtime.sh").stdout)
        label = "user_9600_json_portableAppendCompact"
        self.assertIn(label + ":", asm)
        programs = {"native": asm, "portable": asm.replace(label, "slow_compact"),
                    "trapped": asm.replace(label + ":", label + ":\nb vc_trap")}
        doc = self.base / "input"
        token = ' ' * 124 + r'\" a ' + 'é' * 144 + '\\' * 129 + r'" b "'
        doc.write_text('["' + token + ' ,\r\n true ]')
        for mode, source in programs.items():
            listing = self.base / "probe.s"
            listing.write_text(source)
            program = self.base / mode
            self.run_cmd(ROOT / ".build/x86_64/vela-core-link", listing, "-o", program, "--kernel", kernel)
            program.chmod(0o700)
            self.assertEqual(self.run_cmd(program, doc).stdout, '!' + token + ',true]\n')
            if mode != "trapped":
                self.assertEqual(self.run_cmd(program, doc, "empty").stdout, "3\n!\n")
                self.run_cmd(program, doc, "bounds", status=70)


if __name__ == "__main__":
    unittest.main()
