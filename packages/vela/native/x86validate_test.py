"""Validate container prefixes at every byte and depth boundary."""
from pathlib import Path
import platform
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase, VELA

SOURCE = """
import json

fn main() {
    doc = readFile(arg(1))?
    if arg(2) == "exact" {
        print(json.portableScan(doc, 0, 0))
        return
    }
    for i in 0..doc.len + 1 {
        if doc.len > i && (doc[i] == '[' || doc[i] == '{') {
            print(json.portableScan(doc, i, 0))
            print(json.portableScan(doc, i, 126))
            print(json.portableScan(doc, i, 127))
            print(json.portableScan(doc, i, 128))
        }
    }
    print(json.portableScan(doc, ~0, 0))
    print(json.portableScan(doc, 0, ~0))
}
"""


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class ContainerScan(NativeCase):
    def test_prefixes(self):
        src = self.base / "scan.vel"
        src.write_text(SOURCE)
        asm = self.run_cmd(VELA, "asm", src, "--self-hosted").stdout
        kernel = self.base / "kernel.s"
        kernel.write_text(self.run_cmd("sh", ROOT / "packages/vela/bootstrap/core/runtime.sh").stdout)
        programs = []
        for name in ("portable", "native", "exact"):
            listing = self.base / "scan.s"
            label = "user_9600_json_portableScan:"
            self.assertIn(label, asm)
            source = asm
            if name == "portable":
                source = asm.replace("user_9600_json_", "user_9600_slow_")
            if name == "exact":
                source = asm.replace(label, label + "\nb vc_trap")
            listing.write_text(source)
            exe = self.base / name
            self.run_cmd(ROOT / ".build/x86_64/vela-core-link", listing, "-o", exe, "--kernel", kernel)
            exe.chmod(0o700)
            programs.append(exe)
        # No fallback is allowed for indentation blocks or short escapes.
        path = self.base / "doc"
        exact = programs.pop()
        for width in (0, 1, 15, 16, 17, 31, 32, 63, 64, 4096):
            doc = '{"x": [\n' + " " * width + r'{"k":[-1.20E+03,true,null,false, "\n\t\r\f\b\/\\\""]}]}'
            path.write_text(doc + "trailing")
            self.assertEqual(self.run_cmd(exact, path, "exact").stdout, f"{len(doc)}\n")
        path.write_text("[" * 128 + "]" * 128)
        self.assertEqual(self.run_cmd(exact, path, "exact").stdout, "256\n")
        rng = random.Random(160)
        cases = ["[" * n + "true" + "]" * n for n in (1, 2, 127, 128, 129)]
        cases += ['{"a" : [1, 2, null], "a": {}}', '["é⌚", false, {}, [], -0.75e+03]']
        for val in ("01", "-", "..", "00", "1.e1", "1.2e", ".3", "-0.12E-3", "1E+4", "1e+",
                    "false", "true", "null", "nul", "nult", "falsee", "flase", "[,]", "{]", "", "1,"):
            cases += ["[" + val + "]", '{"x":' + val + "}"]
        for n in range(1, 128):
            c = chr(n)
            cases.extend(['[' + c + '1]', '[1' + c + ']', '["a' + c + 'b"]', '["a\\' + c + 'b"]'])
        for n in range(65):
            cases.append('{"' + "è" * n + '":["' + "z" * n + r'\\\"","\uD834\uDD1E","\n"]}')
        sample = ' { "id": 12, "a": [true, false, 1.0, null, {}, ["nested"]] }'
        for _ in range(700):
            n = rng.randrange(len(sample))
            cases.append(sample[:n] + chr(rng.randrange(1, 128)) + sample[n+1:])
        tail = '["abcdefghijklmno",true,false,null,1.3e-45,{"b":[-42]}]'
        cases.extend(tail[:n] for n in range(len(tail) + 1))
        for text in ("|".join(cases), tail, "[]", "{}", '["', '[false', '["abc\\', "[1.2e-"):
            path.write_text(text)
            slow, fast = [self.run_cmd(program, path, "compare").stdout for program in programs]
            self.assertEqual(fast, slow)


if __name__ == "__main__":
    unittest.main()
