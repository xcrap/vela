"""Check the standard UTF-8 builder through the selected Vela driver."""
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from toolchain import ROOT


class Builder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "main.vel"

    def invoke(self, command, *args, status=0):
        proc = subprocess.run([ROOT / "vela", command, self.source, *args],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(proc.returncode, status, (proc.stdout, proc.stderr))
        return proc.stdout

    def test_growth_and_reuse(self):
        self.source.write_text("""import builder
fn main() {
    out = byteVector(1)
    builder.append(mut out, "")
    print(builder.finish(out)?)
    builder.append(mut out, "São ☀ ")
    builder.appendU64(mut out, 0)
    builder.appendI64(mut out, -42)
    saved = builder.finish(out)?
    print(out.len)
    builder.append(mut out, "!")
    print(builder.finish(out)?)
    clear(mut out)
    print(out.len)
    builder.appendI64(mut out, i64(0))
    print(builder.finish(out)?)
    print(saved)
}
""")
        self.assertEqual(self.invoke("run"), "\n13\nSão ☀ 0-42!\n0\n0\nSão ☀ 0-42\n")
        self.assertIn("@std/builder.vel", self.invoke("map", "--module", "builder", "--json"))

    def test_decimal_boundaries(self):
        self.source.write_text("""import builder
fn main() {
    out = byteVector(4096)
    base = 1
    for i in 0..20 {
        for j in 0..3 {
            n = base - 1 + j
            builder.appendU64(mut out, n)
            builder.append(mut out, " ")
            builder.appendI64(mut out, i64(n))
            builder.append(mut out, " ")
            builder.appendI64(mut out, i64(0 - n))
            builder.append(mut out, "\\n")
        }
        base = base * 10
    }
    builder.appendU64(mut out, ~0)
    builder.append(mut out, " ")
    builder.appendI64(mut out, i64(1 << 63))
    builder.append(mut out, " ")
    builder.appendI64(mut out, i64((1 << 63) - 1))
    print(builder.finish(out)?)
}
""")

        def signed(n):
            return (n + 2**63) % 2**64 - 2**63

        values = (10**i + delta for i in range(20) for delta in (-1, 0, 1))
        expected = "".join(f"{n} {signed(n)} {signed(-n)}\n" for n in values)
        expected += f"{2**64 - 1} {-2**63} {2**63 - 1}\n"
        self.assertEqual(self.invoke("run"), expected)

    def test_integers_at_width_changes(self):
        values = [0, 9, 10, 99, 100, 2**63 - 1, 2**63, 2**64 - 1]
        calls = "".join(f"""    builder.appendU64(mut out, {n})
    push(mut out, ' ')
    builder.appendI64(mut out, i64({n}))
    push(mut out, '\\n')
""" for n in values)
        # Start without storage, so that digits also arrive during growth.
        self.source.write_text("import builder\nfn main() {\n    out = byteVector()\n" + calls +
                               "    print(builder.finish(out)?)\n}\n")
        expected = "".join(f"{n} {n - 2**64 if n >= 2**63 else n}\n" for n in values)
        self.assertEqual(self.invoke("run"), expected + "\n")

    def test_integers_use_the_stack(self):
        # Every target starts from this listing. vc_local_number writes to a
        # slot of its caller, the other formatter allocates a string.
        self.source.write_text("""import builder
fn main() {
    out = byteVector()
    builder.appendI64(mut out, -12)
    print(builder.finish(out)?)
}
""")
        listing = self.invoke("asm")
        calls = set()
        for name in ("appendU64", "appendLong"):
            body = re.search(r"(?ms)^user_9600_builder_" + name + r":\n(.*?)^(?:user_\w+|vc_main):", listing)[1]
            calls.update(line.split()[1] for line in body.splitlines() if line.startswith("bl "))
        self.assertEqual(calls, {"user_9600_builder_appendLong", "vc_local_number", "vc_push_byte"})

    def test_invalid_bytes(self):
        self.source.write_text("""import builder
fn main() {
    out = byteVector()
    push(mut out, 0)
    nul = builder.finish(out)
    print(nul.ok)
    clear(mut out)
    push(mut out, 0xc3)
    incomplete = builder.finish(out)
    print(incomplete.ok)
    push(mut out, 0xa9)
    print(builder.finish(out)?)
}
""")
        self.assertEqual(self.invoke("run"), "false\nfalse\né\n")

    def test_append_needs_mut(self):
        self.source.write_text("""import builder
fn main() {
    out = byteVector()
    builder.append(out, "missing mut")
}
""")
        report = json.loads(self.invoke("check", "--json", status=1))
        self.assertEqual(report["code"], "borrow_mode")


if __name__ == "__main__":
    unittest.main()
