"""The JSON encoder: native kernel at guard pages, and whole programs."""
import json
from pathlib import Path
import platform
import random
import re
import subprocess
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[2] / "tools"))
from native_case import NativeCase, VELA

KERNEL = HERE.parent / "src/arm64/quote.s"
ENTRIES = {"portableQuoteSize": "json_size", "portableEncode": "json_encode",
           "portableAppendRun": "json_run", "appendString": "json_append",
           "portableAppendRange": "json_range", "portableAppendCompact": "json_compact"}
BODIES = {"portableEncode": "body_encode", "appendString": "body_append",
          "portableAppendRange": "body_range", "portableAppendCompact": "body_range"}
NATIVE = sys.platform == "darwin" and platform.machine() == "arm64"


def quote(text):
    """Encode without the JSON module, which spells \\n and DEL differently."""
    return '"' + "".join("\\u00%02x" % ord(c) if c < " " else "\\" + c if c in '"\\' else c
                         for c in text) + '"'


def apple(source):
    """Translate the same constructs as tools/darwin/assembly.vel."""
    source = source.replace(".section .rodata", ".section __TEXT,__const")
    source = re.sub(r"(adrp x\d+, )([.\w]+)", r"\1\2@PAGE", source)
    return re.sub(r":lo12:([.\w]+)", r"\1@PAGEOFF", source)


class Quote(NativeCase):
    @unittest.skipUnless(NATIVE, "Apple Silicon only")
    def test_kernel_bounds(self):
        source = apple(KERNEL.read_text())
        code = re.sub(r"//.*", "", source)
        # Callers keep values in these registers across a call.
        self.assertEqual(re.findall(r"\b(?:[wx](?:18|19|2\d|30)|[vqdsb](?:[89]|1[0-5]))\b", code), [])
        self.assertNotRegex(code, r"(?m)^\s*(?:bl|blr|svc)\b|\bsp\b")
        # A conditional branch cannot always reach a Vela body.
        hooks = re.findall(r"(?m)^// hook user_9600_json_(\w+) \.Njson_\1$", source)
        self.assertEqual(sorted(hooks), sorted(ENTRIES))
        bodies = "|".join(hooks)
        self.assertNotRegex(code, rf"(?m)^\s*(?:b\.\w+|cbn?z|tbn?z)\b.*\.Njson_(?:{bodies})_body\b")
        for name, symbol in ENTRIES.items():
            source += f"\n.globl _{symbol}\n.set _{symbol}, .Njson_{name}\n"
        for name, symbol in BODIES.items():
            source += f"\n.Njson_{name}_body:\n    b _{symbol}\n"
        assembly = self.base / "quote.s"
        assembly.write_text(source)
        probe = self.base / "probe"
        self.run_cmd("clang", "-arch", "arm64", "-O2", "-Wall", "-Werror", assembly,
                     HERE / "quote_probe.c", "-o", probe)
        run = subprocess.run([probe], capture_output=True, text=True, timeout=900)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertRegex(run.stdout, r"^\d+ cases\n$")

    def program(self):
        """Encode a file through both routes, and append it to a used buffer."""
        return self.build("""
import builder
import json
fn main() {
    doc = readFile(arg(1))?
    whole = json.quote(doc)
    out = byteVector()
    builder.append(mut out, "<")
    json.appendString(mut out, doc)
    builder.append(mut out, ">")
    grown = builder.finish(out)?
    clear(mut out)
    json.appendString(mut out, doc)
    if builder.finish(out)? != whole || grown != "<" + whole + ">" { fail("different encodings") }
    print(whole)
}
""")

    def check(self, exe, text):
        path = self.base / "input"
        path.write_bytes(text.encode())
        run = subprocess.run([exe, path], capture_output=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, quote(text).encode() + b"\n", repr(text[:80]))
        self.assertEqual(json.loads(run.stdout), text)

    def test_programs(self):
        exe = self.program()
        # Each code unit that a Vela string can hold, alone and in place.
        every = "".join(map(chr, range(1, 0x180)))
        for text in ["", '"', "\\", "\n", every, every * 40, "é京🌊\U0010ffff" * 30,
                     '"' * 5000, "\x1f" * 5000, "x" * 1_200_000, ('{"k":"v\\n"}\n' * 90_000)]:
            self.check(exe, text)
        rng = random.Random(8)
        alphabet = 'abcdefghijklmnop "\\\n\t\x01\x1f\x7fé☁🌊'
        for n in [*range(0, 101, 3), 255, 256, 257, 4095, 4096, 4097]:
            self.check(exe, "".join(rng.choices(alphabet, k=n)))

    def test_ordinary_bodies(self):
        # Kernels attach only to the standard module. A copy of the same
        # functions in a project runs the bodies that other targets use.
        source = (HERE.parent / "src/json.vel").read_text() + (HERE.parent / "src/portable.vel").read_text()
        names = ["appendString", "portableQuoteSize", "portableEncode", "portableQuote",
                 "portableAppendByte", "portableAppendRun"]
        bodies = [re.search(r"(?ms)^fn " + name + r"\(.*?^}\n", source)[0] for name in names]
        (self.base / "plain.vel").write_text("import scan\n" + "\n".join(bodies))
        exe = self.build("""
import builder
import plain
fn main() {
    doc = readFile(arg(1))?
    out = byteVector()
    plain.appendString(mut out, doc)
    whole = plain.portableQuote(doc)
    if builder.finish(out)? != whole { fail("different encodings") }
    print(whole)
}
""")
        every = "".join(map(chr, range(1, 0x180)))
        for text in ["", '"', "\\", "\n", every * 3, "é京🌊\U0010ffff" * 30, "\x1f" * 300]:
            self.check(exe, text)
        # Both wrong sizes stop the program instead of returning text.
        for size in (2, 4, 5, 60):
            exe = self.build(f"""
import plain
fn main() {{
    out = heap(64)
    print(plain.portableEncode("a", {size}, mut out))
}}
""")
            self.assertIn("invalid JSON text size", self.run_cmd(exe, status=1).stderr)

    def test_values(self):
        """Append each value of an array, and the array, to used buffers."""
        source = """
import builder
import json
fn main() {
    doc = readFile(arg(1))?
    out = byteVector()
    end = json.appendValue(mut out, doc, 0)
    if end == 0 || json.skip(doc, end) != doc.len {
        if end == 0 && out.len != 0 { fail("a failure changed the buffer") }
        print("invalid")
        return
    }
    print(builder.finish(out)?)
    i = json.skip(doc, 0)
    if doc[i] != '[' { return }
    each = byteVector()
    while json.skip(doc, i + 1) < doc.len && doc[json.skip(doc, i + 1)] != ']' {
        push(mut each, doc[i])
        i = json.skip(doc, json.appendValue(mut each, doc, i + 1))
    }
    if each.len == 0 { push(mut each, '[') }
    push(mut each, ']')
    if builder.finish(each)? != builder.finish(out)? { fail("values differ from the array") }
}
"""
        def strip(text):
            # Python keeps the order and repeated keys only at token level.
            return re.sub(r'("(?:[^"\\]|\\.)*")|[ \t\r\n]+', lambda m: m[1] or "", text)

        exe = self.build(source)
        path = self.base / "input"
        rng = random.Random(81)

        def value(depth):
            kind = rng.randrange(8 if depth else 5)
            if kind < 2:
                return "".join(rng.choices('ab "\\\n\t{}[]:,é🌊', k=rng.choice([0, 1, 5, 30, 200])))
            if kind == 2:
                return rng.choice([0, -1, 2**63, 1.5, -2.5e-9, 1e300])
            if kind < 5:
                return rng.choice([True, False, None])
            if kind == 5:
                return {str(value(0)): value(depth - 1) for _ in range(rng.randrange(6))}
            return [value(depth - 1) for _ in range(rng.randrange(9))]

        cases = ['[]', ' [ ] ', '{}', '"a b"', ' 1 ', '[ "\\\\" , " \\" " ]', '[1,\t2 ,\r\n3]',
                 "[" + " " * 300 + "1]", '["' + " " * 300 + '" ]', "[" * 128 + " " + "]" * 128,
                 '[ "' + "\\\\" * 200 + '" , " x " ]', '["a", 1.0, 1E5, 10000000000000000000000]']
        for i in range(150):
            doc = [value(3) for _ in range(rng.choice([1, 4, 40]))]
            cases.append(json.dumps(doc, indent=rng.choice([None, 0, 1, 2, 7]), ensure_ascii=i % 3 == 0))
        cases.append(json.dumps([value(3) for _ in range(9000)], indent=2))
        for text in cases:
            path.write_bytes(text.encode())
            out = self.run_cmd(exe, path).stdout
            self.assertEqual(out, strip(text) + "\n", repr(text[:200]))
            self.assertEqual(json.loads(out), json.loads(text))
        for text in ["", " ", "[", '["a]', "[1 2]", "[1,]", "{", '{"a" 1}', '"\x01"', "[1] 2", "01", "nul", "[" * 129 + "]" * 129]:
            path.write_bytes(text.encode())
            self.assertEqual(self.run_cmd(exe, path).stdout, "invalid\n", repr(text))

    def test_results_outlive_their_buffers(self):
        # The native encoder hands its own buffer over as text. Keep many
        # results across collections, then compare all of them.
        exe = self.build("""
import json
fn main() {
    source = readFile(arg(1))?
    kept = stringVector()
    for i in 0..300000 {
        size = (i * 7) % 90
        value = json.quote(slice(source, 0, size)?)
        if i % 500 == 0 { push(mut kept, value) }
    }
    n = 0
    for value in kept {
        size = (n * 3500) % 90
        if value != json.quote(slice(source, 0, size)?) { fail("changed") }
        n = n + 1
    }
    print(n)
}
""")
        path = self.base / "input"
        path.write_text('ab"c\\d\n' * 20)
        self.assertEqual(self.run_cmd(exe, path).stdout, "600\n")

    def test_private_encoder(self):
        source = self.base / "caller.vel"
        for call in ('out = heap(64)\n    print(json.portableEncode("a", 3, mut out))',
                     'print(json.bootstrapFields("{}", 0, true, false, mut dict()))'):
            source.write_text("import json\nfn main() {\n    " + call + "\n}\n")
            for command in ("check", "build"):
                run = subprocess.run([VELA, command, source], cwd=self.base, capture_output=True, text=True)
                self.assertNotEqual(run.returncode, 0)
                self.assertIn("private JSON implementation", run.stdout + run.stderr)
        source.write_text('import json\nfn main() { print(json.quote("a")) }\n')
        self.assertEqual(self.run_cmd(VELA, "run", source).stdout, '"a"\n')
        shown = ""
        for command in ("map", "brief"):
            for options in ([], ["--module", "json"], ["--json"], ["--module", "json", "--json"]):
                shown += self.run_cmd(VELA, command, source, *options).stdout
        self.assertIn("appendString", shown)
        self.assertNotIn("portableEncode", shown)
        self.assertNotIn("bootstrapFields", shown)


if __name__ == "__main__":
    unittest.main()
