"""Ground each remark in both checked alternatives and actual optimizer output."""
import json
import os
from pathlib import Path
import platform
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[4]
VELA = ROOT / "vela"
AFFINE = """fn step(n: u64) -> u64 {
    x = 7
    scale = 0x5851f42d4c957f2d
    for i in 0..n { x = x * scale + 11 }
    return x
}
"""
DIVIDE = """fn reduce(n: u64) -> u64 {
    total = 31
    divisor = 23
    for i in 0..n { total = (total * 13 + i) % divisor }
    return total
}
"""
WALK = """fn fold(data: u64[]) -> u64 {
    result = 5
    for i in 0..data.len { result = result * 31 ^ data[i] }
    return result
}
"""


class Explain(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory()
        self.addCleanup(project.cleanup)
        self.work = Path(project.name)
        self.entry = self.work / "main.vel"

    def invoke(self, *args, status=0, driver="self-hosted"):
        proc = subprocess.run([VELA, *args], cwd=self.work, capture_output=True,
                              env=dict(os.environ, VELA_DRIVER=driver), timeout=120)
        self.assertEqual(proc.returncode, status, proc.stdout + proc.stderr)
        return proc.stdout

    def report(self, source):
        self.entry.write_bytes(source.encode())
        report = json.loads(self.invoke("explain", self.entry.name, "--json"))
        self.assertEqual(set(report), {"file", "static", "ok", "notice", "remarks", "omitted"})
        self.assertTrue(report["ok"] and report["static"])
        self.assertIn("not a profile", report["notice"])
        self.assertEqual(report["file"], self.entry.name)
        self.assertEqual(self.entry.read_bytes(), source.encode())
        return report

    def test_exact_edits_and_rechecks(self):
        calls = """fn main() {
    for n in 0..131 {
        data = array(n)
        for i in 0..n { data[i] = i * 31 }
        print(step(n) + reduce(n) + fold(data))
    }
}
"""
        source = AFFINE + DIVIDE + WALK + calls
        rows = self.report(source)["remarks"]
        self.assertEqual([(r["code"], r["function"], r["loop_depth"]) for r in rows], [
            ("constant_variable", "step", 2), ("constant_variable", "reduce", 2),
            ("bounds_check", "fold", 2)])
        self.assertTrue(all(r["same_results"] for r in rows))
        for row, token in zip(rows, ["for", "divisor", "i]"]):
            line = source.splitlines()[row["line"]-1]
            self.assertTrue(line[row["column"]-1:].startswith(token))
        item = rows[2]["suggestion"].split("for ")[1].split()[0]
        changed = (source.replace("* scale", "* 0x5851f42d4c957f2d")
                   .replace("% divisor", "% 23").replace("for i in 0..data.len", f"for {item} in data")
                   .replace("^ data[i]", f"^ {item}"))
        first = self.invoke("run", self.entry.name)
        self.assertEqual(len(first.splitlines()), 131)
        self.assertEqual(self.report(changed)["remarks"], [])
        self.assertEqual(self.invoke("run", self.entry.name), first)

    def test_no_claim_when_the_same_check_remains(self):
        # Byte walks still call vc_byte_at on both paths. A source-only
        # suggestion would incorrectly promise to remove that check.
        for source in (WALK.replace("u64[]", "u8[]"),
                       WALK.replace("data[i]", "data[i] + i"),
                       WALK.replace("result * 31 ^", "result +"),
                       AFFINE.replace("return x", "scale = 3\n    return x"),
                       DIVIDE.replace("23", "0"),
                       AFFINE.replace("x * scale + 11", "x * scale ^ 11"),
                       AFFINE + 'fn main() { print("step(1000)") }\n'):
            with self.subTest(source=source):
                self.assertEqual(self.report(source)["remarks"], [])

    def test_no_execution_or_source_writes(self):
        source = AFFINE + 'fn main() {\n    writeFile("executed", text(step(1)))?\n}\n'
        self.assertEqual(len(self.report(source)["remarks"]), 1)
        self.assertEqual(list(self.work.iterdir()), [self.entry])

    def test_conditional_branch_is_not_a_loop(self):
        source = AFFINE + "fn main() {\n    n = 1\n    if n < 100 { print(step(n)) }\n}\n"
        row, = self.report(source)["remarks"]
        self.assertEqual(row["loop_depth"], 1)

    def test_library_order_cap_and_crlf(self):
        functions = [AFFINE.replace("step", f"step{i}") for i in range(15)]
        source = ("// 🏝️\n" + "".join(functions)).replace("\n", "\r\n")
        report = self.report(source)
        self.assertEqual(report["omitted"], 3)
        self.assertEqual([r["function"] for r in report["remarks"]], [f"step{i}" for i in range(12)])
        self.assertEqual(report["remarks"][0]["line"], 5)
        self.assertIn("3 more", self.invoke("explain", self.entry.name).decode())

    def test_terminal_and_json_paths(self):
        self.entry = self.work / "café 🌊\x1b[2J\u202emore.vel"
        self.report(AFFINE)
        text = self.invoke("explain", self.entry.name).decode()
        self.assertIn("café 🌊", text)
        self.assertNotIn("\x1b", text)
        self.assertNotIn("\u202e", text)
        self.assertEqual(len(text.splitlines()), 3)
        self.report("fn main() {}\n")
        self.assertIn("No remarks for", self.invoke("explain", self.entry.name).decode())

    def test_rejection_matches_check(self):
        self.entry.write_text("fn main() { print(missing) }\n")
        for driver in ("self-hosted", "reference"):
            error = self.invoke("explain", self.entry.name, "--json", status=1, driver=driver)
            self.assertEqual(error, self.invoke("check", self.entry.name, "--json", status=1, driver=driver))

    @unittest.skipUnless(platform.system() == "Linux", "Linux optimizer listing")
    def test_equal_optimized_listings_suppress_candidates(self):
        # Compare exactly the same listing twice. Even a source eligible
        # for the affine transformation cannot earn a remark that way.
        self.assertEqual(len(self.report(AFFINE)["remarks"]), 1)
        bin_dir = ROOT / ".build"
        if platform.machine() == "x86_64" and os.getenv("VELA_REFERENCE_ARM64") != "1":
            bin_dir = bin_dir / "x86_64"
        runner = ["qemu-aarch64", "-L", "/"] if platform.machine() == "x86_64" and bin_dir.name != "x86_64" else []

        def tool(name, *args):
            return subprocess.check_output([*runner, bin_dir / name, *args], cwd=self.work, timeout=60)

        (self.work / "program.vel").write_bytes(tool("vela-bundle", "--inspect-json", ROOT, self.entry))
        (self.work / "program.s").write_bytes(tool("vela-core", "--check", "program.vel"))
        (self.work / "listing.s").write_bytes(tool("vela-optimize", "program.s"))
        actual = tool("vela-explain", "--json", self.entry, "program.vel", "listing.s", "listing.s", self.entry.name)
        self.assertEqual(json.loads(actual)["remarks"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
