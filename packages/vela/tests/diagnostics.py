"""Every independent error in one check, exact fixes and vela fix."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import pty
import random
import re
import subprocess
import tempfile
import unicodedata
import unittest

ROOT = Path(__file__).resolve().parents[3]
VELA = ROOT / "vela"

FOUR = """fn fill(mut data: u8[]) {
    data[0] = 1
}

fn main() {
    let size = 16
    buffer = heap(size)
    fill(buffer)
    copy = buffer
    print(copy[0])
    print(totl)
}
"""

# Source, then line, column, code and fix of each expected error. A fix is
# (remove, insert) at the error, or (line, column, remove, insert) elsewhere.
PROGRAMS = {
    "four": (FOUR, [
        (6, 5, "syntax_error", (4, "")), (8, 10, "borrow_mode", (0, "mut ")),
        (9, 12, "buffer_copy", (0, "move ")), (11, 11, "unknown_name", None)]),
    "let": ("fn main() {\n  let mut n: u64 = 5;\n  var a = n; b = 2\n  print(a + b);\n}\n", [
        (2, 3, "syntax_error", (14, "n")), (2, 21, "unexpected_semicolon", (1, "")),
        (3, 3, "syntax_error", (4, "")), (3, 12, "unexpected_semicolon", (2, "\n  ")),
        (4, 15, "unexpected_semicolon", (1, ""))]),
    "annotation": ("fn main() {\n  n: u64 = 5\n  const k = 1\n  int j = 2\n  let f: f64 = 5\n  print(n + k)\n}\n", [
        (2, 3, "syntax_error", (2, 4, 5, "")), (3, 3, "declaration_scope", (6, "")),
        (4, 3, "syntax_error", None), (5, 3, "syntax_error", None)]),
    "compound": ("fn main() {\n  a = array(3)\n  a[1] += 4\n  n = 9\n  n -= 1 + 2\n  n++\n  print(n)\n  n--\n  print(a[1])\n}\n", [
        (3, 8, "syntax_error", (2, "= a[1] +")), (5, 5, "syntax_error", (8, "= n - (1 + 2)")),
        (6, 4, "syntax_error", (2, " = n + 1")), (8, 4, "unused", (2, " = n - 1"))]),
    "references": ("fn sum(a: &u8[]) -> u64 { return a[0] }\nfn put(a: &mut u8[]) { a[0] = 1 }\n"
                   "fn main() {\n  b = heap(3)\n  put(&mut b)\n  print(sum(&b))\n}\n", [
        (1, 11, "syntax_error", (1, "")), (2, 8, "syntax_error", (8, "mut a: ")),
        (5, 7, "syntax_error", (1, "")), (6, 13, "syntax_error", (1, ""))]),
    "macros": ('fn main() {\n  n = 1\n  println!("hi")\n  println!("{}", n)\n  println!("n {}", n)\n  print!("a")\n  println(n)\n}\n', [
        (3, 3, "syntax_error", (8, "print")), (4, 3, "syntax_error", (17, "print(n)")),
        (5, 3, "syntax_error", None), (6, 3, "syntax_error", None), (7, 3, "unknown_function", (7, "print"))]),
    "absent": ("fn main() {\n  a = null\n  if a == nil { print(1) }\n  if true { break }\n}\n", [
        (2, 7, "unknown_name", None), (3, 11, "unknown_name", None), (4, 13, "outside_loop", None)]),
    "headers": ("fn main() {\n  n = 1\n  if n = 2 { print(1) } elif n == 3 { print(2) }\n"
                "  for i in range(1, 5) { print(i) }\n  if n == 1 and not n == 2 { print(3) }\n  loop { print(4) }\n}\n", [
        (3, 8, "syntax_error", (1, "==")), (3, 25, "syntax_error", (4, "else if")),
        (4, 12, "invalid_loop", (11, "1..5")), (5, 13, "syntax_error", (3, "&&")),
        (5, 17, "syntax_error", None), (6, 3, "syntax_error", (4, "while true"))]),
    "constants": ("const LIMIT: u64 = 10\nlet seats = 4\npub const spare = 2\nconst rate: f64 = 1\nconst last = first\nconst first = 1\n"
                  "fn main() {\n  print(LIMT + seats + spare)\n  LIMIT = 3\n  print(last)\n  print(totl)\n}\n", [
        (1, 12, "syntax_error", (5, "")), (2, 1, "syntax_error", (3, "const")), (3, 1, "syntax_error", (4, "")),
        (4, 11, "syntax_error", None), (5, 14, "constant_value", None), (8, 9, "unknown_name", None),
        (9, 3, "read_only", None), (11, 9, "unknown_name", None)]),
    # Every arm is checked, and a missing case says nothing about returns.
    "enums": ("enum Loan { None, Shared, Mutable }\nfn label(loan: Loan) -> u64 {\n  match loan {\n    None { return totl }\n"
              "    Shard { return 2 }\n    _ { return true }\n  }\n}\nfn half(loan: Loan) -> u64 {\n  match loan {\n"
              "    None { return 1 }\n    Shared { return 2 }\n  }\n}\nfn main() {\n  a = Loan.Mutabel\n  print(label(a))\n"
              "  print(half(3))\n  match 4 { None { print(nope) } }\n}\n", [
        (4, 19, "unknown_name", None), (5, 5, "unknown_case", None), (6, 5, "unknown_case", (1, "else")),
        (6, 16, "type_mismatch", None), (10, 3, "missing_case", None), (16, 7, "unknown_case", None),
        (18, 14, "type_mismatch", None), (19, 9, "match_type", None), (19, 26, "unknown_name", None)]),
    "arms": ("enum Tone { Low, High }\nfn f(t: Tone) -> u64 {\n  match t {\n    Low => { return 1 },\n    High => return 2,\n  }\n}\n"
             "fn g(t: Tone) -> u64 {\n  match t {\n    Tone.Low { return 1 }\n    Tone.High { return 2 }\n  }\n}\n"
             "fn h(t: Tone) {\n  match t {\n    Low => 1\n    High => 2\n  }\n}\nfn main() { print(f(Tone.Low) + g(Tone.Low) + zzz) }\n", [
        (4, 9, "syntax_error", (3, "")), (4, 24, "syntax_error", (1, "")), (5, 10, "syntax_error", (12, "{ return 2 }")),
        (10, 5, "match_case", (5, "")), (11, 5, "match_case", (5, "")), (16, 9, "syntax_error", None),
        (20, 47, "unknown_name", None)]),
    "methods": ('fn main() {\n  v = vector()\n  v.push(3)\n  print(v.len())\n  s = "abc"\n  print(s.length)\n  print(len(s))\n  v.shuffle(1)\n}\n', [
        (3, 3, "unknown_module", (7, "push(mut v, ")), (4, 9, "unknown_module", (7, "v.len")),
        (6, 9, "not_struct", (6, 11, 6, "len")), (7, 9, "unknown_function", (6, "s.len")),
        (8, 3, "unknown_module", None)]),
    "spelling": ("struct Point {\n  width: u64\n}\nfn total(count: u64) -> u64 { return cuont + 1 }\nfn main() {\n"
                 "  p = Point(1)\n  print(p.widht)\n  print(totl(3))\n  row1 = 2\n  print(row3)\n}\n", [
        (4, 38, "unknown_name", None), (7, 9, "unknown_field", None),
        (8, 9, "unknown_function", None), (10, 9, "unknown_name", None)]),
    # Correcting cot to cat would only exchange one error for another.
    "wrong guess": ('fn main() {\n  cat = "x"\n  n = 1 + cot\n  print(n)\n  print(cat)\n}\n', [
        (3, 11, "unknown_name", None)]),
    "result": ('fn load(path: string) -> Result {\n  return readFile(path)\n}\nfn main() {\n  writeFile("a", "b")\n'
               '  data = load("x")\n  print(data.len)\n  print("n" + data)\n  print(load("y"))\n}\n'
               'fn quiet() {\n  writeFile("a", "b")\n}\n', [
        (5, 3, "unused_result", None), (7, 9, "not_buffer", (6, 19, 0, "?")),
        (9, 3, "print_type", (9, 18, 0, "?")), (12, 3, "unused_result", None)]),
    "joins": ('fn main() {\n  n = 4\n  print("n " + n)\n  print("n " + n * 2)\n}\n', [
        (3, 16, "type_mismatch", (1, "text(n)")), (4, 18, "type_mismatch", None)]),
    "ownership": ("fn make() -> u8[] {\n  b = heap(4)\n  return b\n}\nfn put(b: u8[]) {\n  b[0] = 1\n  b[1] = 2\n}\n"
                  "fn main() {\n  a = make()\n  put(a)\n  c = a\n  print(a[0])\n  n = 1\n  print(id(mut n))\n}\n"
                  "fn id(n: u64) -> u64 { return n }\n", [
        (3, 3, "buffer_escape", (3, 10, 0, "move ")), (6, 3, "read_only", None), (12, 7, "buffer_copy", None),
        (15, 16, "borrow_mode", (15, 12, 4, ""))]),
    "last expression": ("fn double(n: u64) -> u64 {\n  n * 2\n}\nfn main() { print(double(2)) }\n", [
        (2, 3, "unused", (0, "return "))]),
    "declarations": ("pub fn a(name: String) {\n  print(name)\n}\ndef b(): u64 {\n  return 1\n}\n"
                     "struct Pair {\n  left: String\n  right: float\n}\nfn main() { a(\"x\") }\n", [
        (1, 1, "syntax_error", (4, "")), (1, 10, "unknown_type", (1, 16, 6, "string")),
        (4, 1, "syntax_error", (3, "fn")), (4, 8, "syntax_error", (1, " ->")),
        (8, 3, "field_type", (8, 9, 6, "string")), (9, 3, "field_type", None)]),
    "imports": ('import jsn\nimport scan\nimport scan\nfn main() {\n  print(json.getString("{}", "a")?)\n  print(bad)\n}\n', [
        (1, 8, "missing_module", None), (3, 8, "duplicate_import", (3, 1, 12, "")),
        (6, 9, "unknown_name", None)]),
    "missing import": ('fn main() {\n  print(json.getString("{}", "a")?)\n}\n', [
        (2, 9, "unknown_module", (1, 1, 0, "import json\n\n"))]),
    # One mistake with many consequences is one error.
    "one bad binding": ("fn main() {\n  a = missing(1)\n  b = a + 1\n  c = b * 2\n  print(c)\n  for i in 0..c { print(i + b) }\n"
                        "  if a == 1 { print(other) }\n}\n", [
        (2, 7, "unknown_function", None), (7, 21, "unknown_name", None)]),
    "missing brace": ("fn a() {\n  if true {\n    print(1)\n\nfn b() {\n  print(bad)\n}\n", [
        (5, 1, "syntax_error", None), (6, 9, "unknown_name", None)]),
    "extra brace": ("fn a() -> u64 {\n  x = 1\n  }\n  return x\n}\nfn b() {\n  print(bad)\n}\n", [
        (4, 3, "syntax_error", None), (7, 9, "unknown_name", None)]),
    "no opening brace": ("fn a(n: u64) -> u64 {\n  if n == 1\n    return 2\n  }\n  return n\n}\nfn b()\n  if true { print(1) }\n  print(bad)\n}\n", [
        (3, 5, "syntax_error", None), (8, 3, "syntax_error", None), (9, 9, "unknown_name", None)]),
    "open string": ('fn a() {\n  name = "abc\n  print(name)\n  print(bad)\n}\n', [
        (2, 10, "unterminated_string", None), (4, 9, "unknown_name", None)]),
    "open bracket": ("fn a() {\n  print(text(1)\n  print(bad)\n}\n", [
        (3, 3, "syntax_error", None), (3, 9, "unknown_name", None)]),
    "counted loop": ("fn a() {\n  for (int i = 0; i < 5; i++) {\n    print(i)\n    print(bad)\n  }\n}\n", [
        (2, 17, "unexpected_semicolon", None), (4, 11, "unknown_name", None)]),
    "characters": ('fn main() {\n  note = "é🙂" + cuont; n = 1\n  let é = 2\n  # São Jorge 🙂\n  print(note)\n}\n', None),
    # Dropping let would change the outer variable, and a colon starts no result.
    "no safe edit": ("fn main() {\n  let x = 1\n  if x == 1 { let x = 2 }\n  let y = x\n  print(y)\n}\ndef a():\n  print(1)\n", [
        (2, 3, "syntax_error", (4, "")), (3, 15, "syntax_error", None), (4, 3, "syntax_error", (4, "")),
        (7, 1, "syntax_error", (3, "fn")), (7, 8, "syntax_error", None)]),
    "keywords": ("fn a(n: u64) -> Result<u64> {\n  whlie n == 1 { retrun Ok(n) }\n  if n == 2 { print(1) } esle { print(2) }\n"
                 "  let r = a(1)\n  if r { print(3) }\n  return Err(\"x\")\n}\n", [
        (2, 3, "syntax_error", None), (3, 26, "syntax_error", None),
        (4, 3, "syntax_error", (4, "")), (5, 6, "type_mismatch", (5, 7, 0, ".ok")),
        (6, 10, "unknown_function", (3, "failure"))]),
    "foreign forms": ("fn main() {\n  a = 1 > 0 ? 1 : 2\n  if let b = next() { print(b) }\n  c = |x| x\n"
                      "  fn inner() { print(1) }\n  inner()\n  /* note */\n  print(bad)\n  n = arg(1).len\n}\n", [
        (2, 13, "syntax_error", None), (3, 6, "syntax_error", None), (4, 7, "syntax_error", None),
        (5, 3, "syntax_error", None), (7, 3, "syntax_error", (10, "// note")), (8, 9, "unknown_name", None),
        (9, 13, "syntax_error", None)]),
    "paths": ('fn main() {\n  s = String::new()\n  t = String::from("a") + s\n  n = 4\n  t += "b" + n + "c"\n  print(t)\n}\n', [
        (2, 7, "syntax_error", (13, '""')), (3, 7, "syntax_error", (17, '"a"')),
        (5, 5, "syntax_error", (2, "= t +")), (5, 14, "type_mismatch", (1, "text(n)"))]),
    "numbers": ("fn scale(x: f64) -> f64 {\n  return x * 2\n}\nfn main() {\n  x = i64(4)\n  y = 10 - x * 2\n"
                "  z = 3 * (x + 1)\n  if 0 > x { print(y + z) }\n  n = 5\n  a = n * 10 - x\n  print(x + n)\n"
                "  print(1 / scale(3))\n}\n", [
        (2, 14, "type_mismatch", (2, 15, 0, ".0")), (6, 14, "type_mismatch", (6, 7, 2, "i64(10)")),
        (7, 14, "type_mismatch", (7, 7, 1, "i64(3)")), (8, 10, "type_mismatch", (8, 6, 1, "i64(0)")),
        (10, 16, "type_mismatch", None), (11, 13, "type_mismatch", None),
        (12, 13, "type_mismatch", (12, 10, 0, ".0")), (12, 19, "type_mismatch", (12, 20, 0, ".0"))]),
    "comments": ("# title\nfn main() {\n  # note\n  print('text')\n}\n", [
        (1, 1, "invalid_character", (1, "//")), (3, 3, "invalid_character", (1, "//")),
        (4, 9, "invalid_byte", (6, '"text"'))]),
    "empty": ("", [(1, 1, "empty", None)]),
}


def apply(source, rows):
    """Edit the way an editor or agent would, from the JSON alone."""
    lines = source.split("\n")
    starts = [0]
    for line in lines:
        starts.append(starts[-1] + len(line) + 1)
    edits = []
    for row in rows:
        if "fix" in row:
            fix = row["fix"]
            at = starts[fix.get("line", row["line"]) - 1] + fix.get("column", row["column"]) - 1
            edits.append((at, fix["remove"], fix["insert"]))
    for at, remove, insert in sorted(set(edits), reverse=True):
        source = source[:at] + insert + source[at + remove:]
    return source


def broken(count, seed=907):
    """Valid programs with one or two tokens removed, repeated or replaced."""
    rng = random.Random(seed)
    sources = [p.read_text() for p in sorted((ROOT / "examples").glob("*.vel"))]
    token = re.compile(r'//[^\n]*|"(?:\\.|[^"\\\n])*"|[A-Za-z_]\w*|\d[\w.]*|\s+|.', re.S)
    for _ in range(count):
        parts = token.findall(rng.choice(sources))
        for _ in range(rng.randrange(1, 3)):
            i = rng.choice([i for i, s in enumerate(parts) if not s.isspace()])
            parts[i] = rng.choice(["", parts[i] + " " + parts[i], "let " + parts[i], "{", "}", ")", ";", "é", "&", '"'])
        yield "".join(parts)


class Diagnostics(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="vela errors ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.file = self.root / "main.vel"

    def vela(self, *args, status=None, cwd=None):
        done = subprocess.run([VELA, *args], cwd=cwd or self.root, text=True, capture_output=True, timeout=30)
        self.assertIn(done.returncode, (0, 1) if status is None else (status,), done.stdout + done.stderr)
        return done

    def check(self, source=None, cwd=None):
        if source is not None:
            ((cwd or self.root) / "main.vel").write_text(source)
        done = self.vela("check", "main.vel", "--json", cwd=cwd)
        reply = json.loads(done.stdout)
        self.assertEqual(done.returncode == 0, reply["ok"])
        return reply

    def test_programs(self):
        for name, (source, expected) in PROGRAMS.items():
            if expected is None:
                continue
            with self.subTest(name):
                reply = self.check(source)
                found = []
                for row in reply["diagnostics"]:
                    fix = row.get("fix")
                    if fix:
                        place = (fix["line"], fix["column"]) if "line" in fix else ()
                        fix = place + (fix["remove"], fix["insert"])
                    found.append((row["line"], row["column"], row["code"], fix))
                self.assertEqual(found, expected)

    def test_advice(self):
        # Mistakes that authors of the bench/agents tasks made and could not
        # understand. Each body is one error whose text must name the remedy.
        for body, words in [
            ('r = readFile("x")\n  print(r.value.len)', "assign 'r.value' to a local before using its 'len'"),
            ('v = stringVector()\n  print(v[0].len)', "Assign the part before it to a local first"),
            ("if true { continue }", "'continue' must be inside a for or while loop"),
            ("while true {\n    break\n    print(1)\n  }", "unreachable statement after break"),
            ('n = 5\n  print("n: " + n + 1)', "text(n)"),
            ("b = heap(2)\n  for x in b { x = x * 3 }", "Assign to a new local, or write for mut x in b"),
            ("s = arg(1).trim()\n  print(s)", "slice(text, start, end)"),
            ("v = Vec::new()\n  print(v.len)", "stringVector()"),
            ("n = json::parse(1)\n  print(n)", "module.name(...)"),
            ('for part in split(arg(1), ";") { print(part) }', "a range or a named collection"),
            ("print(trim(arg(1)))", "slice(text, start, end)"),
            ('s = arg(1)\n  if s.startsWith("a") { print(1) }', "Compare the bytes text[i] in a loop"),
            ('s = arg(1)\n  print(scan.find(s, 0, ";"))', "bytes = scan.asBytes(s)?"),
            ('v = vector()\n  push(mut v, Row("a", 1))', "Keep one vector for each field"),
            ('v = vector()\n  push(mut v, "a")', "stringVector()"),
            ("v = vector()\n  push(mut v, 2.5)", "floatBits(x)"),
            ("v = vector(3)\n  w = vector(v)\n  print(w.len)", "takes a length"),
            ("print(pick(1))", "still needs a return after it"),
            ("v = vector(3)\n  step(mut v)", "The caller owns 'items'"),
        ]:
            with self.subTest(body):
                source = f"import scan\nstruct Row {{ name: string, n: u64 }}\nfn main() {{\n  {body}\n}}\n"
                if "pick" in body:
                    source += 'fn pick(n: u64) -> u64 {\n  if n == 1 { return 2 }\n  fail("bad")\n}\n'
                if "step" in body:
                    source += "fn step(mut items: vector) {\n  next = vector(items.len)\n  items = move next\n}\n"
                [row] = self.check(source)["diagnostics"]
                self.assertIn(words, row["message"] + " " + row.get("hint", ""))
                self.assertNotIn("fix", row)

    def test_first_error_keeps_the_top_level_fields(self):
        reply = self.check(FOUR)
        first = reply["diagnostics"][0]
        self.assertEqual({k: v for k, v in reply.items() if k not in ("ok", "diagnostics")}, first)
        self.assertEqual((first["file"], first["line"], first["column"], first["code"]), ("main.vel", 6, 5, "syntax_error"))
        self.assertIs(self.check("fn main() {}\n")["ok"], True)
        # The import used to be the only error. A client that reads one still gets it.
        reply = self.check('fn main() { print(http.get("")) }')
        self.assertEqual((reply["code"], reply["column"]), ("unknown_module", 19))
        self.assertEqual([d["code"] for d in reply["diagnostics"]], ["print_type", "unknown_module"])
        # Other commands stop on the same errors.
        self.file.write_text(FOUR)
        for command in ("run", "build", "map"):
            extra = ["-o", "out"] if command == "build" else ["--json"] if command == "map" else []
            self.assertIn("totl", self.vela(command, "main.vel", *extra, status=1).stdout
                          + self.vela(command, "main.vel", *extra, status=1).stderr)

    def test_fix_leaves_what_needs_judgment(self):
        self.file.write_text(FOUR)
        preview = self.vela("fix", "main.vel", status=1)
        self.assertEqual(self.file.read_text(), FOUR)
        self.assertIn("-    let size = 16\n", preview.stdout)
        self.assertIn("+    size = 16\n", preview.stdout)
        self.assertIn("+    copy = move buffer\n", preview.stdout)
        self.vela("fix", "main.vel", "--write", status=1)
        expected = FOUR.replace("let ", "").replace("fill(buffer)", "fill(mut buffer)").replace("= buffer", "= move buffer")
        self.assertEqual(self.file.read_text(), expected)
        left = self.check()["diagnostics"]
        self.assertEqual([(d["line"], d["code"]) for d in left], [(11, "unknown_name")])
        self.assertNotIn("fix", left[0])
        self.assertIn("hint", left[0])
        # Nothing exact is left, so a second pass changes nothing.
        self.assertEqual(self.vela("fix", "main.vel", "--write", status=1).stdout, "")
        self.assertEqual(self.file.read_text(), expected)

    def test_json_fixes_equal_the_command(self):
        for name, (source, _) in PROGRAMS.items():
            with self.subTest(name):
                reply = self.check(source)
                by_hand = apply(source, reply["diagnostics"])
                done = self.vela("fix", "main.vel", "--write")
                self.assertEqual(self.file.read_text(), by_hand)
                after = self.check()
                self.assertEqual(after["ok"], done.returncode == 0)
                judgment = [d for d in reply["diagnostics"] if "fix" not in d]
                self.assertEqual([d["code"] for d in after.get("diagnostics", [])], [d["code"] for d in judgment])

    def test_diff_applies_with_patch(self):
        for name in ("four", "let", "imports", "missing import", "characters"):
            with self.subTest(name):
                source = PROGRAMS[name][0].rstrip("\n")
                self.file.write_text(source)
                diff = self.vela("fix", "main.vel").stdout
                subprocess.run(["patch", "-s", "-p0", "main.vel"], cwd=self.root, input=diff, text=True, check=True, timeout=30)
                patched = self.file.read_text()
                self.file.write_text(source)
                self.vela("fix", "main.vel", "--write")
                self.assertEqual(patched, self.file.read_text())

    def test_names_from_other_languages_stay_valid(self):
        source = "fn val(let: u64) -> u64 {\n  var = let + 1\n  null = var\n  return null\n}\nfn main() { print(val(1)) }\n"
        self.assertIs(self.check(source)["ok"], True)
        self.assertEqual(self.vela("fix", "main.vel", status=0).stdout, "OK  main.vel  (nothing to fix)\n")

    def test_long_reports_keep_the_error_that_needs_thought(self):
        source = "fn main() {\n" + "".join(f"  let v{i} = {i};\n" for i in range(40)) + "  print(bad)\n}\n"
        reply = self.check(source)
        self.assertEqual(len(reply["diagnostics"]), 20)
        self.assertEqual(reply["omitted"], 61)
        self.assertEqual(reply["diagnostics"][-1]["code"], "unknown_name")
        self.assertIn("61 more not shown", self.vela("check", "main.vel", status=1).stderr)
        self.vela("fix", "main.vel", "--write", status=1)
        self.assertEqual([d["code"] for d in self.check()["diagnostics"]], ["unknown_name"])

    def test_long_reports_keep_the_first_error(self):
        # Signatures are checked before bodies, so the last line stops the
        # ordinary check. It must survive a report that fills up before it.
        bodies = [f"fn f{i}() -> bool {{ return nothere{i}() }}\n" for i in range(25)]
        for count in (19, 20, 21, 25):
            with self.subTest(count):
                reply = self.check("".join(bodies[:count]) + "fn b(field: Missing) -> bool { return true }\n")
                rows = reply["diagnostics"]
                self.assertEqual((reply["line"], reply["column"], reply["code"]), (count + 1, 6, "unknown_type"))
                self.assertEqual({k: v for k, v in reply.items() if k not in ("ok", "diagnostics", "omitted")}, rows[-1])
                self.assertEqual([d["line"] for d in rows[:-1]], list(range(1, min(count, 19) + 1)))
                self.assertEqual(reply.get("omitted", 0), max(count - 19, 0))
        # Also when it repeats a correction that the report leaves out first.
        source = "fn main() {\n" + "".join(f"  let v{i} = {i}\n" for i in range(25)) + "  print(1);\n}\n"
        reply = self.check(source)
        self.assertEqual((reply["line"], reply["code"]), (27, "unexpected_semicolon"))
        self.assertIn((27, "unexpected_semicolon"), [(d["line"], d["code"]) for d in reply["diagnostics"]])
        # Two errors on one line, met in the order the program evaluates them.
        reply = self.check("fn main() {\n  b = true\n  print(nope(gone))\n}\n")
        self.assertIn({k: v for k, v in reply.items() if k not in ("ok", "diagnostics")}, reply["diagnostics"])

    def test_imports_are_offered_only_if_the_loader_accepts_them(self):
        outside = self.root / "outside"
        project = self.root / "project"
        (project / "packages" / "kit").mkdir(parents=True)
        (project / "packages" / "tool").mkdir()
        outside.mkdir()
        module = "fn one() -> u64 { return 1 }\n"
        (outside / "evil.vel").write_text(module)
        (outside / "linked.vel").write_text(module)
        for name in ("good.vel", "evik.vel", "packages/tool/tool.vel"):
            (project / name).write_text(module)
        links = {"evil": ("evil.vel", "evil.vel"), "kit": ("packages/kit/kit.vel", "evil.vel"), "linked": ("packages/linked", ".")}

        def report(source):
            return self.check(source, project)

        # The loader refuses these links. The report must be the same as if
        # they did not exist, for the name itself and for one close to it.
        for name, (place, target) in links.items():
            for near in (name, name[:-1] + "x"):
                for source in (f"fn main() {{ print({near}.one()) }}\n", f"import {near}\nfn main() {{ print({near}.one()) }}\n"):
                    if source.startswith(f"import {name}\n"):
                        continue
                    with self.subTest(source):
                        without = report(source)
                        (project / place).symlink_to(outside / target)
                        self.assertEqual(report(source), without)
                        self.vela("fix", "main.vel", "--write", cwd=project)
                        self.assertNotIn(f"import {name}\n", (project / "main.vel").read_text())
                        (project / place).unlink()
        # Real modules are still offered, by name and by a close spelling.
        (project / "module.vel").write_text("fn one() -> u64 { return 1 }\n")
        for source in ("fn main() { print(good.one()) }\n", "fn main() { print(tool.one()) }\n",
                       "import modlue\nfn main() { print(module.one()) }\n"):
            with self.subTest(source):
                self.assertIn("fix", report(source))
                self.vela("fix", "main.vel", "--write", cwd=project, status=0)
        # An import that closes a cycle only replaces one error by another.
        (project / "loop.vel").write_text("import back\nfn one() -> u64 { return back.two() }\n")
        (project / "back.vel").write_text("fn two() -> u64 { return loop.one() }\n")
        [row] = report("import loop\nfn main() { print(loop.one()) }\n")["diagnostics"]
        self.assertEqual((row["file"].rsplit("/", 1)[-1], row["code"]), ("back.vel", "unknown_module"))
        self.assertNotIn("fix", row)
        self.assertIn("circular", row["hint"])

    def test_several_files(self):
        (self.root / "shape.vel").write_text("struct Shape {\n  height: u64\n}\nfn count(s: Shape) -> u64 {\n  let n = s.hieght\n  return n\n}\n")
        reply = self.check("import shape\nfn main() {\n  var s = shape.Shape(4)\n  print(shape.count(s))\n  print(bad)\n}\n")
        self.assertEqual([(Path(d["file"]).name, d["line"], "fix" in d) for d in reply["diagnostics"]],
                         [("main.vel", 3, True), ("main.vel", 5, False), ("shape.vel", 5, True), ("shape.vel", 5, True)])
        os.chmod(self.root / "shape.vel", 0o640)
        self.vela("fix", "main.vel", "--write", status=1)
        self.assertIn("  n = s.height\n", (self.root / "shape.vel").read_text())
        self.assertEqual((self.root / "shape.vel").stat().st_mode & 0o777, 0o640)
        self.assertEqual([d["code"] for d in self.check()["diagnostics"]], ["unknown_name"])
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["main.vel", "shape.vel"])

    def test_fix_changes_only_vela_source(self):
        # A line comment is the only mistake that this file appears to have.
        settings = self.root / "settings.conf"
        settings.write_text("# name\nfn main() { print(1) }\n")
        for args in (("settings.conf",), ("settings.conf", "--write")):
            self.assertIn("only .vel files", self.vela("fix", *args, status=1).stderr)
        self.assertEqual(settings.read_text(), "# name\nfn main() { print(1) }\n")
        # The same text is corrected in Vela source, also with Windows line ends.
        self.file.write_bytes(b"# name\r\nfn main() { print(1) }\r\n")
        self.vela("fix", "main.vel", "--write", status=0)
        self.assertEqual(self.file.read_bytes(), b"// name\r\nfn main() { print(1) }\r\n")

    def test_fix_stays_inside_the_project(self):
        source = "fn main() {\n  let n = 1\n  print(n)\n}\n"
        outside = self.root / "outside"
        project = self.root / "project"
        outside.mkdir()
        project.mkdir()
        (outside / "main.vel").write_text(source)
        (project / "main.vel").symlink_to(outside / "main.vel")
        self.assertIn("is a link", self.vela("fix", "main.vel", "--write", cwd=project, status=1).stderr)
        self.assertEqual((outside / "main.vel").read_text(), source)
        # The loader refuses a linked module, so its text is never a candidate.
        (project / "main.vel").unlink()
        (outside / "util.vel").write_text("fn one() -> u64 {\n  let n = 1\n  return n\n}\n")
        (project / "util.vel").symlink_to(outside / "util.vel")
        (project / "main.vel").write_text("import util\nfn main() { let n = util.one()\nprint(n) }\n")
        self.vela("fix", "main.vel", "--write", cwd=project, status=1)
        self.assertIn("let n", (outside / "util.vel").read_text())
        for bad in ([], ["main.vel", "extra"], ["--write"], ["main.vel", "--json"]):
            self.assertIn("vela fix", self.vela("fix", *bad, status=1).stderr)
        self.vela("fix", "missing.vel", status=1)

    def test_shell_output(self):
        self.file.write_text(FOUR)
        text = self.vela("check", "main.vel", status=1).stderr
        self.assertIn('main.vel:8:10 [borrow_mode] add mut for parameter \'data\'\n      fill(buffer)\n           ^\n  fix: insert "mut "\n', text)
        self.assertIn("  hint: Check the declaration, spelling and enclosing block.\n", text)
        self.assertIn("4 errors, 3 with an exact fix. Preview: vela fix main.vel\n", text)

    def cells(self, text):
        """The width of text in a terminal, from Python's own Unicode tables."""
        return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)

    def test_shell_output_is_inert(self):
        # Text from a source file must not control, reorder or flood a terminal.
        noise = "\x1b[31m\x1b]0;title\x07\x9b\u202e\u200b\ufeff\U000e0041"
        name = "ma\x1b[2J\u202ein.vel"
        source = f'fn main() {{\n\ts = "{noise}\tcafé 🌊 漢字 e\u0301" + totl // {noise}\n  \x1b = 1\n}}\n'
        (self.root / name).write_text(source)
        reply = json.loads(self.vela("check", name, "--json", status=1).stdout)
        [first, second] = reply["diagnostics"]
        line = source.split("\n")[1]
        # JSON describes the file exactly as it is.
        self.assertEqual((first["file"], first["line"], first["column"]), (name, 2, line.index("totl") + 1))
        self.assertEqual((second["line"], second["column"]), (3, 3))
        for command in ("check", "map", "brief", "run", "fix"):
            with self.subTest(command):
                done = self.vela(command, name, status=1)
                text = done.stderr + (done.stdout if command != "fix" else "")
                self.assertEqual([c for c in text if c != "\n" and unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp")], [])
                rows = text.split("\n")
                at = next(i for i, row in enumerate(rows) if "undefined name" in row)
                self.assertTrue(rows[at].endswith("[unknown_name] undefined name 'totl'"), rows[at])
                self.assertIn(f":2:{first['column']} ", rows[at])
                self.assertIn("café 🌊 漢字 e\u0301", rows[at + 1])
                before = rows[at + 1][:rows[at + 1].index("totl")]
                self.assertEqual(rows[at + 2], " " * self.cells(before) + "^")

    def test_success_line_is_inert(self):
        name = "ma\x1b[2J\u202ein.vel"
        (self.root / name).write_text("fn main() { print(1) }\n")
        self.assertEqual(self.vela("check", name, status=0).stdout, "OK  ma\ufffd[2J\ufffdin.vel  (1 functions)\n")
        self.assertEqual(self.vela("check", name, "--json", status=0).stdout, '{"ok":true,"functions":1}\n')
        out = self.root / "pro\x1b[2J\u202egram"
        self.assertEqual(self.vela("build", name, "-o", out, status=0).stdout, f"Built {self.root}/pro\ufffd[2J\ufffdgram\n")
        self.assertTrue(out.exists())

    def test_command_errors_are_inert(self):
        # Every line is cleaned alone, so an error keeps its line breaks.
        done = self.vela("fix", "no\x1b[2J\u202e\r.txt", status=1)
        self.assertEqual(done.stderr, "vela: vela fix changes only .vel files, not no\ufffd[2J\ufffd\ufffd.txt\n")
        done = self.vela("fix", "one\x9b\ntwo\x07.txt", status=1)
        self.assertEqual(done.stderr, "vela: vela fix changes only .vel files, not one\ufffd\ntwo\ufffd.txt\n")

    def test_long_lines_are_cut_around_the_error(self):
        long = '"' + "é漢" * 20000 + '"'
        for source, column in ((f"  x = totl + {long}", 7), (f"  x = {long} + totl", 40012), (f"  x = {long} + totl + {long}", 40012)):
            with self.subTest(column=column, length=len(source)):
                [row] = self.check(f"fn main() {{\n{source}\n}}\n")["diagnostics"]
                self.assertEqual((row["line"], row["column"]), (2, column))
                text = self.vela("check", "main.vel", status=1).stderr
                self.assertLess(len(text), 600)
                shown, caret = text.split("\n")[1:3]
                self.assertEqual(caret, " " * self.cells(shown[:shown.index("totl")]) + "^")
                self.assertEqual(shown.startswith("  ..."), column > 7)
                self.assertEqual(shown.endswith("..."), not source.endswith("totl"))
        # The edit and the advice can quote source text as well.
        self.file.write_text(f"fn main() {{\n  x = String::from({long})\n  print(x)\n}}\n")
        [row] = json.loads(self.vela("check", "main.vel", "--json", status=1).stdout)["diagnostics"]
        self.assertEqual(row["fix"], {"remove": len(long) + 14, "insert": long})
        self.assertIn(long, row["message"])
        self.assertLess(len(self.vela("check", "main.vel", status=1).stderr), 6000)
        self.vela("fix", "main.vel", "--write", status=0)

    def test_diff_is_exact_in_a_pipe_and_inert_on_a_terminal(self):
        self.file.write_text('fn main() {\n  let s = "\x1b[31m"\n  print(s)\n}\n')
        self.assertIn('+  s = "\x1b[31m"\n', self.vela("fix", "main.vel", status=0).stdout)
        lead, end = pty.openpty()
        with subprocess.Popen([VELA, "fix", "main.vel"], cwd=self.root, stdin=subprocess.DEVNULL, stdout=end, stderr=end) as proc:
            os.close(end)
            shown = b""
            while True:
                try:
                    part = os.read(lead, 4096)
                except OSError:  # Linux reports a closed terminal this way.
                    break
                if not part:
                    break
                shown += part
            proc.wait(timeout=30)
        os.close(lead)
        self.assertNotIn(b"\x1b", shown)
        self.assertIn('+  s = "\ufffd[31m"', shown.decode())

    def test_floods_and_deep_nesting(self):
        # Forty rounds of edits are the limit. What remains is still an error.
        self.assertIs(self.check("import scan\n" * 90 + "fn main() {}\n")["ok"], False)
        self.vela("fix", "main.vel", "--write", status=1)
        self.assertIs(self.check()["ok"], False)
        for source in (";" * 3000, "fn main() {" + "(" * 3000, "fn main() {\n" + "if a {\n" * 300, "}" * 3000, "fn " * 3000,
                       '"' * 999, "fn main() { x = " + "[" * 500 + "\n}\n", "\0\0", "é" * 500):
            with self.subTest(source[:20]):
                self.assertIs(self.check(source)["ok"], False)
                self.vela("fix", "main.vel", status=1)

    def test_broken_programs(self):
        def one(item):
            number, source = item
            folder = self.root / str(number)
            folder.mkdir()
            reply = self.check(source, folder)
            if reply["ok"]:
                return 0
            rows = reply["diagnostics"]
            self.assertTrue(1 <= len(rows) <= 20)
            self.assertEqual([(d["line"], d["column"]) for d in rows], sorted((d["line"], d["column"]) for d in rows))
            self.assertTrue(all(d["code"] and d["message"] for d in rows))
            done = self.vela("fix", "main.vel", "--write", cwd=folder)
            if "omitted" not in reply:
                self.assertEqual((folder / "main.vel").read_text(), apply(source, rows), source)
            self.assertEqual(self.check(cwd=folder)["ok"], done.returncode == 0, source)
            return 1

        with ThreadPoolExecutor(4) as pool:
            rejected = sum(pool.map(one, enumerate(broken(160))))
        self.assertGreater(rejected, 120)


if __name__ == "__main__":
    unittest.main()
