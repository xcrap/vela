"""Integration tests for the compiler index and stdio MCP interface."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
VELA = ROOT / "vela"
MODULE = """struct Point {
    x: u64
    y: u64
}

fn scale(n: u64) -> u64 { return n * 2 }
fn size(p: Point) -> u64 { return scale(p.x) + scale(p.y) }
"""
ENTRY = """import geometry

fn total(p: geometry.Point) -> u64 { return geometry.size(p) }
fn main() {
    // References in comments or strings must never count as calls.
    print("loopback()")
    print(total(geometry.Point(4, 9)))
}
fn loopback(n: u64) -> u64 {
    if n == 0 { return 1 }
    return loopback(n - 1)
}
"""


def request(number, method, params=None):
    value = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if number is not None:
        value["id"] = number
    return json.dumps(value)


def tool(number, name, **arguments):
    return request(number, "tools/call", {"name": name, "arguments": arguments})


class Agents(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="agent tests ", dir=ROOT / ".build")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "workspace"
        self.root.mkdir()
        (self.root / "geometry.vel").write_text(MODULE)
        (self.root / "main.vel").write_text(ENTRY)

    def cli(self, *args, success=True):
        result = subprocess.run([VELA, *args], cwd=self.root, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode == 0, success, result.stdout + result.stderr)
        return result.stdout

    def rpc(self, *messages):
        result = subprocess.run([VELA, "agent", "--root", self.root], cwd=ROOT, timeout=30,
                                input="\n".join(messages) + "\n", text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        return [json.loads(line) for line in result.stdout.splitlines()]

    def session(self, *messages, version="2025-11-25"):
        responses = self.rpc(request(1, "initialize", {"protocolVersion": version, "capabilities": {},
                                                       "clientInfo": {"name": "tests", "version": "1"}}),
                             request(None, "notifications/initialized"), *messages)
        init = responses.pop(0)
        self.assertEqual(init["result"]["protocolVersion"], version)
        self.assertIn("tools", init["result"]["capabilities"])
        self.assertEqual(len(responses), len(messages))
        return responses

    def value(self, reply, error=False):
        result = reply["result"]
        self.assertIs(result["isError"], error, result)
        value = result["structuredContent"]
        self.assertEqual(json.loads(result["content"][0]["text"]), value)
        return value

    def test_map_graph(self):
        first = self.cli("map", "main.vel", "--json")
        self.assertEqual(first, self.cli("map", "main.vel", "--json"))
        data = json.loads(first)
        self.assertTrue(data["ok"])
        self.assertEqual(data["modules"][0]["imports"], ["geometry"])
        symbols = {x["name"]: x for x in data["symbols"]}
        point = symbols["geometry.Point"]
        self.assertEqual([x["name"] for x in point["fields"]], ["x", "y"])
        self.assertEqual(point["used_by"], ["geometry.size", "total"])
        self.assertEqual(point["callers"], ["main"])
        self.assertEqual(symbols["main"]["calls"], ["geometry.Point", "total"])
        self.assertEqual(symbols["main"]["builtins"], ["print"])
        self.assertEqual(symbols["geometry.size"]["calls"], ["geometry.scale"])
        self.assertEqual(symbols["geometry.scale"]["callers"], ["geometry.size"])
        self.assertEqual(symbols["geometry.scale"]["line"], 6)
        self.assertEqual(symbols["total"]["types"], ["geometry.Point"])
        self.assertEqual(symbols["loopback"]["callers"], ["loopback"])
        self.assertIn("fn total(p: geometry.Point) -> u64", self.cli("map", "main.vel"))

    def test_embedded_module(self):
        (self.root / "source.vel").write_text('''import json
fn main() {
    doc = readFile(arg(1))?
    print(json.getString(doc, "name")?)
}
''')
        check, index = self.session(tool(2, "vela_check", file="source.vel"),
                                    tool(3, "vela_map", file="source.vel"))
        self.assertTrue(self.value(check)["ok"])
        data = self.value(index)
        self.assertEqual(data["modules"][1]["file"], "@std/json.vel")
        main = next(s for s in data["symbols"] if s["name"] == "main")
        self.assertEqual(main["calls"], ["json.getString"])
        self.assertIn("readFile", main["builtins"])

    def test_stdio_tools(self):
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        answers = self.session(
            request(2, "tools/list"),
            tool(3, "vela_check", file="main.vel"),
            tool(4, "vela_map", file="main.vel"),
            tool(5, "vela_symbol", file="main.vel", symbol="geometry.scale"),
            tool(6, "vela_symbol", file="main.vel", symbol="geometry.Point"),
            tool(7, "vela_symbol", file="main.vel", symbol="loopback"),
            tool(8, "vela_symbol", file="main.vel", symbol="geometry.siz"),
        )
        self.assertEqual([x["id"] for x in answers], list(range(2, 9)))
        tools = answers[0]["result"]["tools"]
        self.assertEqual({t["name"] for t in tools}, {"vela_check", "vela_map", "vela_symbol"})
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in tools))
        self.assertTrue(self.value(answers[1])["ok"])
        self.assertEqual(self.value(answers[2])["modules"][1]["file"], "geometry.vel")
        self.assertEqual(self.value(answers[3])["impact"], ["geometry.size", "main", "total"])
        self.assertEqual(self.value(answers[4])["impact"], ["geometry.size", "main", "total"])
        self.assertEqual(self.value(answers[5])["impact"], [])
        self.assertIn("geometry.size", self.value(answers[6], True)["suggestions"])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir()})

    def test_diagnostic_at_import(self):
        source = MODULE.replace("return n * 2", "return false")
        (self.root / "geometry.vel").write_text(source)
        expected = json.loads(self.cli("map", "main.vel", "--json", success=False))
        self.assertEqual(expected["code"], "type_mismatch")
        response = self.session(tool(2, "vela_check", file="main.vel"))[0]
        issue = self.value(response, True)
        self.assertEqual(issue["file"], "geometry.vel")
        self.assertEqual(issue["line"], 6)
        self.assertIn("hint", issue)

    def test_root_boundary_and_limits(self):
        outside = self.root.parent / "other.vel"
        outside.write_text("fn other() {}")
        (self.root / "link.vel").symlink_to(outside)
        (self.root / "bad.vel").write_text("import link\nfn main() {}")
        (self.root / "huge.vel").write_text(" " * (1024 * 1024 + 1))
        names = ["../other.vel", str(outside), "link.vel", "huge.vel", "wrong.txt", "missing.vel", "bad.vel"]
        results = self.session(*(tool(i + 2, "vela_check", file=s) for i, s in enumerate(names)))
        for result in results:
            self.assertFalse(self.value(result, True)["ok"])

    def test_protocol_errors_and_recovery(self):
        errors = self.rpc("garbage", request(5, "tools/list"), " " * 65537, request("still-alive", "ping"))
        self.assertEqual([x["error"]["code"] for x in errors[:-1]], [-32700, -32002, -32600])
        self.assertEqual(errors[-1]["id"], "still-alive")
        replies = self.session(request(2, "missing"), tool(3, "vela_run", file="main.vel"),
                               tool(4, "vela_check", file="main.vel", extra=True),
                               tool(5, "vela_check", file="main.vel"), version="2025-03-26")
        self.assertEqual([x["error"]["code"] for x in replies[:-1]], [-32601, -32602, -32602])
        self.assertTrue(json.loads(replies[-1]["result"]["content"][0]["text"])["ok"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
