"""Public driver checks for compile-time service selection."""
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import ROOT


class Injection(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.work = Path(work.name)
        self.write("clock", "service fn now() -> u64 // clock.now()\n")
        self.write("fixed", "fn now() -> u64 { return 73 }\n")
        self.write("consumer", "import clock\nfn time() -> u64 { return clock.now() }\n")
        self.head = "import consumer\nimport clock\nimport fixed\n"
        self.main = "fn main() { print(consumer.time()) }\n"

    def write(self, name, source):
        (self.work / (name + ".vel")).write_bytes(source.encode())

    def invoke(self, command, name="main", *args, status=0):
        proc = subprocess.run([ROOT / "vela", command, self.work / (name + ".vel"), *args],
                              cwd=ROOT, timeout=90, capture_output=True, text=True)
        self.assertEqual(proc.returncode, status, (proc.stdout, proc.stderr))
        return proc.stdout

    def reject(self, code, name, line, column):
        result = json.loads(self.invoke("check", "main", "--json", status=1))
        self.assertFalse(result["ok"])
        self.assertEqual((result["code"], Path(result["file"]).name, result["line"], result["column"]),
                         (code, name + ".vel", line, column), result)
        self.assertIn(result["message"], result["diagnostics"][0]["message"])

    def test_select_once_and_emit_a_direct_call(self):
        self.write("main", self.head + "provide clock = fixed\n" + self.main)
        self.write("later", "fn now() -> u64 { return 87 }\n")
        self.write("second", self.head.replace("fixed", "later") + "provide clock = later\n" + self.main)
        self.assertEqual(self.invoke("run"), "73\n")
        self.assertEqual(self.invoke("run", "second"), "87\n")
        self.assertEqual(self.invoke("run"), "73\n")
        asm = self.invoke("asm")
        self.assertIn("bl user_9600_fixed_now", asm)
        self.assertNotIn("clock_now", asm)
        self.assertNotIn("later_now", asm)
        data = json.loads(self.invoke("map", "main", "--json"))
        symbols = {row["name"]: row for row in data["symbols"]}
        self.assertEqual(symbols["consumer.time"]["calls"], ["clock.now"])
        self.assertEqual(symbols["clock.now"]["calls"], ["fixed.now"])
        self.assertEqual(symbols["fixed.now"]["callers"], ["clock.now"])
        self.assertIn("service fn clock.now() -> u64", self.invoke("brief"))

    def test_multiple_services_callbacks_and_trivia(self):
        self.write("sink", "service fn send(value: u64)\n")
        self.write("console", "fn send(n: u64) { print(n) }\n")
        self.write("main", self.head + """import sink
import console
provide {
    clock = fixed, // service fn invalid()
    sink = console,
}
fn call(get: fn() -> u64) -> u64 { return get() }
fn main() {
    service = call(clock // keep this comment
                     . now)
    provide = service + 1
    sink.send(provide)
    print("provide clock = missing")
}
""")
        self.assertEqual(self.invoke("run"), "74\nprovide clock = missing\n")

    def test_mutation_and_named_types(self):
        self.write("records", "struct Item { key: u64 }\n")
        self.write("clock", """import records
service fn put(mut data: u64[], item: records.Item)
service fn now() -> u64
""")
        self.write("fixed", """import records
fn now() -> u64 { return 42 }
fn put(mut a: u64[], v: records . Item) { a[0] = v.key }
""")
        self.write("main", self.head + """import records
provide clock = fixed
fn main() {
    data = array(1)
    clock.put(mut data, records.Item(consumer.time()))
    print(data[0])
}
""")
        self.assertEqual(self.invoke("run"), "42\n")
        for name in ("clock", "consumer", "main"):
            self.assertTrue(json.loads(self.invoke("check", name, "--json"))["ok"])
        # A same-spelling record from another module has a different identity.
        self.write("fixed", """struct Item { key: u64 }
fn now() -> u64 { return 42 }
fn put(mut a: u64[], v: Item) { a[0] = v.key }
""")
        self.reject("provider_type", "fixed", 3, 4)

    def test_contract_ownership_at_call_site(self):
        self.write("clock", "service fn put(mut data: u64[])\n")
        self.write("fixed", "fn put(mut a: u64[]) { a[0] = 4 }\n")
        self.write("consumer", "import clock\nfn store(a: u64[]) { clock.put(a) }\n")
        self.write("main", self.head + "provide clock = fixed\nfn main() {}\n")
        self.reject("borrow_mode", "consumer", 2, 32)

    def test_missing_duplicate_and_invalid_providers(self):
        for binding, code, line in (
            ("provide clock = absent", "provider_import", 4),
            ("provide clock = clock", "provider_cycle", 4),
            ("provide clock = fixed\nprovide clock = fixed", "duplicate_provider", 5),
            ("provide consumer = fixed", "not_service", 4),
        ):
            with self.subTest(binding=binding):
                self.write("main", self.head + binding + "\n" + self.main)
                self.reject(code, "main", line, 9)
        self.write("main", self.head + self.main)
        self.reject("missing_provider", "clock", 1, 12)
        self.invoke("build", "main", "-o", self.work / "exe", status=1)
        self.assertFalse((self.work / "exe").exists())
        self.write("main", self.head + "provide { clock = fixed\n" + self.main)
        self.reject("provider_syntax", "main", 4, 1)
        self.write("main", self.head + self.main)
        self.write("consumer", "import clock\nprovide clock = fixed\n")
        self.reject("provider_scope", "consumer", 2, 1)

    def test_reject_malformed_contract_even_when_unused(self):
        self.write("main", self.head + "provide clock = fixed\nfn main() {}\n")
        for declaration, code, column in (
            ("service fn now() -> u64 { return 73 }", "service_syntax", 25),
            ("service fn now() - > u64", "service_syntax", 18),
            ("service fn now(a: u64, a: u64)", "service_parameter", 24),
            ("service fn", "service_syntax", 1),
        ):
            with self.subTest(declaration=declaration):
                self.write("clock", declaration + "\n")
                self.reject(code, "clock", 1, column)

    def test_unused_requirements_and_bad_signatures(self):
        self.write("main", self.head + "provide clock = fixed\n" + self.main)
        self.write("clock", "service fn now() -> u64\nservice fn reset(mut data: u8[])\n")
        self.reject("missing_service_function", "main", 4, 9)
        for signature in ("data: u8[]", "mut data: u64[]", "", "mut data: u8[], y: bool"):
            with self.subTest(signature=signature):
                self.write("fixed", "fn now() -> u64 { return 1 }\r\nfn reset(" + signature + ") {}\n")
                self.reject("provider_type", "fixed", 2, 4)
        self.write("clock", "service fn now() -> u64\n")
        self.write("fixed", "fn now() -> bool { return true }\n")
        self.reject("provider_type", "fixed", 1, 4)


if __name__ == "__main__":
    unittest.main()
