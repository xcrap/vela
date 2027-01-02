"""Compile every example in docs/primer.md and check its list of built-ins."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
VELA = ROOT / "vela"
PAGE = ROOT / "docs/primer.md"
LIMIT = 9900
FILE = re.compile(r"^(fn|struct|import)\b", re.M)
FAILS = re.compile(r"vela error=([a-z_]+)")
SIGNATURE = re.compile(r"(\w+)\(([^)]*)\)(?: -> (\S+))?(?:  // .+)?")
# Placeholders the page uses for parameters that accept several types.
KINDS = {"value": ("string", "u64", "i64", "f64", "bool"), "number": ("u64", "i64", "f64"), "constant": ("256",)}
RETURNED = ("u8[]", "u64[]", "string", "bool", "u64", "i64", "f64", "Blob")

# The last line of each snippet uses the built-in. Add one entry per listed name.
CALLS = {
    "print": ["print(1)", 'print("a")', "print(true)", "print(-1)", "print(1.5)"],
    "text": ["print(text(1))", "print(text(-1))", "print(text(1.5))"],
    "fail": ['fail("stopped")'],
    "arg": ["print(arg(1))"],
    "readFile": ['print(readFile("/dev/stdin")?)'],
    "writeFile": ['writeFile("out.txt", "body")?'],
    "readBlob": ['data = readBlob("in.bin")?'],
    "writeBlob": ['bytesIn = [0, 255]\nwriteBlob("out.bin", freeze(bytesIn))?'],
    "files": ['print(files(".")?)'],
    "contains": ['print(contains("vela", "el"))'],
    "slice": ['print(slice("vela", 1, 3)?)'],
    "u64": ["print(u64(-1))", "print(u64(1.5))"],
    "i64": ["print(i64(1))", "print(i64(1.5))"],
    "f64": ["print(f64(1))", "print(f64(-1))"],
    "sqrt": ["print(sqrt(2.0))"],
    "floatBits": ["print(floatBits(1.5))"],
    "fromBits": ["print(fromBits(1))"],
    "heap": ["n = 4\ndata = heap(n)"],
    "bytes": ["data = bytes(256)"],
    "array": ["n = 4\nwords = array(n)"],
    "floats": ["n = 4\nvalues = floats(n)\nvalues[0] = 1.5"],
    "u32s": ["n = 4\nindices = u32s(n)\nindices[0] = u32(7)\nprint(u64(indices[0]))"],
    "f32s": ["n = 4\nsamples = f32s(n)\nsamples[0] = f32(1.5)\nprint(f64(samples[0]))"],
    "vector": ["v = vector()"],
    "byteVector": ["v = byteVector()"],
    "stringVector": ["v = stringVector()"],
    "push": ["v = vector()\npush(mut v, 1)", "v = byteVector()\npush(mut v, 'a')",
             'v = byteVector()\npush(mut v, "text")', 'v = stringVector()\npush(mut v, "text")'],
    "pop": ["v = vector()\nprint(pop(mut v))", 'v = stringVector()\nprint("" + pop(mut v))'],
    "sort": ["v = vector()\nsort(mut v)", "v = byteVector()\nsort(mut v)", "v = stringVector()\nsort(mut v)",
             "v = heap(4)\nsort(mut v)", "v = array(4)\nsort(mut v)"],
    "clear": ["v = vector()\nclear(mut v)", "v = byteVector()\nclear(mut v)", "v = stringVector()\nclear(mut v)"],
    "joinText": ['v = stringVector()\nprint(joinText(v, ", "))'],
    "dict": ["d = dict()"],
    "wordMap": ["d = wordMap()"],
    "hasKey": ['d = dict()\nprint(hasKey(d, "a"))', "d = wordMap()\nprint(hasKey(d, 1))"],
    "internKey": ['d = dict()\nprint(internKey(mut d, "a"))'],
    "keyAt": ["d = dict()\nprint(keyAt(d, 0))"],
    "valueAt": ["d = dict()\nprint(valueAt(d, 0))"],
    "freeze": ["data = heap(4)\nb = freeze(data)"],
    "snapshot": ["data = heap(4)\nb = snapshot(data, 0, 2)?"],
    "thaw": ["data = heap(4)\nb = freeze(data)\nc = thaw(b)"],
}


def fences(page):
    """Yield (line, info, body, adjacent). Adjacent fences have only blank lines between them."""
    start = info = None
    body, adjacent = [], False
    for number, line in enumerate(page.splitlines(), 1):
        if start is None and line.startswith("```"):
            start, info, body = number, line[3:].strip(), []
        elif start is not None and line.rstrip() == "```":
            yield start, info, "\n".join(body) + "\n", adjacent
            start, adjacent = None, True
        elif start is not None:
            body.append(line)
        elif line.strip():
            adjacent = False
    if start is not None:
        raise ValueError(f"line {start}: unclosed fence")


def parse(page):
    """Return ([line, source, error code, expected output], [lines of the built-ins block])."""
    examples, listings = [], []
    open_example = None
    for line, info, body, adjacent in fences(page):
        if info == "text" and adjacent and open_example:
            if open_example[2]:
                raise ValueError(f"line {line}: output after an example that must fail")
            open_example[3] = body
            open_example = None
        elif info == "text":
            listings.append(body.splitlines())
            open_example = None
        elif info == "vela" or FAILS.fullmatch(info):
            open_example = [line, body, info.partition("=")[2] or None, None]
            examples.append(open_example)
        else:
            raise ValueError(f"line {line}: unknown fence {info!r}")
    if len(listings) > 1:
        raise ValueError("expected a single built-ins block")
    return examples, listings[0] if listings else []


def source(text):
    return text if FILE.search(text) else "fn main() {\n" + text + "}\n"


class Primer(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="primer ", dir=ROOT / ".build")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def vela(self, command, text, *options):
        (self.root / "main.vel").write_text(source(text), encoding="utf-8")
        return subprocess.run([VELA, command, "main.vel", *options], cwd=self.root, encoding="utf-8",
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=60)

    def code(self, text, builtin=None):
        """Return None when the program compiles, otherwise its diagnostic code."""
        # Packed arrays postdate the legacy bootstrap driver. Check both the
        # example and the generated type probe with the compiler that ships them.
        packed = builtin in ("u32s", "f32s") and os.getenv("VELA_DRIVER") == "legacy"
        flags = ["--self-hosted"] if packed else []
        result = self.vela("check", text, *flags, "--json")
        reply = json.loads(result.stdout or result.stderr)
        self.assertEqual(reply["ok"], result.returncode == 0, reply)
        return None if reply["ok"] else reply["code"]

    def example_problems(self, page):
        try:
            examples, _ = parse(page)
        except ValueError as error:
            return [str(error)]
        problems = []
        for line, text, expected, output in examples:
            actual = self.code(text)
            if actual != expected:
                problems.append(f"line {line}: expected {expected or 'success'}, got {actual or 'success'}")
            elif output is not None:
                result = self.vela("run", text)
                if (result.returncode, result.stdout) != (0, output):
                    problems.append(f"line {line}: status {result.returncode}, printed {result.stdout!r}")
        return problems

    def listing_problems(self, page, calls):
        problems, names = [], []
        for line in parse(page)[1]:
            match = SIGNATURE.fullmatch(line)
            if not match:
                problems.append(f"unreadable signature: {line}")
                continue
            names.append(match[1])
            for snippet in calls.get(match[1], []):
                if code := self.code(snippet, match[1]):
                    problems.append(f"{match[1]}: {code} in {snippet!r}")
            problems += self.signature_problems(*match.groups())
        if len(names) != len(set(names)):
            problems.append("a built-in is listed twice")
        problems += [f"{name}: listed without a call in the table" for name in names if name not in calls]
        problems += [f"{name}: in the table but not listed" for name in calls if name not in names]
        return problems

    def signature_problems(self, name, inputs, output):
        """Forward parameters of the documented types to the built-in and use its result."""
        params = [p.strip().rsplit(": ", 1) for p in inputs.split(",") if p.strip()]
        kinds = next((KINDS[kind] for _, kind in params if kind in KINDS), (None,))
        problems = []
        for kind in kinds:
            declared, passed = [], []
            for label, ty in params:
                if ty == "constant":
                    passed.append(kind)
                    continue
                declared.append(f"{label}: {kind if ty in KINDS else ty}")
                passed.append(label)
            call = f"{name}({', '.join(passed)})"
            head = f"fn probe({', '.join(declared)})"
            if output is None:
                trials = [(f"{head} {{ {call} }}\n", None), (f"{head} {{ unused = {call} }}\n", "void_value")]
            elif (output in RETURNED or output.startswith("Result")) and "constant" not in inputs:
                trials = [(f"{head} -> {output} {{ return {call} }}\n", None)]
            else:
                # These values cannot leave a function, so borrow them instead.
                trials = [(f"fn use(item: {output}) {{}}\n{head} {{\nmade = {call}\nuse(made)\n}}\n", None)]
            for text, expected in trials:
                actual = self.code(text, name)
                if actual != expected:
                    problems.append(f"{name}: signature gives {actual or 'success'} for {text!r}")
        return problems

    def test_examples(self):
        page = PAGE.read_text(encoding="utf-8")
        self.assertEqual(self.example_problems(page), [])
        examples, listing = parse(page)
        self.assertGreaterEqual(sum(code is None for _, _, code, _ in examples), 4)
        self.assertGreaterEqual(sum(output is not None for *_, output in examples), 3)
        self.assertGreaterEqual(sum(code is not None for _, _, code, _ in examples), 5)
        self.assertGreaterEqual(len(listing), 30)

    def test_builtins(self):
        self.assertEqual(self.listing_problems(PAGE.read_text(encoding="utf-8"), CALLS), [])

    def test_member_access_codes(self):
        paragraph = next(p for p in PAGE.read_text(encoding="utf-8").split("\n\n") if "`p.name.len`" in p)
        forms = re.findall(r"`([^`]+)`", paragraph)
        self.assertEqual(forms, ["f().x", "v[0].len", "f()?.len", "p.name.len", "syntax_error", "nested_field"])
        self.assertIn("standalone compiler accepts", paragraph)
        self.assertIn("legacy compiler reports", paragraph)
        legacy = os.getenv("VELA_DRIVER") == "legacy"
        claims = dict.fromkeys(forms[:3], forms[4] if legacy else None)
        claims[forms[3]] = forms[5] if legacy else None
        for form, code in claims.items():
            output = "Result" if "?" in form else "P"
            made = 'success("a")' if "?" in form else 'P("a", 1)'
            text = ("struct P { name: string, x: u64 }\n" f"fn f() -> {output} {{ return {made} }}\n"
                    "fn main() {\np = P(\"a\", 1)\nv = stringVector()\npush(mut v, p.name)\n" f"print({form})\n}}\n")
            self.assertEqual(self.code(text), code, form)

    def test_page_stands_alone(self):
        page = PAGE.read_text(encoding="utf-8")
        self.assertLess(len(page.encode()), LIMIT)
        self.assertEqual(len(re.findall(r"^# ", page, re.M)), 1)
        self.assertTrue(page.startswith("# "))
        self.assertNotIn("](", page)
        self.assertIn("inside a function", page)

    def test_examples_report_mistakes(self):
        good = "```vela\nprint(3)\n```\n\n```text\n3\n```\n\n```vela error=arity\nprint(1, 2)\n```\n"
        self.assertEqual(self.example_problems(good), [])
        library = "```vela\nfn half(n: u64) -> u64 { return n / 2 }\n```\n"
        self.assertEqual(self.example_problems(library), [])
        cases = {
            "wrong code": good.replace("error=arity", "error=type_mismatch"),
            "compiles after all": good.replace("print(1, 2)", "print(1)"),
            "broken example": good.replace("print(3)", "let x = 3"),
            "wrong output": good.replace("```text\n3", "```text\n4"),
            "failed run": good.replace("print(3)", 'print(3)\nfail("late")'),
            "unknown vela fence": good.replace("vela error=arity", "vela fails=arity"),
            "empty code": good.replace("error=arity", "error="),
            "unlabelled fence": good.replace("```vela\n", "```\n"),
            "output after an error": good + "\n```text\n1\n```\n",
            "unclosed fence": good + "```vela\nprint(3)\n",
        }
        for name, page in cases.items():
            with self.subTest(name=name):
                self.assertNotEqual(page, good)
                self.assertEqual(len(self.example_problems(page)), 1)

    def test_builtins_report_mistakes(self):
        def check(*lines, **calls):
            return self.listing_problems("## Built-ins\n\n```text\n" + "\n".join(lines) + "\n```\n", calls)

        sqrt = {"sqrt": CALLS["sqrt"]}
        self.assertEqual(check("sqrt(x: f64) -> f64", **sqrt), [])
        for lines, calls in [
            (["sqrt(x: u64) -> f64"], sqrt),
            (["u32s(n: u64) -> f32[]"], {"u32s": CALLS["u32s"]}),
            (["f32s(n: u64) -> u32[]"], {"f32s": CALLS["f32s"]}),
            (["sqrt(x: f64) -> u64"], sqrt),
            (["sqrt(x: f64)"], sqrt),
            (["sqrt(x: f64) -> f64", "sqrt(x: f64) -> f64"], sqrt),
            (["sqrt x"], sqrt),
            (["sqrt(x: f64) -> f64"], {}),
            (["sqrt(x: f64) -> f64"], {**sqrt, "pop": CALLS["pop"]}),
            (["cbrt(x: f64) -> f64"], {"cbrt": ["print(cbrt(2.0))"]}),
            (["push(v: vector, x: u64)"], {"push": CALLS["push"]}),
        ]:
            with self.subTest(lines=lines, calls=calls):
                self.assertTrue(check(*lines, **calls))


if __name__ == "__main__":
    unittest.main(verbosity=2)
