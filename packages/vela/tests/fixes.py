"""An exact fix has one possible meaning, changes nothing else and is written
completely or not at all."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from diagnostics import VELA, apply

BUFFERS = "fn put(mut b: u8[]) { b[0] = 1 }\nfn sum(b: u8[]) -> u64 { return b[0] }\n"
TONE = "enum Tone { Low, High }\n"
LOAD = 'fn load(n: u64) -> Result<string> {\n  if n == 0 { return failure("none") }\n  return success("text")\n}\n'


def main(body, before=""):
    return f"{before}fn main() {{\n  {body}\n}}\n"


# One program for each kind of exact fix, before and after it.
KINDS = {
    "let": (main("let n = 1\n  print(n)"), main("n = 1\n  print(n)")),
    "annotated let": (main("let n: u64 = 1 + 2\n  print(n)"), main("n = 1 + 2\n  print(n)")),
    "annotation": (main('s: string = "a"\n  print(s)'), main('s = "a"\n  print(s)')),
    "scientific let": (main("let n: f64 = 1e-1\n  print(n)"), main("n = 1e-1\n  print(n)")),
    "hex let": (main("let n: u64 = 0XFE_ED\n  print(n)"), main("n = 0XFE_ED\n  print(n)")),
    "typed": (main("f64 x = 1.5\n  print(x)"), main("x = 1.5\n  print(x)")),
    "walrus": (main("n := 1\n  print(n)"), main("n = 1\n  print(n)")),
    "last semicolon": (main("n = 1; // é\n  print(n)"), main("n = 1 // é\n  print(n)")),
    "middle semicolon": (main("n = 1; print(n)"), main("n = 1\n  print(n)")),
    "hash comment": (main("# a; b's é\n  print(1)"), main("// a; b's é\n  print(1)")),
    "block comment": (main("/* a; b's é // c */\n  print(1)"), main("// a; b's é // c\n  print(1)")),
    "comment after code": (main("print(1) /* é */"), main("print(1) // é")),
    "compound": (main("n = 1\n  n += 2 // é\n  print(n)"), main("n = 1\n  n = n + 2 // é\n  print(n)")),
    "compound group": (main("n = 9\n  n -= 1 + 2\n  print(n)"), main("n = 9\n  n = n - (1 + 2)\n  print(n)")),
    "step": (main("n = 1\n  n++\n  print(n)"), main("n = 1\n  n = n + 1\n  print(n)")),
    "step down": (main("n = 1\n  n--\n  print(n)"), main("n = 1\n  n = n - 1\n  print(n)")),
    "println": (main('println!("é")'), main('print("é")')),
    "println value": (main('println!("{}", 4)'), main("print(4)")),
    "println empty": (main("println!()"), main('print("")')),
    "panic": (main('panic!("é")'), main('fail("é")')),
    "elif": (main("n = 1\n  if n == 1 { print(1) } elif n == 2 { print(2) }"),
             main("n = 1\n  if n == 1 { print(1) } else if n == 2 { print(2) }")),
    "loop": (main("loop { print(1) }"), main("while true { print(1) }")),
    "closed range": (main("for i in 0..=3 { print(i) }"), main("for i in 0..3 + 1 { print(i) }")),
    "closed range near max": (main("for i in 0xFFFF_FFFF_FFFF_FFFE..=0xFFFF_FFFF_FFFF_FFFE { print(i) }"),
                              main("for i in 0xFFFF_FFFF_FFFF_FFFE..0xFFFF_FFFF_FFFF_FFFE + 1 { print(i) }")),
    "closed byte range": (main("for i in 0..=('A') { print(i) }"), main("for i in 0..('A') + 1 { print(i) }")),
    "range call": (main("for i in range(1, 3) { print(i) }"), main("for i in 1..3 { print(i) }")),
    "equals": (main("n = 1\n  if n = 1 { print(n) }"), main("n = 1\n  if n == 1 { print(n) }")),
    "and": (main("a = true\n  if a and a { print(1) }"), main("a = true\n  if a && a { print(1) }")),
    "not": (main("a = true\n  if not a { print(1) }"), main("a = true\n  if !a { print(1) }")),
    "lend": (main("b = heap(1)\n  print(sum(&b))", BUFFERS), main("b = heap(1)\n  print(sum(b))", BUFFERS)),
    "lend mut": (main("b = heap(1)\n  put(&mut b)", BUFFERS), main("b = heap(1)\n  put(mut b)", BUFFERS)),
    "String.from": (main('print(String::from("é"))'), main('print("é")')),
    "single quotes": (main("print('text é')"), main('print("text é")')),
    "shared parameter": ("fn a(b: &u8[]) -> u64 { return b[0] }\n" + main("b = heap(1)\n  print(a(b))"),
                         "fn a(b: u8[]) -> u64 { return b[0] }\n" + main("b = heap(1)\n  print(a(b))")),
    "mutable parameter": ("fn a(b: &mut u8[]) { b[0] = 1 }\n" + main("b = heap(1)\n  a(mut b)"),
                          "fn a(mut b: u8[]) { b[0] = 1 }\n" + main("b = heap(1)\n  a(mut b)")),
    "array type": ("fn a(b: [u8]) -> u64 { return b[0] }\n" + main("b = heap(1)\n  print(a(b))"),
                   "fn a(b: u8[]) -> u64 { return b[0] }\n" + main("b = heap(1)\n  print(a(b))")),
    "return type": ("fn a(): u64 { return 1 }\n" + main("print(a())"), "fn a() -> u64 { return 1 }\n" + main("print(a())")),
    "scientific const": ("const a: f64 = 1_0E+2\n" + main("print(a)"), "const a = 1_0E+2\n" + main("print(a)")),
    "typed const": ("const a: u64 = 1\n" + main("print(a)"), "const a = 1\n" + main("print(a)")),
    "top-level let": ("let a = 1\n" + main("print(a)"), "const a = 1\n" + main("print(a)")),
    "pub": ("pub fn a() { print(1) }\n" + main("a()"), "fn a() { print(1) }\n" + main("a()")),
    "def": ("def a() { print(1) }\n" + main("a()"), "fn a() { print(1) }\n" + main("a()")),
    "keyword": ("strcut P { a: u64 }\n" + main("print(P(1).a)").replace("print(P(1).a)", "p = P(1)\n  print(p.a)"),
                "struct P { a: u64 }\n" + main("p = P(1)\n  print(p.a)")),
    "return": ("fn a() -> u64 {\n  retrun 1\n}\n" + main("print(a())"), "fn a() -> u64 {\n  return 1\n}\n" + main("print(a())")),
    "repeated import": ("import json\nimport json\n" + main("print(1)"), "import json\n" + main("print(1)")),
    "missing import": ("import scan\n" + main('print(json.getString("{}", "a")?)'),
                       "import scan\nimport json\n" + main('print(json.getString("{}", "a")?)')),
    "first import": (main('print(json.getString("{}", "a")?)'), "import json\n\n" + main('print(json.getString("{}", "a")?)')),
    "arrow arm": (main("t = Tone.Low\n  match t {\n    Low => { print(1) }\n    High => print(2)\n  }", TONE),
                  main("t = Tone.Low\n  match t {\n    Low { print(1) }\n    High { print(2) }\n  }", TONE)),
    "arm comma": (main("t = Tone.Low\n  match t {\n    Low { print(1) },\n    High { print(2) }\n  }", TONE),
                  main("t = Tone.Low\n  match t {\n    Low { print(1) }\n    High { print(2) }\n  }", TONE)),
    "qualified arm": (main("t = Tone.Low\n  match t {\n    Tone.Low { print(1) }\n    High { print(2) }\n  }", TONE),
                      main("t = Tone.Low\n  match t {\n    Low { print(1) }\n    High { print(2) }\n  }", TONE)),
    "wildcard arm": (main("t = Tone.Low\n  match t {\n    Low { print(1) }\n    _ { print(2) }\n  }", TONE),
                     main("t = Tone.Low\n  match t {\n    Low { print(1) }\n    else { print(2) }\n  }", TONE)),
    "method": (main("v = vector()\n  v.push(3)\n  print(v.len)"), main("v = vector()\n  push(mut v, 3)\n  print(v.len)")),
    "len call": (main("v = vector()\n  print(v.len())"), main("v = vector()\n  print(v.len)")),
    "len function": (main("v = vector()\n  print(len(v))"), main("v = vector()\n  print(v.len)")),
    "length": (main("v = vector()\n  print(v.length)"), main("v = vector()\n  print(v.len)")),
    "print name": (main('println("é")'), main('print("é")')),
    "result names": ("fn a() -> Result<u64> { return Ok(1) }\n" + main("print(a()?)"),
                     "fn a() -> Result<u64> { return success(1) }\n" + main("print(a()?)")),
    "swapped letters": (main("counter = 1\n  print(conuter)"), main("counter = 1\n  print(counter)")),
    "doubled letter": (main("address = 1\n  print(adddress)"), main("address = 1\n  print(address)")),
    "letter case": (main("rowCount = 1\n  print(rowcount)"), main("rowCount = 1\n  print(rowCount)")),
    "function name": ("fn measure() -> u64 { return 1 }\n" + main("print(mesaure())"),
                      "fn measure() -> u64 { return 1 }\n" + main("print(measure())")),
    "field name": ("struct P { height: u64 }\n" + main("p = P(1)\n  print(p.hieght)"),
                   "struct P { height: u64 }\n" + main("p = P(1)\n  print(p.height)")),
    "type name": ("struct Record { a: u64 }\nfn a(r: Reocrd) -> u64 { return r.a }\n" + main("print(a(Record(1)))"),
                  "struct Record { a: u64 }\nfn a(r: Record) -> u64 { return r.a }\n" + main("print(a(Record(1)))")),
    "case name": ("enum Loan { None, Shared }\n" + main("a = Loan.Shraed\n  print(u64(a))"),
                  "enum Loan { None, Shared }\n" + main("a = Loan.Shared\n  print(u64(a))")),
    "foreign type": ("fn a(s: String) { print(s) }\n" + main('a("x")'), "fn a(s: string) { print(s) }\n" + main('a("x")')),
    "add mut": (main("b = heap(1)\n  put(b)", BUFFERS), main("b = heap(1)\n  put(mut b)", BUFFERS)),
    "remove mut": (main("b = heap(1)\n  print(sum(mut b))", BUFFERS), main("b = heap(1)\n  print(sum(b))", BUFFERS)),
    "signature mut": ("fn a(b: u8[]) { b[0] = 1 }\n" + main("b = heap(1)\n  a(mut b)"),
                      "fn a(mut b: u8[]) { b[0] = 1 }\n" + main("b = heap(1)\n  a(mut b)")),
    "move": (main("b = heap(1)\n  c = b\n  print(c[0])"), main("b = heap(1)\n  c = move b\n  print(c[0])")),
    "return move": ("fn a() -> u8[] {\n  b = heap(1)\n  return b\n}\n" + main("b = a()\n  print(b[0])"),
                    "fn a() -> u8[] {\n  b = heap(1)\n  return move b\n}\n" + main("b = a()\n  print(b[0])")),
    "question": (main("print(load(1))", LOAD), main("print(load(1)?)", LOAD)),
    "question once": (main('s = load(1)\n  print("a" + s)', LOAD), main('s = load(1)?\n  print("a" + s)', LOAD)),
    "ok": (main("s = load(1)\n  if s { print(1) }", LOAD), main("s = load(1)\n  if s.ok { print(1) }", LOAD)),
    "last expression": ("fn a(n: u64) -> u64 {\n  n * 2\n}\n" + main("print(a(1))"),
                        "fn a(n: u64) -> u64 {\n  return n * 2\n}\n" + main("print(a(1))")),
    "join": (main('n = 1\n  print("é" + n)'), main('n = 1\n  print("é" + text(n))')),
    "float": (main("x = 1.5\n  print(x * 2)"), main("x = 1.5\n  print(x * 2.0)")),
    "signed": (main("print(2 * i64(4))"), main("print(i64(2) * i64(4))")),
    "true": (main("a = True\n  if a { print(1) }"), main("a = true\n  if a { print(1) }")),
}

# Two names that differ as little as two separate names often do.
SIBLINGS = [
    ("startX", "startY"), ("start1", "start2"), ("rowSum", "rowNum"), ("encode", "decode"), ("insert", "invert"),
    ("nextNode", "nextMode"), ("minValue", "maxValue"), ("getName", "setName"), ("inputs", "input"), ("row", "raw"),
    ("lines", "line"), ("isReady", "isRead"), ("parseInt", "parseUint"), ("mail", "fail"), ("next", "text"),
    ("swapXY", "swapYX"), ("matrixij", "matrixji"), ("quiet", "quite"), ("lower", "power"), ("header", "headers"),
    ("readU16", "readU61"), ("Counter", "counter"), ("isSet", "isUnset"), ("pushed", "push"), ("cont", "count"),
]


class Fixes(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="vela fixes ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.file = self.root / "main.vel"

    def vela(self, *args, status=None, cwd=None):
        done = subprocess.run([VELA, *args], cwd=cwd or self.root, text=True, capture_output=True, timeout=60)
        self.assertIn(done.returncode, (0, 1) if status is None else (status,), done.stdout + done.stderr)
        return done

    def write(self, source):
        self.file.write_bytes(source.encode())

    def rows(self, source=None):
        if source is not None:
            self.write(source)
        return json.loads(self.vela("check", "main.vel", "--json").stdout).get("diagnostics", [])

    def fixes(self, source):
        return [d for d in self.rows(source) if "fix" in d]

    def test_each_kind_changes_only_its_edit(self):
        for name, (before, after) in KINDS.items():
            for end in ("\n", "\r\n"):
                with self.subTest(name, end=end):
                    # The rest of the file has text that a careless copy breaks.
                    noise = "// Größe\t漢字 🌊 ; ' \" /* # let\n"
                    old, new = ((noise + s + noise).replace("\n", end) for s in (before, after))
                    if name == "first import":
                        new = (after.replace(main("")[:9], noise + main("")[:9], 1) + noise).replace("\n", end)
                    rows = self.rows(old)
                    self.assertEqual([d for d in rows if "fix" not in d], [])
                    self.vela("fix", "main.vel", "--write", status=0)
                    self.assertEqual(self.file.read_bytes().decode(), new)
                    # The stated edits alone give the same bytes.
                    self.assertEqual(apply(old, rows), new)
                    self.assertEqual(self.rows(), [])

    def test_a_name_that_exists_twice_is_never_corrected(self):
        uses = {
            "local": lambda a, b: main(f"{b} = 1\n  print({b} + {a})"),
            "function": lambda a, b: f"fn {b}(n: u64) -> u64 {{ return n }}\n" + main(f"print({b}(1) + {a}(2))"),
            "constant": lambda a, b: f"const {b} = 1\n" + main(f"print({b} + {a})"),
            "field": lambda a, b: f"struct P {{ {b}: u64 }}\n" + main(f"p = P(1)\n  print(p.{b} + p.{a})"),
            "type": lambda a, b: f"struct {b} {{ n: u64 }}\nfn f(p: {a}) -> u64 {{ return p.n }}\n" + main(f"print(f({b}(1)))"),
            "case": lambda a, b: f"enum E {{ {b}, Other }}\n" + main(f"print(u64(E.{b}) + u64(E.{a}))"),
            "arm": lambda a, b: f"enum E {{ {b}, Other }}\n" + main(f"e = E.Other\n  match e {{ {a} {{ print(1) }}\n else {{ print(2) }} }}"),
        }
        cases = [(kind, a, b, make(a, b)) for pair in SIBLINGS for a, b in (pair, pair[::-1]) for kind, make in uses.items()]
        for i, (*_, source) in enumerate(cases):
            (self.root / f"case{i}.vel").write_text(source)
        with ThreadPoolExecutor(8) as pool:
            replies = pool.map(lambda i: self.vela("check", f"case{i}.vel", "--json").stdout, range(len(cases)))
        for (kind, a, b, source), reply in zip(cases, replies):
            with self.subTest(kind, written=a, declared=b):
                rows = json.loads(reply).get("diagnostics", [])
                if not rows:
                    # A built-in of that name takes these arguments.
                    self.assertIn(a, ("text", "push", "fail"))
                self.assertEqual([d for d in rows if "fix" in d], [])

    def test_a_missing_declaration_is_not_a_misspelling(self):
        # Take a valid program with related names and drop one declaration.
        rng = random.Random(41)
        parts = ("first", "second", "left", "right", "inner", "outer", "source", "target", "column", "address")
        for number in range(60):
            stem = rng.choice(parts)
            ends = rng.sample(["A", "B", "X", "Y", "1", "2", "Row", "Raw", "Min", "Max", "In", "On", "", "s"], 4)
            names = [stem + end for end in ends]
            lost = rng.randrange(4)
            lines = [f"{name} = {i + 1}" for i, name in enumerate(names)]
            use = "print(" + " + ".join(names) + ")"
            self.assertEqual(self.rows(main("\n  ".join(lines + [use]))), [])
            del lines[lost]
            source = main("\n  ".join(lines + [use]))
            with self.subTest(number, lost=names[lost], names=names):
                rows = self.rows(source)
                self.assertEqual([d["code"] for d in rows], ["unknown_name"])
                self.assertNotIn("fix", rows[0])
                self.vela("fix", "main.vel", "--write", status=1)
                self.assertEqual(self.file.read_text(), source)

    def test_names_known_elsewhere_are_not_misspelled(self):
        # Each written name is a slip by its letters alone.
        for source in (
            "fn a() { conuter = 1\n print(conuter) }\n" + main("counter = 1\n  print(conuter)\n  a()"),
            "struct P { conuter: u64 }\n" + main("counter = 1\n  p = P(1)\n  print(conuter + p.conuter)"),
            "enum Triangel { One }\nfn Triangle(n: u64) -> u64 { return n }\n" + main("t = Triangel(5)\n  print(u64(t) + Triangle(1))"),
            "fn println(n: u64) -> u64 { return n }\nfn a() { println(1) }\n" + main("println(println(1), 2)"),
            main('x = print("counter")\n  contianer = 1\n  print("container")\n  print(container)'),
        ):
            with self.subTest(source):
                self.assertEqual(self.fixes(source), [])
        # The function lives in a module, so this may be a missing prefix.
        (self.root / "report.vel").write_text("fn println(s: string) { print(s) }\nfn puts(s: string) { print(s) }\n")
        self.assertEqual(self.fixes("import report\n" + main('report.puts("a")\n  println("b")')), [])
        # A built-in is never the correction of another name.
        for body in ("print(next(5))", 'mail("done")', "print(cotnains(1, 2))", "print(popcuont(5))", "v = vecotr()\n  print(v.len)"):
            with self.subTest(body):
                [row] = self.rows(main(body))
                self.assertNotIn("fix", row)

    def test_edits_with_two_readings_are_hints(self):
        result = 'fn has(n: u64) -> Result<bool> { return success(n == 1) }\n'
        for source in [
            # A power is not a product.
            *(main(f"x = 5\n  a = 2\n  print({e})") for e in ("x**2", "x **a", "x ** a", "x** a", "(x)**2", "2**a**x")),
            # A pointer, an element or the names of keyword arguments.
            main("b = heap(2)\n  n = *b\n  print(n)"),
            main("b = heap(2)\n  print(sum(*b))", BUFFERS),
            # An alias is not a copy.
            main("n = 1\n  p = &n\n  n = 2\n  print(p)"),
            main("b = heap(2)\n  c = &mut b\n  c[0] = 1"),
            # A condition that assigns, as in C.
            main("n = 1\n  while n = next() { print(n) }", "fn next() -> u64 { return 0 }\n"),
            # The annotation states a type that the value need not have.
            main("n = i64(4)\n  let m: u64 = n\n  print(m)"),
            main("n = 4\n  let m: u64 = 1 < n\n  print(m)"),
            # Without its keyword the inner name would be the outer variable.
            main("n = 1\n  if n == 1 { let n = 2 }\n  print(n)"),
            main("n = 1\n  if n == 1 { n := 2 }\n  print(n)"),
            main('n = "abc\n  if true { let n = 2 }\n  print(1)'),
            # A constant that changes.
            main("const k = 1\n  k = 2\n  print(k)"),
            # One case name in two enums.
            "enum A { Red, Blue }\nenum B { Red, Green }\n" + main("a = A.Red\n  match a {\n    B.Red { print(1) }\n    else { print(2) }\n  }"),
            # The caller has not said that its buffer may change.
            "fn a(b: u8[]) { b[0] = 1 }\n" + main("b = heap(1)\n  a(b)\n  print(b[0])"),
            "fn a(b: u8[]) { b[0] = 1 }\n" + main("b = heap(1)\n  a(b)\n  a(mut b)\n  print(b[0])"),
            "fn a(b: u8[]) { for mut x in b { x = 1 } }\n" + main("b = heap(1)\n  a(b)\n  print(b[0])"),
            main("b = heap(1)\n  for x in b { x = 2 }\n  print(b[0])"),
            # Stop on an error, or carry on without the file.
            main('writeFile("a", "b")'),
            # The value inside, or whether there is one.
            main("if has(1) { print(1) }", result), main("r = has(1)\n  if r { print(1) }", result),
            # One character is a byte or a string.
            main("c = 'é'\n  print(c)"),
            # Attributes and directives are not comments.
            "#define LIMIT 5\n" + main("print(1)"), "#[test]\n" + main("print(1)"), "# if 0\n" + main("print(1)"),
            # Without it the next line would join this one.
            main("a = 1\n  b = a +;\n  a = 2\n  print(b)"), main("while true;\n  { print(1) }"),
            main("for i = 0; i < 3; i++ { print(i) }"), main("if n := 1; n > 0 { print(n) }"),
        ]:
            with self.subTest(source):
                rows = self.rows(source)
                self.assertNotEqual(rows, [])
                self.assertEqual([d for d in rows if "fix" in d], [])
                self.vela("fix", "main.vel", "--write", status=1)
                self.assertEqual(self.file.read_text(), source)

    def test_numeric_annotations_must_match_the_literal(self):
        for value in ("1e-1", "2E+5", "1_0e2 + 0.5", "1e", "1e9999", "0x_10", "18446744073709551616"):
            for source in (main(f"let n: u64 = {value}\n  print(n)"),
                           main(f"usize n = {value}\n  print(n)"),
                           f"const n: u64 = {value}\n" + main("print(n)")):
                with self.subTest(source):
                    rows = self.rows(source)
                    self.assertTrue(rows)
                    self.assertFalse(any("fix" in d for d in rows), rows)
                    self.vela("fix", "main.vel", "--write", status=1)
                    self.assertEqual(self.file.read_text(), source)

    def test_closed_range_needs_a_representable_exclusive_end(self):
        for stop in ("18446744073709551615", "18_446_744_073_709_551_615", "0xFFFF_FFFF_FFFF_FFFF",
                     "(0 - 1)", "0xFFFF_FFFF_FFFF_FFFE + 1", "n", "n - 1", "1e2", "18446744073709551616"):
            with self.subTest(stop):
                source = f"fn walk(n: u64) {{\n  for i in 0..={stop} {{ print(i) }}\n}}\n" + main("walk(0 - 1)")
                [row] = self.rows(source)
                self.assertNotIn("fix", row)
                self.assertIn("wrap", row["message"])
                self.vela("fix", "main.vel", "--write", status=1)
                self.assertEqual(self.file.read_text(), source)

    def test_no_fix_loses_a_character(self):
        # Put a character that the compiler refuses at each place of a line
        # that would otherwise get a fix. No edit may take it along.
        for name, (before, after) in KINDS.items():
            old, new = before.split("\n"), after.split("\n")
            i = next((i for i, (a, b) in enumerate(zip(old, new)) if a != b), 0)
            places = [m.start() for m in re.finditer(r"\S+", old[i])] + [len(old[i])]
            for at in places:
                source = "\n".join(old[:i] + [old[i][:at] + "€" + old[i][at:]] + old[i + 1:])
                with self.subTest(name, source=source):
                    self.write(source)
                    self.vela("fix", "main.vel", "--write")
                    written = self.file.read_text()
                    self.assertEqual(written.count("€"), 1, written)
                    letters = lambda s: sorted(re.findall(r"[^\x00-\x7f]", s))
                    self.assertEqual(letters(written), letters(source))
        for line in ("a -= 7 - €3", "a -= €", "a = a €- 1;", "let b = 'x' + €y", 'println!("{}", €a)'):
            with self.subTest(line):
                self.write(main(f"a = 9\n  {line}\n  print(a)"))
                self.vela("fix", "main.vel", "--write", status=1)
                self.assertIn("€", self.file.read_text())
        # A comment between the words of an edit stays too.
        for source in ("pub // why\nfn a() {}\n" + main("a()"), main("b = heap(1)\n  put(& // why\n  mut b)", BUFFERS)):
            with self.subTest(source):
                self.write(source)
                self.vela("fix", "main.vel", "--write")
                self.assertIn("// why", self.file.read_text())

    def test_block_comments_come_first(self):
        for text in ("Größe in Metern", "first; second", "don't", 'say "hi', "# let x = 1;", "see http://a.b//c", "a -= 1", "**"):
            with self.subTest(text):
                [row] = self.rows(f"/* {text} */\n" + main("print(1)"))
                self.assertEqual((row["line"], row["column"]), (1, 1))
                self.vela("fix", "main.vel", "--write", status=0)
                self.assertEqual(self.file.read_text(), f"// {text}\n" + main("print(1)"))
        # A comment over several lines or before code is one error, no more.
        for source, line in (
            ("/*\n * Größe; don't\n * let x = 1;\n */\n" + main("print(1)"), 1),
            (main("print(1 /* one; 'two */ + 2)"), 2),
            ("fn a(n: u64 /* é */) -> u64 { return n }\n" + main("print(a(1))"), 1),
        ):
            with self.subTest(source):
                rows = [d for d in self.rows(source) if d["message"].startswith("Vela comments")]
                self.assertEqual([(d["line"], "fix" in d) for d in rows], [(line, False)])
                self.vela("fix", "main.vel", "--write", status=1)
                self.assertEqual(self.file.read_text(), source)
        # These are not block comments.
        self.assertEqual(self.rows(main('print("/* a; b")\n  // /* c; d\n  print("*/")\n  print(\'"\')\n  print("/*")')), [])

    def test_valid_calls_beside_an_error(self):
        # The first error of a statement must not hide or invent another one.
        for source, codes in (
            ("enum Tone { Low, High }\nfn Tony(n: u64) -> u64 { return n }\n" + main("t = Tone(5)\n  print(u64(t) + Tony(1))"), ["invalid_constant"]),
            ("enum Color { Red }\n" + main("x = Color(4)\n  print(u64(x))"), ["invalid_constant"]),
            *(("import sqlite\nfn f(p: string) -> string {\n  return " + call + "?\n}\n" + main('print(f("a"))'), ["propagation"])
              for call in ('sqlite.query(p, "x")', 'sqlite.exec(p, "x")', 'sqlite.batch(p, "x")', 'sqlite.scan(p, "x")')),
        ):
            with self.subTest(source):
                self.assertEqual([d["code"] for d in self.rows(source)], codes)

    def test_what_follows_from_an_error_stays_quiet(self):
        for source, places in (
            ("enum Shape { Dot, Line = 3 }\nfn f(s: Shape) -> u64 { return u64(s) }\n" + main("print(f(Shape.Dot))"), [1]),
            ('fn name() -> string {\n  return "abc\n}\n' + main("print(name())"), [2]),
            ('fn f(x: u64) {\n  if x == 1 { print("one) }\n  print(x)\n}\n' + main("f(1)"), [2]),
            ('fn f(x: string) {\n  if x == "one {\n    print(2)\n  } else if x == "two {\n    print(3)\n  }\n}\n' + main('f("a")'), [2, 4]),
            ("const a = b\nconst b = 2\nconst c = a + 1\nconst d = c * a\n" + main("print(d + b)"), [1]),
            ("struct Point {\n  x: u64\n  y u64\n}\n" + main("p = Point(1, 2)\n  q = Point(3, 4)\n  print(p.x + q.y)"), [3]),
            ("struct Point { x: u64, y u64 }\n" + main("p = Point(1, 2)\n  print(p.x)"), [1]),
            ("const limit = 5 +\n" + main("print(limit)"), [2]),
            ("const limit = 5 +\nconst other = 2\n" + main("print(limit + other + totl)"), [2, 4]),
        ):
            with self.subTest(source):
                self.assertEqual([d["line"] for d in self.rows(source)], places)

    def test_write_is_all_or_nothing(self):
        module = "fn one() -> u64 {\n  let n = 1\n  return n\n}\n"
        entry = "import dep\nimport side\n" + main("let n = dep.one() + side.one()\n  print(n)")
        folder = self.root / "packages" / "dep"
        folder.mkdir(parents=True)
        files = {self.file: entry, folder / "dep.vel": module, self.root / "side.vel": module}

        def restore():
            for path, text in files.items():
                path.unlink(missing_ok=True)
                path.write_text(text)

        def refused(words):
            done = self.vela("fix", "main.vel", "--write", status=1)
            self.assertIn(words, done.stderr)
            self.assertIn("Nothing was changed", done.stderr)
            self.assertEqual(done.stdout, "")
            for path, text in files.items():
                self.assertEqual(path.read_text(), text)
            left = sorted(p.name for p in self.root.rglob("*") if p.is_file())
            self.assertEqual(left, ["dep.vel", "main.vel", "side.vel"])

        restore()
        if os.geteuid():
            folder.chmod(0o555)
            self.addCleanup(folder.chmod, 0o755)
            refused("dep.vel")
            folder.chmod(0o755)
            for path in files:
                with self.subTest(path.name):
                    path.chmod(0o444)
                    refused(path.name)
                    path.chmod(0o644)
        # Replacing the file would silently separate its two names.
        with tempfile.TemporaryDirectory(dir=self.root.parent) as other:
            os.link(self.root / "side.vel", Path(other) / "side.vel")
            refused("side.vel")
        restore()
        self.assertIn("in 3 files", self.vela("fix", "main.vel", "--write", status=0).stderr)
        self.assertEqual([p.read_text() for p in files], [t.replace("let ", "") for t in files.values()])

    def test_status_and_count_describe_the_written_file(self):
        self.write(main("let a = 9\n  a -= 7 - €3\n  print(a)"))
        done = self.vela("fix", "main.vel", "--write", status=1)
        self.assertIn("1 error left to resolve", done.stderr)
        self.assertIn("invalid_character", done.stderr)
        for unit in ("  let v@ = @;\n", "  v@ = @;\n", "  let v@ = @\n", "  print(@); print(@)\n"):
            with self.subTest(unit):
                source = "fn main() {\n" + "".join(unit.replace("@", str(i)) for i in range(1000)) + "}\n"
                self.write(source)
                self.vela("fix", "main.vel", "--write", status=0)
                self.assertNotIn(";", self.file.read_text())

    def test_format_advice_reads_braces_as_rust_does(self):
        for text, shown in (("{{x}}", 'print("{x}")'), ("{x}", "print(text(x))"), ("a {{ {n} }}", 'print("a { " + text(n) + " }")'),
                            ("{1}{0}", "print(text(b) + text(a))"), ("{}{:?}{}", "print(text(a) + text(b) + text(value))")):
            with self.subTest(text):
                [row] = self.rows(main(f'println!("{text}", a, b)'))
                self.assertIn(f"Write {shown}", row["message"])
                self.assertNotIn("fix", row)

    def test_time_grows_with_the_source(self):
        # A limit on the ratio, not on the time, so a slow machine can pass.
        shapes = {
            "locals": lambda n: main("\n  ".join([f"v{i} = {i}" for i in range(n)] + ["print(v1 + totl)"])),
            "undefined": lambda n: main("\n  ".join(f"print(nothere{i})" for i in range(n))),
            "undefined and locals": lambda n: main("\n  ".join(f"v{i} = {i}\n  w{i} = q{i}" for i in range(n // 2))),
            "buffers": lambda n: main("\n  ".join(f"b{i} = heap(1)\n  c{i} = b{i}" for i in range(n // 2))),
            "semicolons": lambda n: main("\n  ".join(f"v{i} = {i};" for i in range(n))),
            "quotes": lambda n: main("\n  ".join(f'v{i} = "{i}' for i in range(n))),
        }
        for name, make in shapes.items():
            with self.subTest(name):
                spent = []
                for size in (4000, 16000):
                    self.write(make(size))
                    best = min(self.seconds() for _ in range(2))
                    spent.append(best)
                self.assertLess(spent[1], 8 * max(spent[0], 0.04), spent)

    def seconds(self):
        start = time.perf_counter()
        self.vela("check", "main.vel", "--json", status=1)
        return time.perf_counter() - start


if __name__ == "__main__":
    unittest.main()
