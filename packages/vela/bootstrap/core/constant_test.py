"""Run typed constants through the raw Vela compiler and the project loader."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import BIN, EMULATE, ROOT


class Constants(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name).resolve()
        self.main = self.work / "main.vel"
        self.mid = self.work / "mid.vel"
        self.catalog = self.work / "catalog.vel"
        self.catalog.write_text("""enum Kind { Round, Square }
const chosen = Kind.Square
const count = Kind.len
const label = "Terceira 🌊"
const signed = i64(4)
const enabled = true
fn length() -> u64 { return label.len }
""")
        self.mid.write_text("""import catalog
const usual = catalog.Kind.Square
const copy = catalog.chosen
const count = catalog.count
const label = catalog.label
const signed = catalog.signed
const enabled = catalog.enabled
fn kind() -> catalog.Kind { return usual }
fn length() -> u64 { return catalog.length() }
""")
        self.main.write_text("""import mid
const selected = mid.copy
fn main() {
    print(u64(selected))
    print(mid.kind() == mid.usual)
    print(mid.count)
    print(u64(mid.signed))
    print(mid.enabled)
    print(mid.label)
    print(mid.length())
}
""")

    def invoke(self, *args, status=0):
        proc = subprocess.run(args, cwd=self.work, timeout=60, capture_output=True,
                              env=dict(os.environ, VELA_DRIVER="self-hosted", VELA_INCREMENTAL="0"))
        self.assertEqual(proc.returncode, status, proc.stdout[-800:] + proc.stderr)
        return proc.stdout

    def test_execution(self):
        expected = "1\ntrue\n2\n4\ntrue\nTerceira 🌊\n13\n".encode()
        self.assertEqual(self.invoke(ROOT / "vela", "run", self.main), expected)
        # Also exercise direct module lookups without the loader's flattening.
        runner = ["qemu-aarch64", "-L", "/"] if EMULATE else []
        listing = self.work / "program.s"
        listing.write_bytes(self.invoke(*runner, BIN / "vela-core", self.main, self.mid, self.catalog))
        kernel = self.work / "kernel.s"
        kernel.write_bytes(self.invoke("sh", ROOT / "packages/vela/bootstrap/core/runtime.sh"))
        program = self.work / "program"
        self.invoke(*runner, BIN / "vela-core-link", listing, "-o", program, "--kernel", kernel)
        program.chmod(0o700)
        self.assertEqual(self.invoke(*runner, program), expected)

    def test_checked_graph(self):
        report = json.loads(self.invoke(ROOT / "vela", "map", self.main, "--json"))
        symbols = {d["name"]: d for d in report["symbols"]}
        for key in ("mid.usual", "catalog.chosen", "mid.copy", "selected"):
            self.assertEqual(symbols[key]["type"], "catalog.Kind")
            self.assertEqual(symbols[key]["value"], "catalog.Kind.Square")
        self.assertEqual(symbols["mid.usual"]["types"], ["catalog.Kind"])
        self.assertEqual(symbols["selected"]["constants"], ["mid.copy"])
        self.assertEqual(symbols["mid.count"]["value"], "2")
        self.assertEqual(symbols["mid.signed"]["signature"], "const mid.signed = i64(4)")
        brief = json.loads(self.invoke(ROOT / "vela", "brief", self.main, "--symbol", "selected", "--json"))
        uses = [d["signature"] for d in brief["sections"][1]["declarations"]]
        self.assertIn("enum catalog.Kind { Round, Square }", uses)
        self.assertIn("const mid.copy = catalog.Kind.Square", uses)

    def test_invalid_constants(self):
        for source in (
            "const a = a",
            "const first = later\nconst later = 1",
            "import catalog\nconst a = catalog.Kind.Unknown",
            "import catalog\nconst a = -catalog.Kind.Round",
            "import catalog\nconst a = catalog.chosen\nfn f() -> u64 { return a }",
            "import catalog\nenum Kind { Round, Square }\nfn f() -> Kind { return catalog.chosen }",
            "import mid\nconst a = catalog.Kind.Square",
        ):
            with self.subTest(source=source):
                self.main.write_text(source + "\nfn main() {}\n")
                row = json.loads(self.invoke(ROOT / "vela", "check", self.main, "--json", status=1))
                self.assertFalse(row["ok"])

    def test_limit(self):
        # Bundled modules declare constants too, so leave programs room.
        names = [f"c{i}" for i in range(1024)]
        full = "".join(f"const {name} = {i * 3}\n" for i, name in enumerate(names))
        self.main.write_text(full + "fn main() { print(c0 + c127 + c128 + c1023) }\n")
        self.assertEqual(self.invoke(ROOT / "vela", "run", self.main), b"3834\n")
        for extra, message in (("const extra = 1\n", "too many constants"),
                               ("", "duplicate or colliding declaration c1")):
            source = full if extra else full.replace("const c900 ", "const c1 ")
            self.main.write_text(source + extra + "fn main() {}\n")
            row = json.loads(self.invoke(ROOT / "vela", "check", self.main, "--json", status=1))
            self.assertEqual(row["message"], message)


if __name__ == "__main__":
    unittest.main(verbosity=2)
