"""Test the contextual TextMate patterns and snippet defaults against the examples."""
import json
from pathlib import Path
import re
import unittest

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parents[1] / "examples/providers"
PATTERNS = json.loads((HERE / "syntaxes/vela.tmLanguage.json").read_text())["patterns"]
SNIPPETS = json.loads((HERE / "snippets/vela.json").read_text())


class Providers(unittest.TestCase):
    def test_declarations(self):
        for keyword, path, groups in (
            ("service", "clock.vel", ("service",)),
            ("provide", "check.vel", ("provide", "clock", "=", "fixed")),
        ):
            with self.subTest(keyword=keyword):
                snippet = next(s for s in SNIPPETS.values() if s["prefix"] == keyword)
                line = re.sub(r"\$\{\d+(?::(\w+))?\}|\$0", r"\1", snippet["body"])
                self.assertIn(line, (EXAMPLE / path).read_text().splitlines())
                pattern = next(p["match"] for p in PATTERNS if f"({keyword})" in p.get("match", ""))
                self.assertEqual(re.match(pattern, line).groups(), groups)
                for other in (keyword + " = 1", "fn " + keyword + "() {}", keyword + ".run()"):
                    self.assertIsNone(re.match(pattern, other))

    def test_group(self):
        group = next(p for p in PATTERNS if p.get("name") == "meta.provide.vela")
        self.assertEqual(re.match(group["begin"], "provide {").group(1), "provide")
        self.assertIsNone(re.match(group["begin"], "provide = 2"))
        self.assertIsNotNone(re.match(group["end"], "}"))
        modules = next(p for p in group["patterns"] if p.get("name") == "entity.name.namespace.vela")
        self.assertEqual(re.findall(modules["match"], "clock = fixed, output = console"),
                         ["clock", "fixed", "output", "console"])


if __name__ == "__main__":
    unittest.main()
