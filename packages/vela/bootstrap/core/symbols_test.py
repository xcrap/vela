"""Exercise the standalone declaration index without a reference compiler."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import BIN, EMULATE, ROOT


class Symbols(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.directory = Path(work.name)
        self.entry = self.directory / "main.vel"
        self.runner = ["qemu-aarch64", "-L", "/"] if EMULATE else []

    def report(self, name=None, limit=None, status=0):
        args = ["--map"] if name is None else ["--symbol", name]
        args.extend([ROOT, self.entry])
        if limit is not None:
            args.append(str(limit))
        p = subprocess.run([*self.runner, BIN / "vela-bundle", *args],
                           capture_output=True, timeout=60)
        self.assertEqual(p.returncode, status, p.stderr)
        data = json.loads(p.stdout)
        self.assertEqual(data["ok"], not status)
        if not status:
            self.assertEqual(data["subset"], "declarations-and-references")
        return data

    def test_graph(self):
        helper = self.directory / "packages" / "actions" / "actions.vel"
        helper.parent.mkdir(parents=True)
        helper.write_text("""// Public actions
const step = 1
struct Item { value: u64 }
fn descend(n: u64) -> u64 {
    if n == 0 { return 0 }
    return step + descend(n - step)
}
fn parcel(n: u64) -> Result<Item> { return success(Item(descend(n))) }
""")
        self.entry.write_text("""import actions
fn apply(n: u64, op: fn(u64) -> u64) -> u64 { return op(n) }
fn via(n: u64) -> u64 { return apply(n, actions // split name
    .descend) }
fn main() {
    print(via(7))
    print(via(8))
    print("actions.parcel(0)") // actions.parcel(0)
}
""")
        data = self.report()
        self.assertEqual(data, self.report())
        self.assertEqual(data["modules"], [
            {"name": "main", "file": str(self.entry), "imports": ["actions"]},
            {"name": "actions", "file": str(helper), "imports": []},
        ])
        symbols = {item["name"]: item for item in data["symbols"]}
        self.assertEqual(symbols["main"]["calls"], ["via"])
        self.assertEqual(symbols["main"]["builtins"], ["print"])
        self.assertEqual(symbols["apply"]["calls"], [])
        self.assertEqual(symbols["apply"]["builtins"], [])
        self.assertEqual(symbols["via"]["calls"], ["actions.descend", "apply"])
        self.assertEqual(symbols["actions.Item"]["fields"], [{"name": "value", "type": "u64"}])
        self.assertEqual(symbols["actions.Item"]["used_by"], ["actions.parcel"])
        self.assertEqual(symbols["actions.parcel"]["returns"], "Result<actions.Item>")
        desc = self.report("actions.descend", 120)
        self.assertEqual(desc["symbol"], symbols["actions.descend"])
        self.assertEqual(desc["symbol"]["line"], 4)
        self.assertEqual(desc["symbol"]["column"], 4)
        self.assertEqual(desc["symbol"]["constants"], ["actions.step"])
        self.assertEqual(desc["impact"], ["actions.parcel", "main", "via"])
        self.assertEqual(self.report("actions.step")["impact"],
                         ["actions.descend", "actions.parcel", "main", "via"])
        page = self.report(limit=0)
        self.assertEqual(page["modules"], [])
        self.assertEqual(page["symbols"], [])
        self.assertEqual(page["omitted"], [{"module": "main", "symbols": 3},
                                           {"module": "actions", "symbols": 4}])

    def test_bounded_relations(self):
        callers = [f"caller{i:03}" for i in range(402)]
        self.entry.write_text("fn leaf() {}\n" + "".join(f"fn {name}() {{ leaf() }}\n"
                                                         for name in reversed(callers)))
        page = self.report("leaf", 120)
        self.assertEqual(page["symbol"]["callers"], callers[:400])
        self.assertEqual(page["symbol"]["totals"], {"callers": 402})
        self.assertEqual(page["impact"], callers[:400])
        self.assertEqual(page["impact_total"], 402)
        self.assertEqual(self.report("leaf")["impact"], callers)

    def test_unknown_symbol(self):
        self.entry.write_text("fn main() {}\n")
        unknown = self.report('missing"\\\n', status=1)
        self.assertEqual(unknown["code"], "unknown_symbol")
        self.assertIn('missing"\\\n', unknown["message"])


if __name__ == "__main__":
    unittest.main()
