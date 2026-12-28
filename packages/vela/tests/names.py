"""Constants, enums and match, from diagnostics to generated assembly."""
from concurrent.futures import ThreadPoolExecutor
from itertools import count
import json
from pathlib import Path
import re
import subprocess
import tempfile
import textwrap
import unittest

from crashes import Report
from lifetimes import HARNESS

VELA = Path(__file__).resolve().parents[3] / "vela"

# Marks the character a diagnostic must point at. It never reaches the compiler.
MARK = "‸"

LOAN = "enum Loan { None, Shared, Mutable }\n"


def comparable(asm):
    """Assembly without source offsets. Naming a value moves the lines below it."""
    # A closure's symbol contains its source offset.
    asm = re.sub(r"vx_closure\.\d+", "vx_closure", asm)
    if "\nLfaults:\n" not in asm:
        return asm
    # Keep what each runtime check reports and which registers it reads.
    report = Report(asm)
    sites = [(report.string(message & 0xffff), message >> 16, operands)
             for _, _, _, message, operands in report.records]
    table = re.compile(r"\nLfaults:\n.*?\nLfault_text:\n(?:\s*\.byte .*\n)+", re.S)
    asm, tables = table.subn("\n", asm)
    assert tables == 1 and sites
    return asm + repr((sites, report.words))


class Case(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="Vela names ")
        self.addCleanup(temp.cleanup)
        self.cwd = Path(temp.name).resolve()
        self.folders = count()

    def project(self, files):
        """Write one program into its own directory and return the entry."""
        folder = self.cwd / f"São {next(self.folders):03}"
        folder.mkdir()
        if isinstance(files, str):
            files = {"main": files}
        for name, text in files.items():
            text = textwrap.dedent(text).lstrip("\n").replace(MARK, "")
            (folder / (name + ".vel")).write_text(text, encoding="utf-8")
        return folder / "main.vel"

    def vela(self, command, programs, *args):
        """Compile independent programs side by side and keep their order."""
        entries = [self.project(files) for files in programs]

        def one(entry):
            return subprocess.run([VELA, command, entry, *args], cwd=entry.parent,
                                  capture_output=True, encoding="utf-8", timeout=30)

        with ThreadPoolExecutor(max_workers=4) as pool:
            return list(zip(entries, pool.map(one, entries)))

    def runs(self, *cases):
        results = self.vela("run", [files for files, _ in cases])
        for (files, expected), (_, result) in zip(cases, results):
            with self.subTest(program=files):
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout, expected)

    def stops(self, message, *programs):
        """The program must build, then stop with status 70 and no output."""
        place = r" at \S.*/main\.vel:\d+:\d+( \(index \d+, length \d+\))?\n"
        for files, (_, result) in zip(programs, self.vela("run", programs)):
            with self.subTest(program=files):
                self.assertEqual((result.returncode, result.stdout), (70, ""))
                self.assertRegex(result.stderr, rf"\Aruntime error: {re.escape(message)}{place}\Z")

    def accepts(self, *programs):
        for files, (_, result) in zip(programs, self.vela("check", programs, "--json")):
            with self.subTest(program=files):
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue(json.loads(result.stdout)["ok"])

    def rejects(self, *cases):
        """Check (program, code, words...) against the first diagnostic."""
        results = self.vela("check", [case[0] for case in cases], "--json")
        for (files, code, *words), (entry, result) in zip(cases, results):
            with self.subTest(program=files, code=code):
                self.assertEqual(result.returncode, 1, (result.stdout, result.stderr))
                reply = json.loads(result.stdout)
                self.assertFalse(reply["ok"])
                self.assertEqual(reply["code"], code, reply)
                for text in words:
                    self.assertIn(text, reply["message"])
                files = files if isinstance(files, dict) else {"main": files}
                for name, text in files.items():
                    before, mark, _ = textwrap.dedent(text).lstrip("\n").partition(MARK)
                    if not mark:
                        continue
                    self.assertEqual(Path(reply["file"]).resolve(), entry.with_name(name + ".vel"))
                    line = before.count("\n") + 1
                    column = len(before) - (before.rfind("\n") + 1) + 1
                    self.assertEqual((reply["line"], reply["column"]), (line, column), reply)

    def same_assembly(self, *groups):
        """Every program in a group must compile to identical assembly."""
        results = iter(self.vela("asm", [files for group in groups for files in group]))
        for group in groups:
            texts = []
            for files in group:
                _, result = next(results)
                with self.subTest(program=files):
                    self.assertEqual(result.returncode, 0, result.stderr)
                texts.append(comparable(result.stdout))
            for files, text in zip(group[1:], texts[1:]):
                with self.subTest(program=files, reference=group[0]):
                    self.assertEqual(text, texts[0])

    def symbols(self, files):
        [(_, result)] = self.vela("map", [files], "--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return {s["name"]: s for s in json.loads(result.stdout)["symbols"]}


class Constants(Case):
    def test_every_value_kind(self):
        self.runs(("""
            enum Level { Low, High }
            const decimal = 1_000
            const hexadecimal = 0xFF
            const letter = 'v'
            const largest = 18_446_744_073_709_551_615
            const below = -7
            const ratio = 2.5
            const scaled = 1.25e2
            const enabled = true
            const island = "Terceira 🌊"
            const empty = ""
            const favorite = Level.High
            fn main() {
                print(decimal)
                print(hexadecimal)
                print(letter)
                print(largest)
                print(below)
                print(ratio)
                print(scaled)
                print(enabled)
                print(island)
                print(empty)
                print(u64(favorite))
                print(favorite == Level.High)
            }
        """, "1000\n255\n118\n18446744073709551615\n-7\n2.5\n125\ntrue\nTerceira 🌊\n\n1\ntrue\n"))

    def test_expressions_equal_their_literals(self):
        # Every expression folds to the literal beside it, with the same type.
        cases = [
            ("4 * 1024", "4096"), ("(1 + 2) * 3", "9"), ("7 / 2", "3"), ("7 % 4", "3"),
            ("3 - 4", "0xffff_ffff_ffff_ffff"), ("0xffff_ffff_ffff_ffff + 2", "1"),
            ("1 << 65", "2"), ("256 >> 4", "16"), ("~0", "0xffff_ffff_ffff_ffff"),
            ("6 & 3", "2"), ("6 | 3", "7"), ("6 ^ 3", "5"), ("'a' + 1", "98"),
            ("1 +\n 2", "3"),
            ("3 > 2", "true"), ("3 <= 2", "false"), ("3 == 3", "true"), ("3 != 3", "false"),
            ("!true", "false"), ("true != false", "true"),
            ("1.5 + 2.0 * 2.0", "5.5"), ("-(1.5)", "-1.5"), ("3.0 / 2.0", "1.5"),
            ("1.0 < 2.0", "true"),
            ("i64(7) - 9", "-2"), ("i64(-9) / 2", "-4"), ("i64(-9) >> 1", "-5"), ("-2 < 1", "true"),
            ("u64(-1)", "0xffff_ffff_ffff_ffff"), ("f64(3)", "3.0"), ("u64(3.9)", "3"),
            ("i64(-2.5)", "-2"), ("base * 2 + step", "23"), ("-base", "-10"), ("i64(base)", "i64(10)"),
            ("Loan.Shared == picked", "true"), ("Loan.Shared != Loan.None", "true"),
            ("u64(Loan.Mutable)", "2"), ("u64(picked) + 1", "2"),
        ]
        head = LOAN + "const base = 10\nconst step = 3\nconst picked = Loan.Shared\n"
        self.same_assembly(*(
            (f"fn main() {{ print({literal}) }}",
             head + f"const value = {text}\nfn main() {{ print(value) }}")
            for text, literal in cases
        ))

    def test_uses_equal_literals_in_every_position(self):
        constants = {
            "maxDepth": "64", "pageBytes": "4096", "letter": "'v'", "mask": "0xff00",
            "verbose": "true", "quiet": "false", "ratio": "2.5", "title": '"São Jorge"',
        }
        helpers = """
struct Item { name: string, count: u64, open: bool }
fn signed(x: i64) -> i64 { return x }
fn depth() -> i64 { return maxDepth }
fn apply(f: scoped fn(u64) -> u64, x: u64) -> u64 { return f(x) }
fn look(x: u64) -> Result<u64> { return success(x) }
"""
        bodies = [
            "print(maxDepth)", "print(n + maxDepth)", "print(n / maxDepth)", "print(n << maxDepth)",
            "print(n & mask)", "print(~mask)", "print(-maxDepth)", "print(verbose)", "print(title)",
            "x = maxDepth\nx = x + 1\nprint(x)",
            "page = bytes(pageBytes)\npage[n] = letter\nprint(page[0])",
            "page = heap(pageBytes)\npage[maxDepth] = letter\nprint(page[n])",
            "row = [letter, 1, letter]\nprint(row[n])",
            "print(signed(maxDepth))", "x = i64(5)\nx = x + maxDepth\nprint(x)", "print(i64(maxDepth))",
            "if n > maxDepth && verbose { print(n) }", "if quiet { print(n) }",
            "while quiet { print(n) }", "if verbose { print(n) } else { print(2) }",
            "for i in 0..maxDepth { print(i) }", "for i in maxDepth..n { print(i) }",
            "print(ratio * f64(n))", "print(ratio)", "print(u64(ratio))",
            "print(title + text(n))", "label = title\nprint(label == title)",
            'print(contains(title, "Jorge"))',
            "item = Item(title, maxDepth, verbose)\nitem.count = pageBytes\nitem.name = title\nprint(item.count)",
            "print(apply(fn[n](x) { return x * maxDepth + n }, maxDepth))",
            "counts = dict()\ncounts[title] = maxDepth\nprint(counts[title])",
            "found = look(maxDepth)\nprint(found.value)",
        ]
        declared = "".join(f"const {name} = {value}\n" for name, value in constants.items())
        word = re.compile(r"\b(" + "|".join(constants) + r")\b")

        def variants(body):
            source = helpers + f"fn f(n: u64) {{\n{body}\n}}\nfn main() {{ f(1) }}\n"
            return (word.sub(lambda m: constants[m[1]], source), declared + source,
                    {"main": "import limits\n" + word.sub(r"limits.\1", source), "limits": declared})

        self.same_assembly(*map(variants, bodies))

    def test_strings_index_length_and_iteration(self):
        self.runs(("""
            const hex = "0123456789abcdef"
            const island = "São"
            fn digit(n: u64) -> u64 { return hex[n] }
            fn apply(f: scoped fn(u64) -> u64, n: u64) -> u64 { return f(n) }
            fn main() {
                print(hex.len)
                print(island.len)
                print(digit(10))
                print(hex[hex.len - 1])
                total = 0
                for byte in island { total = total + byte }
                print(total)
                same = 0
                for a in hex {
                    for b in hex { if a == b { same = same + 1 } }
                }
                print(same)
                print(apply(fn[](n) { return hex[n] + hex.len }, 1))
                print(apply(fn[](n) {
                    found = 0
                    for byte in hex { if byte == n { found = found + 1 } }
                    return found
                }, 'f'))
            }
        """, "16\n4\n97\n102\n552\n16\n65\n1\n"))
        self.stops("byte index out of bounds", """
            const hex = "0123456789abcdef"
            fn digit(n: u64) -> u64 { return hex[n] }
            fn main() { print(digit(16)) }
        """)

    def test_modules(self):
        limits = """
            const hex = "0123456789abcdef"
            const maxDepth = 64
            const pageBytes = 4 * 1024
            fn depth() -> u64 { return maxDepth }
        """
        self.runs(({"main": """
            import limits
            import other
            const maxDepth = 3
            const twice = limits.maxDepth * 2
            fn apply(f: scoped fn(u64) -> u64, n: u64) -> u64 { return f(n) }
            fn signed(n: i64) -> i64 { return n }
            fn main() {
                print(maxDepth)
                print(limits.maxDepth)
                print(limits.depth())
                print(twice)
                print(other.sum)
                page = bytes(limits.pageBytes)
                print(page.len)
                print(signed(limits.maxDepth))
                print(limits.hex.len)
                print(limits.hex)
                digits = limits.hex
                print(digits[11])
                for byte in digits { if byte == 'c' { print(byte) } }
                print(apply(fn[](n) { return n + limits.maxDepth }, 1))
            }
        """, "limits": limits, "other": "import limits\nconst sum = limits.maxDepth + limits.pageBytes\n"},
            "3\n64\n64\n128\n4160\n4096\n64\n16\n0123456789abcdef\n98\n99\n65\n"))
        # A module's constants need an import, and names stay in their module.
        self.rejects(
            ({"main": "import other\nfn main() { print(maxDepth) }", "limits": limits,
              "other": "import limits\nfn f() {}"}, "unknown_name"),
            ({"main": "import other\nconst maxDepth = 3\nfn main() {}", "other": f"fn f() {{ print({MARK}maxDepth) }}"},
             "unknown_name"),
        )

    def test_locals_keep_priority_over_a_module(self):
        # Before constants, only a local could precede a period here.
        self.runs(({"main": """
            import limits
            struct Range { low: u64, high: u64 }
            fn width(limits: Range) -> u64 { return limits.high - limits.low }
            fn main() {
                print(width(Range(limits.low(), 9)))
                limits = [4, 5]
                print(limits.len)
            }
        """, "limits": "const maxDepth = 64\nfn low() -> u64 { return 2 }"}, "7\n2\n"))

    def test_other_names_may_match(self):
        # Fields and cases have their own names. A module is its own scope.
        self.runs(({"main": """
            import limits
            const Shared = 5
            const count = 6
            enum Loan { None, Shared }
            struct Item { count: u64 }
            fn main() {
                item = Item(Shared)
                item.count = item.count + count
                print(item.count)
                match limits.pick(1) {
                    None { print("none") }
                    Shared { print(Shared) }
                }
                print(Loan.Shared == Loan.None)
            }
        """, "limits": "enum Loan { None, Shared }\nfn count() {}\nfn pick(n: u64) -> Loan { return Loan(n) }"},
            "11\n5\nfalse\n"))

    def test_chains_and_order(self):
        chain = "const c0 = 1\n" + "".join(f"const c{i} = c{i - 1} + 1\n" for i in range(1, 200))
        self.runs((chain + "fn main() { print(c199) }", "200\n"),
                  ("fn main() { print(late) }\nconst late = 8", "8\n"))
        self.rejects(
            (f"const first = {MARK}second\nconst second = 1", "constant_value"),
            (f"const first = 1 + {MARK}first", "constant_value"),
        )

    def test_unused_constants_are_checked(self):
        for tail in ("", "fn main() {}\n"):
            self.rejects(
                (f"fn f() -> u64 {{ return 1 }}\nconst bad = {MARK}f()\n" + tail, "constant_value"),
                (f"const bad = 1 / {MARK}0\n" + tail, "invalid_constant", "division by zero"),
                (f"const bad = 1 + {MARK}true\n" + tail, "type_mismatch", "expected u64, found bool"),
            )

    def test_buffer_length_limits(self):
        self.accepts("const most = 16_384\nfn f() { page = bytes(most) }",
                     "const none = 0\nfn f() { page = bytes(none) }")
        self.rejects((f"const most = 16_385\nfn f() {{ {MARK}page = bytes(most) }}", "buffer_limit"))

    def test_signed_context_keeps_literal_limits(self):
        head = "const top = 9_223_372_036_854_775_807\nconst over = 9_223_372_036_854_775_808\n"
        self.accepts(head + "fn f() -> i64 { return top }")
        self.rejects((head + f"fn f() -> i64 {{ return {MARK}over }}", "integer_overflow"))


class Enums(Case):
    def test_every_place_a_value_can_live(self):
        self.runs(("""
            enum Loan { None, Shared, Mutable }
            struct Slot { name: string, loan: Loan, uses: u64 }
            fn next(loan: Loan) -> Loan { return Loan((u64(loan) + 1) % Loan.len) }
            fn read(n: u64) -> Result<Loan> {
                if n >= Loan.len { return failure("unknown loan " + text(n)) }
                return success(Loan(n))
            }
            fn twice(f: fn(Loan) -> Loan, loan: Loan) -> Loan { return f(f(loan)) }
            fn visit(f: scoped fn(Loan) -> Loan, loan: Loan) -> Loan { return f(loan) }
            fn relay(n: u64) -> Result<Slot> {
                loan = read(n)?
                return success(Slot("slot " + text(n), loan, n))
            }
            fn main() {
                loan = Loan.None
                print(u64(loan))
                loan = Loan.Mutable
                print(u64(loan))
                loan = next(loan)
                print(loan == Loan.None)
                print(loan != Loan.None)
                print(u64(twice(next, Loan.None)))
                kept = Loan.Mutable
                print(u64(visit(fn[kept](loan) {
                    if loan == Loan.None { return kept }
                    return loan
                }, loan)))
                slot = relay(1)?
                copy = slot
                copy.loan = Loan.Mutable
                print(slot.name)
                print(u64(slot.loan) * 10 + u64(copy.loan))
                print(slot.loan == copy.loan)
                missing = read(3)
                print(missing.ok)
                print(missing.error)
                print(u64(missing.value))
                print(Loan.len)
            }
        """, "0\n2\ntrue\nfalse\n2\n2\nslot 1\n12\nfalse\nfalse\nunknown loan 3\n0\n3\n"))

    def test_modules(self):
        ownership = """
            enum Loan { None, Shared, Mutable }
            struct Slot { loan: Loan }
            fn first() -> Loan { return Loan.None }
            fn open(n: u64) -> Result<Loan> { return success(Loan(n)) }
            fn label(loan: Loan) -> string {
                match loan {
                    None { return "none" }
                    Shared { return "shared" }
                    Mutable { return "mutable" }
                }
            }
        """
        self.runs(({"main": """
            import ownership
            enum Loan { Short, Long }
            const usual = ownership.Loan.Shared
            struct Pair { ours: Loan, theirs: ownership.Loan }
            fn pick(n: u64) -> ownership.Loan { return ownership.Loan(n) }
            fn relay(n: u64) -> Result<ownership.Loan> { return ownership.open(n) }
            fn call(f: fn(ownership.Loan) -> string, loan: ownership.Loan) -> string { return f(loan) }
            fn main() {
                print(ownership.label(ownership.Loan.Mutable))
                print(ownership.label(usual))
                print(ownership.label(pick(0)))
                print(call(ownership.label, relay(1)?))
                print(ownership.Loan.len)
                print(Loan.len)
                pair = Pair(Loan.Long, ownership.first())
                print(u64(pair.ours) + u64(pair.theirs))
                slot = ownership.Slot(ownership.Loan.Shared)
                match slot.loan {
                    Shared { print("lent") }
                    None, Mutable { print("other") }
                }
            }
        """, "ownership": ownership}, "mutable\nshared\nnone\nshared\n3\n2\n1\nlent\n"))
        self.rejects(
            ({"main": "import ownership\nenum Loan { None, Shared, Mutable }\n"
              f"fn f() -> string {{ return ownership.label({MARK}Loan.None) }}", "ownership": ownership},
             "type_mismatch", "expected ownership.Loan, found Loan"),
            ({"main": f"import ownership\nfn f() {{ x = {MARK}ownership.Loan.Sharde }}", "ownership": ownership},
             "unknown_case", "has no case 'Sharde', it has None, Shared and Mutable"),
            ({"main": f"import ownership\nfn f() {{ x = {MARK}ownership.Loan }}", "ownership": ownership},
             "enum_value", "choose a case, such as ownership.Loan.None"),
            ({"main": f"import ownership\nfn f() {{ x = ownership.Loan({MARK}3) }}", "ownership": ownership},
             "invalid_constant", "number is not a case of this enum"),
        )

    def test_representation_matches_a_word(self):
        # The same functions over u64 give the reference calling convention.
        words = """
fn same(a: u64, loan: u64) -> u64 { return loan }
fn swap(loan: u64) -> u64 {
    if loan == 1 { return 2 }
    return same(3, loan)
}
fn lift(loan: u64) -> Result<u64> { return success(loan) }
fn number(loan: u64) -> u64 { return loan + 1 }
"""
        enums = LOAN + """
fn same(a: u64, loan: Loan) -> Loan { return loan }
fn swap(loan: Loan) -> Loan {
    if loan == Loan.Shared { return Loan.Mutable }
    return same(3, loan)
}
fn lift(loan: Loan) -> Result<Loan> { return success(loan) }
fn number(loan: Loan) -> u64 { return u64(loan) + 1 }
"""
        self.same_assembly((words, enums))

    def test_unknown_numbers_stop_the_program(self):
        message = "number is not a case of this enum"
        body = "fn f(n: u64) {\nloan = Loan(n)\nprint(u64(loan))\n}\n"
        self.runs(*((LOAN + body + f"fn main() {{ f({n}) }}", f"{n}\n") for n in range(3)))
        self.stops(
            message,
            LOAN + body + "fn main() { f(3) }",
            LOAN + body + "fn main() { f(18446744073709551615) }",
            LOAN + 'fn f(n: u64) -> Loan { return Loan(n) }\n'
            'fn main() { label = "held " + arg(9)\nloan = f(4 + label.len)\nprint(label) }',
            {"main": "import ownership\nfn f(n: u64) { loan = ownership.Loan(n)\nprint(u64(loan)) }\n"
             "fn main() { f(3) }", "ownership": LOAN},
        )

    def test_separators_and_limits(self):
        names = [f"c{i}" for i in range(257)]
        wide = "enum Wide { " + ", ".join(names[:256]) + " }\n"
        numbered = "".join(f"{name} {{ return {i * 3} }}\n" for i, name in enumerate(names[:256]))
        self.runs(
            ("enum One { Only }\nfn main() {\nprint(One.len)\nmatch One(0) {\nOnly { print(7) }\n}\n}", "1\n7\n"),
            ("enum Loan {\n    None\n    Shared, Mutable,\n    Gone,\n}\nfn main() { print(u64(Loan.Gone)) }", "3\n"),
            (wide + "fn f(w: Wide) -> u64 {\nmatch w {\n" + numbered + "}\n}\n"
             "fn main() {\nprint(Wide.len)\ntotal = 0\nfor i in 0..Wide.len { total = total + f(Wide(i)) }\n"
             "print(total)\nprint(f(Wide.c255))\nprint(f(Wide.c128))\n}", f"256\n{255 * 128 * 3}\n765\n384\n"),
        )
        self.rejects(
            (wide + f"fn f() {{ w = Wide({MARK}256) }}", "invalid_constant"),
            (f"enum {MARK}Wide {{ " + ", ".join(names) + " }", "enum_cases",
             "an enum needs between 1 and 256 cases"),
            (f"enum {MARK}Empty {{}}", "enum_cases", "an enum needs between 1 and 256 cases"),
            (wide + f"fn f(w: Wide) {{\n{MARK}match w {{\n" + "".join(f"{n} {{}}\n" for n in names[:255]) + "}\n}",
             "missing_case", "match on Wide must also handle c255"),
        )


class Matches(Case):
    def test_arms_choose_and_return(self):
        self.runs(("""
            enum Loan { None, Shared, Mutable }
            fn conflicts(prior: Loan, wantsMut: bool) -> bool {
                match prior {
                    None { return false }
                    Shared { return wantsMut }
                    Mutable { return true }
                }
            }
            fn name(loan: Loan) -> string {
                match loan {
                    Mutable { return "exclusive" }
                    else { return "other" }
                }
            }
            fn weight(loan: Loan) -> u64 {
                total = 1
                match loan {
                    None {}
                    Shared, Mutable { total = total + u64(loan) * 10 }
                }
                return total
            }
            fn main() {
                for i in 0..Loan.len {
                    loan = Loan(i)
                    print(conflicts(loan, true))
                    print(conflicts(loan, false))
                    print(name(loan))
                    print(weight(loan))
                }
            }
        """, "false\nfalse\nother\n1\ntrue\nfalse\nother\n11\ntrue\ntrue\nexclusive\n21\n"))

    def test_nested_loops_and_closures(self):
        self.runs(("""
            enum Move { Left, Right, Stay }
            enum Mode { Slow, Fast }
            fn step(move_: Move, mode: Mode, at: u64) -> u64 {
                match mode {
                    Fast {
                        match move_ {
                            Left { return at - 2 }
                            Right { return at + 2 }
                            Stay {}
                        }
                    }
                    Slow {
                        match move_ {
                            Left { return at - 1 }
                            Right { return at + 1 }
                            else {}
                        }
                    }
                }
                return at
            }
            fn each(f: scoped fn(Move) -> u64) -> u64 {
                total = 0
                for i in 0..Move.len { total = total * 100 + f(Move(i)) }
                return total
            }
            fn seek(limit: u64) -> u64 {
                at = 10
                turn = 0
                while true {
                    match Move(turn % 3) {
                        Left { at = at + 5 }
                        Right { at = at - 1 }
                        Stay { if at > limit { return at } }
                    }
                    turn = turn + 1
                }
                return 0
            }
            fn main() {
                print(step(Move.Left, Mode.Fast, 10) * 100 + step(Move.Right, Mode.Fast, 10))
                print(step(Move.Left, Mode.Slow, 10) * 100 + step(Move.Right, Mode.Slow, 10))
                print(step(Move.Stay, Mode.Slow, 10) * 100 + step(Move.Stay, Mode.Fast, 10))
                base = 30
                mode = Mode.Fast
                print(each(fn[base, mode](way) {
                    match way {
                        Left, Right { return step(way, mode, base) }
                        Stay { return base }
                    }
                }))
                print(seek(20))
                seen = 0
                data = [0, 2, 1, 2]
                for byte in data {
                    match Move(byte) {
                        Left { seen = seen + 1 }
                        Stay { seen = seen + 100 }
                        Right { seen = seen + 10 }
                    }
                }
                print(seen)
            }
        """, "812\n911\n1010\n283230\n22\n211\n"))

    def test_subjects_are_evaluated_once(self):
        self.runs(("""
            enum Loan { None, Shared, Mutable }
            struct Slot { loan: Loan, uses: u64 }
            fn pick(n: u64) -> Loan {
                print("pick")
                return Loan(n)
            }
            fn read(n: u64) -> Result<Loan> {
                print("read")
                if n >= Loan.len { return failure("unknown loan") }
                return success(Loan(n))
            }
            fn label(n: u64) -> Result {
                match read(n)? {
                    None { return success("none") }
                    Shared { return success("shared") }
                    Mutable { return success("mutable") }
                }
            }
            fn main() {
                match pick(2) {
                    None { print(0) }
                    Shared { print(1) }
                    Mutable { print(2) }
                }
                match (pick(1)) {
                    None { print(0) }
                    else { print("else") }
                }
                slot = Slot(Loan.Shared, 4)
                match slot.loan {
                    Shared {
                        slot.loan = Loan.Mutable
                        slot.uses = slot.uses + 1
                    }
                    Mutable { slot.uses = 90 }
                    None {}
                }
                print(slot.uses)
                match Loan.None {
                    None { print("constant") }
                    else { print("wrong") }
                }
                print(label(1)?)
                failed = label(7)
                print(failed.error)
            }
        """, "pick\n2\npick\nelse\n5\nconstant\nread\nshared\nread\nunknown loan\n"))

    def test_assembly_equals_an_if_chain(self):
        # With one case per arm, the last arm needs no test, like a final else.
        def pair(arms, chain, tail="return total"):
            shape = "{}fn f(v: {}, n: u64) -> u64 {{\ntotal = n\n{}\n{}\n}}\n"
            return (shape.format("", "u64", chain, tail),
                    shape.format(LOAN, "Loan", f"match v {{\n{arms}\n}}", tail))

        self.same_assembly(
            pair("None { return 5 }\nShared { return n }\nMutable { return 9 }",
                 "if v == 0 { return 5 } else if v == 1 { return n } else { return 9 }", ""),
            pair("None { return 5 }\nelse { return n }", "if v == 0 { return 5 } else { return n }", ""),
            pair("Mutable { total = 4 }\nNone { total = n * 3 }\nShared { total = 7 }",
                 "if v == 2 { total = 4 } else if v == 0 { total = n * 3 } else { total = 7 }"),
            pair("Shared { total = total + 1 }\nelse {}", "if v == 1 { total = total + 1 }"),
            pair("None {}\nShared { print(n) }\nMutable { print(1) }",
                 "if v == 0 {} else if v == 1 { print(n) } else { print(1) }"),
            pair("None { label = \"a\" + text(n)\nprint(label) }\nelse { print(n) }",
                 "if v == 0 { label = \"a\" + text(n)\nprint(label) } else { print(n) }"),
            pair("None {\nfor i in 0..n { total = total + i }\n}\nShared { return 2 }\nMutable {}",
                 "if v == 0 {\nfor i in 0..n { total = total + i }\n} else if v == 1 { return 2 }"),
        )

    def test_shared_arms_choose_like_an_or(self):
        # A shared arm branches once per case, while || combines two flags.
        # The instructions differ, so compare what each program prints.
        def pair(arms, chain, tail="return total"):
            shape = ("{}fn f(v: {}, n: u64) -> u64 {{\ntotal = n\n{}\n{}\n}}\n"
                     "fn main() {{\nfor i in 0..4 {{ print(f({}, 40)) }}\n}}\n")
            return (shape.format("", "u64", chain, tail, "i"),
                    shape.format("enum Loan { None, Shared, Mutable, Gone }\n", "Loan",
                                 f"match v {{\n{arms}\n}}", tail, "Loan(i)"))

        cases = [
            (pair("None, Shared { return 5 }\nMutable, Gone { return n }",
                  "if v == 0 || v == 1 { return 5 } else { return n }", ""), "5\n5\n40\n40\n"),
            (pair("Gone, None { total = total + 1 }\nMutable, Shared {}",
                  "if v == 3 || v == 0 { total = total + 1 }"), "41\n40\n40\n41\n"),
            (pair("Shared { total = 1 }\nNone, Gone, Mutable { total = total * 2 }",
                  "if v == 1 { total = 1 } else { total = total * 2 }"), "80\n1\n80\n80\n"),
            (pair("Mutable, None { return 7 }\nelse { total = total + u64(v) }",
                  "if v == 2 || v == 0 { return 7 } else { total = total + v }"), "7\n41\n7\n43\n"),
        ]
        self.runs(*((program, expected) for programs, expected in cases for program in programs))

    def test_missing_and_unreachable_returns(self):
        def f(arms, tail=""):
            return LOAN + f"fn {MARK}f(loan: Loan, n: u64) -> u64 {{\nmatch loan {{\n{arms}\n}}\n{tail}}}"

        self.accepts(
            f("None { return 1 }\nShared { return 2 }\nMutable { return 3 }"),
            f("None { return 1 }\nelse { return 2 }"),
            f("None { return 1 }\nelse { if n == 0 { return 2 } else { return 3 } }"),
            f("None { return 1 }\nShared {}\nMutable { return 3 }", "return 4\n"),
            LOAN + "fn f(loan: Loan) {\nmatch loan {\nNone { return }\nelse { return }\n}\n}",
        )
        self.rejects(
            (f("None { return 1 }\nShared { print(n) }\nMutable { return 3 }"), "missing_return"),
            (f("None { return 1 }\nShared {}\nMutable { return 3 }"), "missing_return"),
            (f("None { return 1 }\nelse { print(n) }"), "missing_return"),
            (f("None { return 1 }\nelse { if n == 0 { return 2 } }"), "missing_return"),
            (f("None { return 1 }\nelse {\nmatch loan {\nShared { return 2 }\nelse {}\n}\n}"), "missing_return"),
            (LOAN + "fn f(loan: Loan) -> u64 {\nmatch loan {\nNone { return 1 }\nelse { return 2 }\n}\n"
             f"{MARK}return 3\n}}", "unreachable", "unreachable statement after return"),
            (LOAN + "fn f(loan: Loan) -> u64 {\nmatch loan {\nNone {\nreturn 1\n"
             f"{MARK}print(2)\n}}\nelse {{ return 2 }}\n}}\n}}", "unreachable"),
        )

    def test_ownership_equals_an_if(self):
        # Each arm body gets the same verdict, position and message in an if.
        shape = ("fn fill(mut a: u8[], b: u8[]) {{ a[0] = b[0] }}\n"
                 "fn f(v: {}, n: u64) {{\ndata = heap(4)\nother = heap(4)\n"
                 "{} {{\n{}\n}}\nelse {{ print(n) }}{}\n{}\n}}\n")
        bodies = [
            ("data[0] = 1\nfill(mut data, other)\nfor b in data { print(b) }", "print(data[0])", None),
            ("for mut b in data { b = n }", "moved = move data\nprint(moved[0])", None),
            ("own = heap(n)\nmoved = move own\nprint(moved.len)", "own = heap(1)\nprint(own.len)", None),
            ("moved = move data", "", "move_scope"),
            ("data = heap(2)", "", "buffer_rebind"),
            ("copy = data", "", "buffer_copy"),
            ("fill(mut data, data)", "", "borrow_conflict"),
            ("for mut b in data { b = data[0] }", "", "borrow_conflict"),
            ("own = heap(n)\nmoved = move own\nprint(own[0])", "", "use_after_move"),
            ("local = 1", "print(local)", "unknown_name"),
            ("n = 2", "", "read_only"),
            ("", "moved = move data\nprint(data[0])", "use_after_move"),
            ("data[4] = 256", "", "invalid_constant"),
        ]
        programs = []
        for body, tail, _ in bodies:
            programs.append(shape.format("u64", "if v == 0", body, "", tail))
            programs.append(LOAN.strip() + " " + shape.format("Loan", "match v { None", body, " }", tail))
        results = [json.loads(result.stdout) for _, result in self.vela("check", programs, "--json")]
        for (body, tail, code), plain, arm in zip(bodies, results[::2], results[1::2]):
            with self.subTest(body=body, tail=tail):
                self.assertEqual(plain.get("code"), code)
                for reply in (plain, arm):
                    for row in [reply, *reply.get("diagnostics", [])]:
                        row.pop("file", None)
                self.assertEqual(arm, plain)

    def test_a_moved_buffer_stays_moved_inside_an_arm(self):
        head = LOAN + "fn f(loan: Loan) {\ndata = heap(4)\nmoved = move data\nmatch loan {\nNone {\n"
        self.accepts(head + "print(moved[0])\n}\nelse {}\n}\n}")
        self.rejects((head + f"print({MARK}data[0])\n}}\nelse {{}}\n}}\n}}", "use_after_move"))

    def test_cleanup_on_every_exit(self):
        # Freed pages stay inaccessible and nothing may remain at the end.
        source = """
            enum Step { Keep, Leave, Fail, Swap }
            fn attempt(n: u64) -> Result {
                if n > 100 { return failure("large " + text(n)) }
                return success("value " + text(n))
            }
            fn stamp(mut data: u8[], n: u64) { data[0] = n }
            fn walk(step: Step, n: u64) -> Result {
                outer = heap(8)
                label = "outer " + text(n)
                match step {
                    Keep {
                        inner = heap(n + 1)
                        inner[n] = label.len
                        stamp(mut outer, inner[n])
                        label = label + "!"
                    }
                    Leave {
                        scratch = heap(4)
                        note = label + text(scratch.len)
                        return success(note)
                    }
                    Fail {
                        value = attempt(n + 100)?
                        label = value
                    }
                    Swap {
                        raw = heap(2)
                        owned = move raw
                        owned[1] = 5
                        label = text(owned[1]) + label
                    }
                }
                return success(label + text(outer[0]))
            }
            fn build(step: Step, n: u64) -> u8[] {
                outer = heap(n)
                match step {
                    Keep { return move outer }
                    Leave {
                        fresh = heap(n + 10)
                        return move fresh
                    }
                    Fail { return heap(0) }
                    Swap { outer[0] = 9 }
                }
                return move outer
            }
            fn trial(which: u64) {
                for i in 0..12 {
                    step = Step((i + which) % Step.len)
                    result = walk(step, i)
                    if result.ok { print(result.value) } else { print(result.error) }
                    data = build(step, i + 1)
                    print(data.len)
                }
            }
        """

        def expected(which):
            for i in range(12):
                step = (i + which) % 4
                label = f"outer {i}"
                if step == 0:
                    yield f"{label}!{len(label)}"
                elif step == 1:
                    yield label + "4"
                elif step == 2:
                    yield "value 1000" if i == 0 else f"large {i + 100}"
                else:
                    yield f"5{label}0"
                yield str((i + 1, i + 11, 0, i + 1)[step])

        [(entry, result)] = self.vela("asm", [source])
        self.assertEqual(result.returncode, 0, result.stderr)
        asm = re.sub(r"\b_(malloc|calloc|free)\b", r"_track_\1", result.stdout)
        entry.with_name("trial.s").write_text(asm)
        entry.with_name("harness.c").write_text(HARNESS)
        subprocess.run(["clang", "trial.s", "harness.c", "-o", "trial"], cwd=entry.parent, check=True)
        for which in range(4):
            with self.subTest(which=which):
                p = subprocess.run([entry.with_name("trial"), str(which), "0"],
                                   capture_output=True, text=True, timeout=10)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertEqual(p.stdout.splitlines(), list(expected(which)))
                self.assertGreater(json.loads(p.stderr)["calloc"], 12)


class Diagnostics(Case):
    """Every row of the diagnostic table, with its position."""

    def test_match(self):
        def f(arms, subject="prior", mark=MARK):
            return LOAN + f"fn f(prior: Loan, n: u64) {{\n    {mark}match {subject} {{\n{arms}\n    }}\n}}"

        def inside(arms, subject="prior"):
            return f(arms, subject, "")

        self.rejects(
            (f("None {}"), "missing_case", "match on Loan must also handle Shared and Mutable"),
            (f("None {}\nMutable {}"), "missing_case", "match on Loan must also handle Shared"),
            (f(""), "missing_case", "match on Loan must also handle None, Shared and Mutable"),
            (inside(f"None {{}}\n{MARK}Sharde {{}}\nMutable {{}}"), "unknown_case",
             "'Loan' has no case 'Sharde', it has None, Shared and Mutable"),
            (inside(f"None, {MARK}Sharde {{}}\nelse {{}}"), "unknown_case", "'Sharde'"),
            (inside(f"None {{}}\nShared {{}}\n{MARK}None {{}}\nMutable {{}}"), "duplicate_case",
             "duplicate case 'None'"),
            (inside(f"None, Shared, {MARK}None {{}}\nelse {{}}"), "duplicate_case", "duplicate case 'None'"),
            (inside("None {}\nelse {}", f"{MARK}n"), "match_type", "match needs an enum, found u64"),
            (inside("None {}\nelse {}", f"n {MARK}== 1"), "match_type", "match needs an enum, found bool"),
            (inside("None {}\nelse {}", f'{MARK}"None"'), "match_type", "match needs an enum, found string"),
            (inside(f"{MARK}Loan.None {{}}\nelse {{}}"), "match_case", "name the case alone, without the enum"),
            (inside(f"None {{}}\nShared, Mutable {{}}\n{MARK}else {{}}"), "unreachable",
             "else never runs because every case has an arm"),
        )
        self.rejects(
            ("struct Slot { loan: Loan }\n" + LOAN +
             f"fn f(slot: Slot) {{\nmatch {MARK}slot {{\nelse {{}}\n}}\n}}", "match_type", "found Slot"),
            (LOAN + "fn read() -> Result<Loan> { return success(Loan.None) }\n"
             f"fn f() {{\nmatch {MARK}read() {{\nelse {{}}\n}}\n}}", "match_type", "found Result<Loan>"),
            ({"main": "import ownership\nfn f(loan: ownership.Loan) {\n"
              f"match loan {{\n{MARK}ownership.Loan.None {{}}\nelse {{}}\n}}\n}}", "ownership": LOAN}, "match_case"),
        )

    def test_match_grammar(self):
        # One arm per line, a body for each and else at the end.
        self.rejects(*(
            (LOAN + f"fn f(loan: Loan) {{\nmatch loan {{\n{arms}\n}}\n}}", "syntax_error")
            for arms in ("else {}\nNone {}", "None {}\nelse {}\nelse {}", "None {} else {}", "None {} Shared {}",
                         "None, {}\nelse {}", ", None {}\nelse {}", "None\nelse {}", "None return\nelse {}",
                         "None, else {}", "1 {}\nelse {}", "None Shared {}\nelse {}")
        ))
        self.rejects(
            (LOAN + "fn f(loan: Loan) {\nx = match loan {\nelse {}\n}\n}", "syntax_error"),
            (LOAN + "fn f(loan: Loan) {\nmatch loan {\nelse {}", "syntax_error"),
        )

    def test_values(self):
        def f(body, helpers="struct Slot { loan: Loan }\nenum Access { Read, Write }\n"):
            return LOAN + helpers + f"fn take(loan: Loan) {{}}\nfn f(loan: Loan, n: u64) {{\n{body}\n}}"

        self.rejects(
            (f(f"x = {MARK}Loan.Sharde"), "unknown_case",
             "'Loan' has no case 'Sharde', it has None, Shared and Mutable"),
            (f(f"take({MARK}Loan.none)"), "unknown_case", "'Loan' has no case 'none'"),
            (f(f"x = {MARK}Loan"), "enum_value", "choose a case, such as Loan.None"),
            (f(f"take({MARK}Loan)"), "enum_value", "choose a case, such as Loan.None"),
            (f(f"x = Loan({MARK}7)"), "invalid_constant", "number is not a case of this enum"),
            (f(f"x = Loan({MARK}3)"), "invalid_constant", "number is not a case of this enum"),
            (f(f"take({MARK}1)"), "type_mismatch", "expected Loan, found u64"),
            (f(f"take({MARK}Access.Read)"), "type_mismatch", "expected Loan, found Access"),
            (f(f"slot = Slot({MARK}2)"), "type_mismatch", "expected Loan, found u64"),
            (f(f"slot = Slot(loan)\nslot.loan = {MARK}2"), "type_mismatch", "expected Loan, found u64"),
            (f(f"if loan == {MARK}1 {{}}"), "type_mismatch", "expected Loan, found u64"),
            (f(f"if loan == {MARK}Access.Read {{}}"), "type_mismatch", "expected Loan, found Access"),
            (f(f"if n == {MARK}loan {{}}"), "type_mismatch", "expected u64, found Loan"),
            (f(f"x = {MARK}loan < Loan.Mutable"), "type_mismatch"),
            (f(f"x = {MARK}loan + 1"), "type_mismatch"),
            (f(f"x = n + {MARK}loan"), "type_mismatch", "expected u64, found Loan"),
            (f(f"if {MARK}loan {{}}"), "type_mismatch", "expected bool, found Loan"),
            (f(f"x = text({MARK}loan)"), "type_mismatch", "found Loan"),
            (f(f"{MARK}print(loan)"), "print_type", "print u64(value) or a string chosen with match"),
            (f(f"{MARK}print(Loan.None)"), "print_type", "print u64(value) or a string chosen with match"),
            (LOAN + f"fn f() -> Loan {{ return {MARK}1 }}", "type_mismatch", "expected Loan, found u64"),
            (LOAN + f"fn f() -> Result<Loan> {{ return success({MARK}1) }}", "type_mismatch", "expected Loan"),
            (LOAN + f"const wrong = 7\nfn f() {{ x = Loan({MARK}wrong) }}", "invalid_constant",
             "number is not a case of this enum"),
            (LOAN + f"extern fn take({MARK}loan: Loan)", "extern_type"),
            (LOAN + f"extern fn {MARK}pick() -> Loan", "extern_type"),
        )

    def test_constants(self):
        head = 'const maxDepth = 64\nconst hex = "0123"\n'
        run = "fn run(f: scoped fn(u64) -> u64) -> u64 { return f(1) }\n"
        limits = {"limits": head}
        self.rejects(
            (head + f"fn f() {{\n    {MARK}maxDepth = 3\n}}", "read_only",
             "'maxDepth' is a constant and cannot change"),
            (head + f"fn f() {{\n    {MARK}hex[0] = 1\n}}", "read_only", "'hex' is a constant and cannot change"),
            (head + f"fn f({MARK}maxDepth: u64) {{}}", "shadow",
             "'maxDepth' is already a constant, choose another name"),
            (head + f"fn f(n: u64, mut {MARK}hex: u8[]) {{}}", "shadow", "'hex' is already a constant"),
            (head + f"fn f() {{\n    {MARK}for maxDepth in 0..3 {{}}\n}}", "shadow",
             "'maxDepth' is already a constant, choose another name"),
            (head + f"fn f(data: u8[]) {{\n    {MARK}for hex in data {{}}\n}}", "shadow", "'hex' is already a constant"),
            (head + run + f"fn f() {{ x = run(fn[]({MARK}maxDepth) {{ return 1 }}) }}", "shadow"),
            (LOAN + f"fn f() {{\n    {MARK}Loan = 3\n}}", "shadow", "'Loan' is already", "choose another name"),
            (LOAN + f"fn f({MARK}Loan: u64) {{}}", "shadow", "'Loan' is already", "choose another name"),
            (head + run + f"fn f() {{ x = run(fn[{MARK}maxDepth](x) {{ return x }}) }}", "capture_type",
             "'maxDepth' is a constant, use it without a capture"),
            (f"fn f() {{\n    {MARK}const x = 1\n}}", "declaration_scope", "declare const outside functions, or write x = 1 for a local"),
            (f"fn f() {{\n    if true {{\n        {MARK}const x = 1\n    }}\n}}", "declaration_scope"),
            ({"main": f"import limits\nfn f() {{ x = {MARK}limits.maxDepht }}", **limits}, "unknown_name",
             "module 'limits' has no constant 'maxDepht'"),
            ({"main": f"import limits\nconst x = 1 + {MARK}limits.maxDepht", **limits}, "unknown_name",
             "module 'limits' has no constant 'maxDepht'"),
        )

    def test_constant_values(self):
        head = 'const yes = true\nconst hex = "0123"\nfn f(n: u64) -> u64 { return n }\n'
        self.rejects(*((head + "const value = " + text, "constant_value") for text in (
            f"{MARK}f(1)", f"1 + {MARK}f(1)", f"(1 + {MARK}f(1)) * 2", f"{MARK}text(3)", f"{MARK}heap(8)",
            f"u64({MARK}f(1))", f"yes {MARK}&& yes", f"yes {MARK}|| false", f'"a" {MARK}+ "b"', f"{MARK}[1, 2]",
            f"{MARK}fn[](x) {{ return x }}",
        )))
        # Ordinary arithmetic rules keep their own diagnostics.
        self.rejects(
            (f"const zero = 0\nconst value = 8 % {MARK}zero", "invalid_constant", "division by zero"),
            (f"const value = 1.0 / {MARK}0.0", "invalid_constant", "division by zero"),
            (f"const value = 1 + {MARK}1.5", "type_mismatch", "expected u64, found f64"),
            (f"const value = {MARK}18446744073709551616", "integer_overflow"),
        )

    def test_names(self):
        self.rejects(
            (LOAN + f"fn {MARK}Loan() {{}}", "duplicate", "'Loan' is already declared"),
            (LOAN + f"struct {MARK}Loan {{ a: u64 }}", "duplicate", "'Loan' is already declared"),
            (LOAN + f"enum {MARK}Loan {{ A }}", "duplicate", "'Loan' is already declared"),
            (LOAN + f"const {MARK}Loan = 1", "duplicate", "'Loan' is already declared"),
            (f"fn Loan() {{}}\nenum {MARK}Loan {{ A }}", "duplicate", "'Loan' is already declared"),
            (f"struct Loan {{ a: u64 }}\nenum {MARK}Loan {{ A }}", "duplicate", "'Loan' is already declared"),
            (f"const depth = 1\nfn {MARK}depth() {{}}", "duplicate", "'depth' is already declared"),
            (f"const depth = 1\nstruct {MARK}depth {{ a: u64 }}", "duplicate", "'depth' is already declared"),
            (f"const depth = 1\nconst {MARK}depth = 1", "duplicate", "'depth' is already declared"),
            (f"fn depth() {{}}\nconst {MARK}depth = 1", "duplicate", "'depth' is already declared"),
            ({"main": f"import depth\nconst {MARK}depth = 1", "depth": "fn f() {}"}, "duplicate",
             "'depth' is already declared"),
            ({"main": f"import depth\nenum {MARK}depth {{ A }}", "depth": "fn f() {}"}, "duplicate",
             "'depth' is already declared"),
            (f"const {MARK}text = 1", "reserved", "'text' is a built-in function"),
            (f"enum {MARK}print {{ A }}", "reserved", "'print' is a built-in function"),
            (f"const {MARK}len = 1", "reserved_field", "'len' is reserved for byte lengths"),
            (f"enum Loan {{ None, {MARK}len }}", "reserved_field", "'len' is reserved for byte lengths"),
            (f"enum Loan {{ None, Shared, {MARK}None }}", "duplicate_case", "duplicate case 'None'"),
        )

    def test_declaration_grammar(self):
        self.rejects(*((text, "syntax_error") for text in (
            "const", "const x", "const x =", "const x 1", "const = 1", "const x: u64 = 1", "const string = 1",
            "const x = 1 const y = 2", "const x = 1 fn f() {}", "const x = 1, 2", "const x = {}",
            "enum", "enum Loan", "enum Loan {", "enum Loan { None", "enum Loan { None Shared }",
            "enum Loan { None: u64 }", "enum Loan { None(u64) }", "enum Loan { None = 1 }", "enum Loan { , }",
            "enum Loan { string }", "enum { None }",
        )))
        self.rejects(("const x = 1\nimport limits", "import_order"), ("enum A { B }\nimport limits", "import_order"))

    def test_imported_files(self):
        entry = "import limits\nfn main() {}"
        self.rejects(*(({"main": entry, "limits": text}, code, *words) for text, code, *words in (
            (LOAN + "// São Miguel\nfn f(loan: Loan) {\n"
             f"    {MARK}match loan {{\n        None {{}}\n    }}\n}}", "missing_case",
             "must also handle Shared and Mutable"),
            (f"// ç\nfn f() -> u64 {{ return 1 }}\nconst bad = 1 + {MARK}f()", "constant_value"),
            (f"const depth = 1\nfn f() {{\n    {MARK}depth = 2\n}}", "read_only",
             "'depth' is a constant and cannot change"),
            (f"enum {MARK}Empty {{}}", "enum_cases"),
            (LOAN + f'fn f() {{ label = "🌊 é" {MARK}@ }}', "invalid_character"),
            (LOAN + f'fn f() {{ print("🌊 é" + text(u64({MARK}Loan.Gone))) }}', "unknown_case", "'Gone'"),
            (f"const depth = 1\nfn {MARK}depth() {{}}", "duplicate", "is already declared"),
        )))

    def test_misuse_never_reaches_code_generation(self):
        # The table has no row for these. Each still needs an ordinary error.
        head = LOAN + 'const maxDepth = 64\nconst hex = "0123"\nfn peek(mut data: u8[]) {}\n'
        bodies = [
            "Loan.None = 3", "Loan.None()", "print(Loan[0])", "x = Loan.None.len", "x = Loan()", "x = Loan(1, 2)",
            "x = Loan(true)", "x = Loan(mut 1)", "x = maxDepth.len", "x = maxDepth.size", "x = maxDepth()",
            "x = maxDepth[0]", "maxDepth.size = 1", "Loan.len = 1", "moved = move hex", "moved = move maxDepth",
            "peek(mut hex)", "for mut b in hex {}", "for b in maxDepth {}", "for b in Loan {}", "maxDepth", "Loan",
            "Loan.None", "match Loan {\nelse {}\n}", "data = bytes(hex)", "data = [1]\nmaxDepth = move data",
            "data = [1]\nLoan = move data", "maxDepth = [1]", "hex = heap(2)", "enum Inner { A }", "x = !Loan.None",
            "x = -loan", "x = loan?", "x = Loan.None && true", "loan = Loan.None", "push(mut hex, 1)",
        ]
        programs = [head + f"fn f(loan: Loan) {{\n{body}\n}}" for body in bodies]
        programs += [
            head + "const a = Loan", head + "const a = f", head + "const a = f()?\nfn f() -> Result { return failure(\"\") }",
            head + "const a = missing", head + "const a = missing.value", head + "const a = -hex", head + "const a = mut 1",
            head + "fn f() -> Loan[] {}", head + "fn f(mut loan: Loan) {}", head + "fn f() -> maxDepth { return 1 }",
            head + "fn f(a: maxDepth) {}", head + "struct S { a: maxDepth }", head + "fn f() -> u8[] { return move hex }",
            {"main": "import limits\nfn f() { x = limits.hex[0] }", "limits": head},
            {"main": "import limits\nfn f() { for b in limits.hex {} }", "limits": head},
            {"main": "import limits\nfn f() { limits.maxDepth = 1 }", "limits": head},
            {"main": "import limits\nfn f() { x = limits.maxDepth.len }", "limits": head},
            {"main": "import limits\nfn f() { x = limits.Loan.None.len }", "limits": head},
            {"main": "import limits\nfn f() { x = missing.Loan.None }", "limits": head},
            {"main": "import limits\nfn f(loan: limits.Lone) {}", "limits": head},
        ]
        for files, (_, result) in zip(programs, self.vela("check", programs, "--json")):
            with self.subTest(program=files):
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                reply = json.loads(result.stdout)
                self.assertFalse(reply["ok"])
                self.assertTrue(reply["code"] and reply["message"], reply)


class ContextualWords(Case):
    def test_match_as_a_function(self):
        self.runs(("""
            fn match(n: u64) -> Result<u64> {
                if n == 0 { return failure("none") }
                print("called")
                return success(n)
            }
            fn note(match: u64) { print(match) }
            fn main() {
                match(7)?
                match (6)?
                note(match(8)?)
                match = match(1)
                print(match.ok)
                match = match(2)
                print(match.value + 1)
            }
        """, "called\ncalled\ncalled\n8\ncalled\ntrue\ncalled\n3\n"), ("""
            fn match(n: u64) { print(n) }
            fn main() {
                match(1)
                match(2) // no block follows
                match (3)
                if true { match(4) }
                match((5))
            }
        """, "1\n2\n3\n4\n5\n"))

    def test_match_as_a_variable(self):
        self.runs(("""
            struct Flags { ok: bool, count: u64 }
            fn fill(mut match: u8[]) {
                match[0] = 4
                match [1] = 5
                for mut item in match { item = item + 1 }
            }
            fn give() -> u8[] {
                match = heap(3)
                match[2] = 8
                return move match
            }
            fn sum(match: u64) -> u64 {
                if match == 0 { return match }
                return match + sum(match - 1)
            }
            fn apply(f: scoped fn(u64) -> u64) -> u64 { return f(1) }
            fn loops() -> u64 {
                total = 0
                for match in 0..4 { total = total + match }
                return total
            }
            fn choose(match: bool) {
                if match { print("yes") }
                while match { return }
            }
            fn main() {
                data = [1, 2]
                match = move data
                match[0] = match[0] + 1
                print(match[0] * 10 + match.len)
                fill(mut match)
                print(match[0] * 10 + match[1])
                moved = give()
                print(moved[2])
                print(sum(4))
                print(loops())
                choose(true)
                flags()
            }
            fn flags() {
                match = Flags(false, 1)
                match.ok = true
                match.count = match.count + 1
                match .count = match.count * 5
                print(match.ok)
                print(match.count)
                count()
            }
            fn count() {
                match = 3
                match = match + 1
                print(apply(fn[match](x) { return match + x }))
                print(match-1)
            }
        """, "22\n56\n8\n10\n6\nyes\ntrue\n10\n5\n3\n"))

    def test_match_names_everything(self):
        self.runs(("""
            enum Word { const, enum, match }
            fn read(match: Word) -> u64 {
                match match {
                    const { return 1 }
                    enum { return 2 }
                    match { return 3 }
                }
            }
            fn again(match: Word) -> u64 {
                match (match) {
                    match, enum { return 5 }
                    const { return 4 }
                }
            }
            fn main() {
                print(read(Word.const) * 100 + read(Word.enum) * 10 + read(Word.match))
                match = Word.match
                print(again(match) * 10 + again(Word.const))
            }
        """, "123\n54\n"), ({"main": """
            import match
            fn main() {
                match.show(3)
                match match.first() {
                    A { match.show(match.limit) }
                    B {}
                }
            }
        """, "match": "const limit = 9\nenum Kind { A, B }\nfn first() -> Kind { return Kind.A }\n"
                      "fn show(n: u64) { print(n) }"}, "3\n9\n"), ("""
            struct match { ok: bool, count: u64 }
            fn main() {
                item = match(true, 4)
                match = match(false, item.count + 1)
                print(match.count)
            }
        """, "5\n"))

    def test_const_and_enum_as_names(self):
        self.runs(("""
            struct const { enum: u64, match: bool }
            fn enum(const: u64) -> u64 { return const + 1 }
            fn main() {
                const = const(3, true)
                const.enum = const.enum + 1
                print(const.enum)
                print(const.match)
                enum = enum(4)
                enum = enum + 1
                print(enum)
                more()
            }
            fn more() {
                const = [7, 8]
                const[0] = const[1]
                for enum in const { print(enum) }
            }
        """, "4\ntrue\n6\n8\n8\n"), ("""
            fn const(enum: u64) { print(enum) }
            fn main() {
                const(2)
                const (3)
            }
        """, "2\n3\n"), ("""
            const const = 3
            const enum = const + 1
            const match = enum * 2
            fn main() {
                print(match + enum + const)
            }
        """, "15\n"), ("""
            enum enum { const }
            struct Kind { const: enum }
            fn main() {
                kind = Kind(enum.const)
                match kind.const {
                    const { print(enum.len) }
                }
            }
        """, "1\n"))

    def test_a_block_after_the_parentheses_decides(self):
        # The block must begin on the closing parenthesis's line.
        self.rejects(
            (f"fn match(n: u64) {{}}\nfn f() {{\nmatch(1)\n{MARK}{{ return }}\n}}", "syntax_error"),
            (f"fn match(n: u64) {{}}\nfn f() {{\nmatch({MARK}1) {{\nelse {{}}\n}}\n}}", "match_type"),
            (f"fn f() {{\nmatch = 1\n{MARK}match\n}}", "unused"),
        )


class Libraries(Case):
    def test_only_names(self):
        files = "const maxDepth = 64\nenum Loan { None, Shared }\n"
        for text in (files, "const maxDepth = 64\n", "enum Loan { None }"):
            [(_, result)] = self.vela("check", [text], "--json")
            self.assertEqual((result.returncode, result.stdout), (0, '{"ok":true,"functions":0}\n'), result.stderr)
        self.assertEqual(set(self.symbols(files)), {"maxDepth", "Loan"})
        self.runs(({"main": "import limits\nfn main() { print(limits.maxDepth + u64(limits.Loan.Shared)) }",
                    "limits": files}, "65\n"))
        self.rejects(("", "empty"), ("// nothing here\n", "empty"))


class Index(Case):
    FILES = {
        "main": """
            import ownership
            const maxDepth = 64
            const doubled = maxDepth * 2
            const pageBytes = 4 * 1024
            const hex = "0123"
            const ratio = 2.5
            const low = -3
            const ready = true
            const usual = ownership.Loan.Shared
            fn depth() -> u64 { return doubled }
            fn nested() -> u64 { return depth() + hex.len }
            fn describe() -> string {
                match ownership.first() {
                    None { return "none" }
                    else { return "lent" }
                }
            }
            fn main() {
                print(nested())
                print(describe())
                page = bytes(pageBytes)
                print(ownership.weight(ownership.Slot(usual)))
            }
        """,
        "ownership": """
            enum Loan { None, Shared, Mutable }
            struct Slot { loan: Loan }
            fn first() -> Loan { return Loan.None }
            fn weight(slot: Slot) -> u64 {
                match slot.loan {
                    None { return 0 }
                    Shared, Mutable { return 1 }
                }
            }
            fn convert(n: u64) -> bool { return n < Loan.len && Loan(n) == Loan.Shared }
            fn unrelated() {}
        """,
    }

    def test_map(self):
        symbols = self.symbols(self.FILES)
        loan = symbols["ownership.Loan"]
        self.assertEqual((loan["kind"], loan["line"], loan["column"]), ("enum", 1, 6))
        self.assertEqual(Path(loan["file"]).name, "ownership.vel")
        self.assertEqual(loan["cases"], ["None", "Shared", "Mutable"])
        self.assertEqual(loan["signature"], "enum ownership.Loan { None, Shared, Mutable }")
        self.assertEqual(loan["used_by"], ["describe", "ownership.Slot", "ownership.convert", "ownership.first",
                                           "ownership.weight", "usual"])
        depth = symbols["maxDepth"]
        self.assertEqual({key: depth[key] for key in ("kind", "line", "column", "signature", "type", "value")},
                         {"kind": "const", "line": 2, "column": 7, "signature": "const maxDepth = 64",
                          "type": "u64", "value": "64"})
        self.assertEqual(depth["used_by"], ["doubled"])
        self.assertEqual(symbols["doubled"]["constants"], ["maxDepth"])
        self.assertEqual(symbols["doubled"]["used_by"], ["depth"])
        self.assertEqual(symbols["pageBytes"]["value"], "4096")
        self.assertEqual({name: symbols[name]["type"] for name in ("hex", "ratio", "low", "ready", "usual")},
                         {"hex": "string", "ratio": "f64", "low": "i64", "ready": "bool",
                          "usual": "ownership.Loan"})
        for name, item in symbols.items():
            with self.subTest(symbol=name):
                for key in ("calls", "callers", "builtins", "types", "used_by", "constants"):
                    self.assertIsInstance(item[key], list)
                if item["kind"] == "const" and item["type"] != "string":
                    self.assertEqual(item["signature"], f"const {name} = {item['value']}")
        self.assertEqual(symbols["hex"]["signature"], 'const hex = "0123"')
        self.assertEqual(symbols["main"]["constants"], ["pageBytes", "usual"])
        self.assertEqual(symbols["nested"]["constants"], ["hex"])
        self.assertEqual(symbols["ownership.unrelated"]["constants"], [])
        # A function that only matches still depends on the enum.
        self.assertEqual(symbols["describe"]["types"], ["ownership.Loan"])
        self.assertEqual(symbols["ownership.weight"]["types"], ["ownership.Loan", "ownership.Slot"])
        self.assertEqual(symbols["ownership.Slot"]["types"], ["ownership.Loan"])
        self.assertIn("ownership.Loan", symbols["ownership.convert"]["types"])
        self.assertEqual(symbols["ownership.convert"]["builtins"], [])

    def test_local_signature_and_text(self):
        files = "enum Loan { None\n Shared, Mutable }\nconst maxDepth = 64\nfn f(a: Loan) -> u64 { return maxDepth }"
        symbols = self.symbols(files)
        self.assertEqual(list(symbols), ["Loan", "maxDepth", "f"])
        self.assertEqual(symbols["Loan"]["signature"], "enum Loan { None, Shared, Mutable }")
        [(_, plain)] = self.vela("map", [files])
        self.assertEqual(plain.returncode, 0, plain.stderr)
        self.assertIn("main.vel:1:6  enum Loan { None, Shared, Mutable }\n", plain.stdout)
        self.assertIn("main.vel:3:7  const maxDepth = 64\n", plain.stdout)

    def test_agent_impact(self):
        entry = self.project(self.FILES)
        messages = [
            ("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                            "clientInfo": {"name": "tests", "version": "1"}}),
            *(("tools/call", {"name": "vela_symbol", "arguments": {"file": "main.vel", "symbol": symbol}})
              for symbol in ("maxDepth", "ownership.Loan", "pageBytes", "ownership.Lone")),
        ]
        lines = [json.dumps({"jsonrpc": "2.0", "id": i, "method": method, "params": params})
                 for i, (method, params) in enumerate(messages)]
        lines.insert(1, json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        result = subprocess.run([VELA, "agent", "--root", entry.parent], input="\n".join(lines) + "\n",
                                capture_output=True, encoding="utf-8", timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        replies = [json.loads(line)["result"] for line in result.stdout.splitlines()]
        depth, loan, page, unknown = (reply["structuredContent"] for reply in replies[1:])
        self.assertEqual(depth["symbol"]["value"], "64")
        self.assertEqual(depth["impact"], ["depth", "doubled", "main", "nested"])
        self.assertEqual(loan["symbol"]["cases"], ["None", "Shared", "Mutable"])
        self.assertEqual(loan["impact"], ["describe", "main", "ownership.Slot", "ownership.convert",
                                          "ownership.first", "ownership.weight", "usual"])
        self.assertEqual(page["impact"], ["main"])
        self.assertFalse(unknown["ok"])
        self.assertIn("ownership.Loan", unknown["suggestions"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
