"""Apple Silicon key comparison against a scalar reference and Python."""
import json
from pathlib import Path
import platform
import random
import re
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase

KERNELS = ROOT / "packages/vela-json/src/arm64/key.s"
APPLE = sys.platform == "darwin" and platform.machine() == "arm64"


class KeyKernels(NativeCase):
    @unittest.skipUnless(APPLE, "Apple Silicon kernels")
    def test_kernel_against_scalar_reference(self):
        source = KERNELS.read_text()
        for name, label in re.findall(r"(?m)^// hook user_9600_json_(\w+) (\.\w+)$", source):
            source += f"\n.globl _k_{name}\n_k_{name}:\n    b {label}\n{label}_body:\n    b _body_{name}\n"
        listing = self.base / "key.s"
        listing.write_text(source)
        program = self.base / "kernels"
        self.run_cmd("clang", "-O2", "-Wall", "-Werror", Path(__file__).with_suffix(".c"), listing, "-o", program)
        code = self.run_cmd("objdump", "-d", "--no-show-raw-insn", program).stdout
        code = code[code.index("<.Njson_keyMatches>"):code.index("<_k_")]
        # Registers that belong to the caller, including the platform's x18.
        for register in (r"[xw](1[89]|2\d|30)", r"[vqdshb]([89]|1[0-5])", "sp"):
            self.assertIsNone(re.search(rf"\b{register}\b", code), register)
        p = subprocess.run([program], capture_output=True, text=True, timeout=120)
        self.assertEqual((p.returncode, p.stdout), (0, "ok\n"), p.stderr)

    def test_lookup_by_escaped_and_plain_keys(self):
        exe = self.build("""
import json
fn main() {
    found = json.raw(arg(1), arg(2))
    if found.ok { print(found.value) } else { print("missing") }
}
""")
        rng = random.Random(8)
        alphabet = ["a", "b", "é", "京", "🌊", '"', "\\", "/", "\n"]
        for n in [*range(20), 31, 32, 33, 64, 100]:
            names = {"".join(rng.choice(alphabet[:2 + 7 * (k % 2)]) for _ in range(n)) for k in range(4)}
            fields = {name: k for k, name in enumerate(sorted(names) + ["x" * (n + 1), "x" * (n + 7)])}
            for ascii_only in (True, False):
                doc = json.dumps(fields, ensure_ascii=ascii_only)
                for name in [*names, "x" * (n + 2), "x" * (n + 7)]:
                    want = str(fields.get(name, "missing"))
                    self.assertEqual(self.run_cmd(exe, doc, name).stdout.strip(), want, (doc, name))


if __name__ == "__main__":
    unittest.main(verbosity=2)
