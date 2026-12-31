"""Every remark of `vela explain`, with the source change that removes it.

A pair builds two programs that differ only by the suggested edit. The first
gives the remark. In the second the remark and its instructions are gone, and
both print the same results, including at the boundaries.

`Suggestions` follows every suggestion to the letter in about 2,100 generated
programs. VELA_EXPLAIN_SEEDS=8000 adds more random ones.
"""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import os
import re
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from native_case import NativeCase, VELA
import explain_apply

# The launcher looks for changed sources on every call. Thousands of calls in
# `Suggestions` go to the compiler that it has just built or selected.
BUILT = VELA.parent / ".build" / {"1": "vela-bootstrap", "2": "vela-stage2"}.get(os.environ.get("VELA_STAGE"), "vela")

# Empty, single and odd sizes, and both sides of the 64-step batches.
SIZES = [0, 1, 2, 7, 8, 9, 63, 64, 65, 129]
BYTES = "".join(f"""
    d{n} = bytes({n})
    for i in 0..{n} {{ d{n}[i] = (i * 37 + 200) & 255 }}
    print(work(d{n}, {n}))""" for n in SIZES if n)
WORDS = "".join(f"""
    d{n} = array({n})
    for i in 0..{n} {{ d{n}[i] = (i + 3) * 0x9e3779b97f4a7c15 }}
    print(work(d{n}, {n}))""" for n in SIZES if n)
EMPTY = """
    none = heap({n})
    print(work(none, {n}))"""
COUNTS = "".join(f"\n    print(work({n}))" for n in SIZES)
CHECK = r"b\.hs Ltrap"
# One pass of the fast loop covers 64 steps.
BATCH = r"sub x(\d+), x\1, #64\n"


def program(work, calls):
    return f"{work.strip()}\nfn main() {{{calls}\n}}\n"


class Case(NativeCase):
    maxDiff = None

    def explain(self, source, name="example.vel"):
        (self.base / name).write_text(source)
        report = json.loads(self.run_cmd(VELA, "explain", name, "--json").stdout)
        self.assertTrue(report["ok"])
        self.assertTrue(report["static"])
        return report

    def body(self, source, function):
        (self.base / "example.vel").write_text(source)
        text = self.run_cmd(VELA, "asm", "example.vel").stdout
        found = re.search(rf"^_?(?:vx_user\.)?{function}:\n(.*?)^    ret$", text, re.M | re.S)
        self.assertIsNotNone(found, function)
        return found[1]

    def output(self, source):
        return self.run_cmd(self.build(source)).stdout

    def fresh(self, name, source):
        path = self.base / f"{name}.vel"
        path.write_text(source)
        self.run_cmd(VELA, "build", path, "-o", self.base / name)
        return self.run_cmd(self.base / name).stdout

    def pair(self, code, before, edits, calls, gone, at, same=True, gained=False):
        """Apply the suggested `edits`. `at` is the source text under the remark.

        `gone` matches the instructions that disappear. A loop pass may keep the
        ordinary loop as its fallback, so there `gained` matches its new form.
        """
        function = "work"
        after = before
        for old, new in edits:
            self.assertIn(old, after)
            after = after.replace(old, new)
        first, second = program(before, calls), program(after, calls)
        remarks = [r for r in self.explain(first)["remarks"] if r["code"] == code]
        self.assertEqual(len(remarks), 1, remarks)
        remark = remarks[0]
        line = first.splitlines()[remark["line"] - 1]
        self.assertTrue(line[remark["column"] - 1:].startswith(at), (remark, line))
        self.assertEqual((remark["file"], remark["function"], remark["loop_depth"], remark["same_results"]),
                         ("example.vel", function, 1, same))
        self.assertTrue(remark["reason"] and remark["suggestion"])
        for text in (remark["reason"], remark["suggestion"]):
            self.assertNotRegex(text, r"(?i)faster|speed|\x01")
        self.assertEqual([r for r in self.explain(second)["remarks"] if r["code"] == code], [])
        has, lacks = (second, first) if gained else (first, second)
        self.assertRegex(self.body(has, function), gone)
        self.assertNotRegex(self.body(lacks, function), gone)
        with ThreadPoolExecutor(2) as pool:
            expected, result = pool.map(self.fresh, ("first", "second"), (first, second))
        self.assertGreater(len(expected.splitlines()), 1)
        self.assertEqual(result, expected)
        return remark


class Loops(Case):
    def test_bounds_check(self):
        fold = "fn work(data: u8[], n: u64) -> u64 {\n    total = 7\n    LOOP\n    return total\n}"
        element = ("for i in 0..data.len { total = (total * 31) ^ data[i] }",
                   "for x in data { total = (total * 31) ^ x }")
        remark = self.pair("bounds_check", fold.replace("LOOP", element[0]), [element],
                           EMPTY.format(n=0) + BYTES, CHECK, "i]")
        self.assertIn("i always stays below data.len", remark["reason"])
        self.assertIn("for x in data", remark["suggestion"])
        # A mutable walk writes through the element.
        self.pair("bounds_check", """
fn work(mut data: u8[], n: u64) -> u64 {
    last = n
    for i in 0..data.len {
        last = (last * 31 + 5) & 255
        data[i] = data[i] ^ last
    }
    return last
}
fn show(mut data: u8[], n: u64) -> u64 {
    total = work(mut data, n)
    for x in data { total = total * 31 + x }
    return total
}""",
                  [("for i in 0..data.len", "for mut x in data"), ("data[i] = data[i] ^ last", "x = x ^ last")],
                  (EMPTY.format(n=0) + BYTES).replace("work(", "show(mut "), CHECK, "i]")

    def test_bounds_check_with_another_bound(self):
        work = "fn work(data: u8[], n: u64) -> u64 {\n    total = 7\n    LOOP\n    return total\n}"
        edit = ("for i in 0..n { total = (total * 31) ^ data[i] }", "for x in data { total = (total * 31) ^ x }")
        before = work.replace("LOOP", edit[0])
        remark = self.pair("bounds_check", before, [edit], EMPTY.format(n=0) + BYTES, CHECK, "i]", same=False)
        self.assertIn("n may exceed data.len", remark["reason"])
        self.assertIn("the result changes", remark["suggestion"])
        # The remark says so because a longer range traps in the original.
        calls = "\n    d = bytes(4)\n    print(work(d, 5))"
        failed = self.run_cmd(self.build(program(before, calls)), status=70)
        self.assertIn("index out of bounds", failed.stderr)
        self.output(program(before.replace(*edit), calls))
        half, = self.explain(program(before.replace("0..n", "0..n / 2"), calls))["remarks"]
        self.assertIn("the end of the range may exceed data.len", half["reason"])
        self.assertIn("if n / 2 is always data.len, write", half["suggestion"])
        # A literal prefix is a real choice, so there is nothing to suggest.
        prefix = program(before.replace("0..n", "0..4"), calls)
        self.assertEqual(self.explain(prefix)["remarks"], [])

    def test_vector_loop(self):
        before = """
fn work(data: u64[], n: u64) -> u64 {
    total = 7
    i = 0
    while i < data.len {
        total = total + data[i]
        i = i + 1
    }
    return total ^ i
}"""
        remark = self.pair("vector_loop", before, [
            ("while i < data.len {", "for x in data {"), ("+ data[i]\n        i = i + 1", "+ x"),
            ("return total", "i = data.len\n    return total"),
        ], EMPTY.format(n=0).replace("heap", "array") + WORDS, CHECK, "while")
        self.assertIn("one vector sum", remark["reason"])
        self.assertIn("write `i = data.len` after the loop", remark["suggestion"])

        # Another bound hides the sum too, but the edit is only right for equal lengths.
        edit = ("for i in 0..n { total = total + data[i] }", "for x in data { total = total + x }")
        for kind, calls in (("u64[]", WORDS), ("byteVector", "".join(f"""
    v{n} = byteVector()
    for i in 0..{n} {{ push(mut v{n}, i) }}
    print(work(v{n}, {n}))""" for n in SIZES))):
            work = f"fn work(data: {kind}, n: u64) -> u64 {{\n    total = 7\n    {edit[0]}\n    return total\n}}"
            remark = self.pair("vector_loop", work, [edit], calls, CHECK, "for", same=False)
            self.assertIn("the result changes", remark["suggestion"])

    def test_while_loop(self):
        before = """
fn work(n: u64) -> u64 {
    x = 7
    i = 0
    while i < n {
        x = x * 0x5851f42d4c957f2d + 11
        i = i + 1
    }
    return x ^ i
}"""
        after = [("while i < n {", "for k in 0..n {"), ("        i = i + 1\n", ""),
                 ("return x", "i = n\n    return x")]
        self.pair("while_loop", before, after, COUNTS, BATCH, "while", gained=True)

    def test_constant_variable(self):
        before = """
fn work(n: u64) -> u64 {
    x = 7
    m = 0x5851f42d4c957f2d
    for i in 0..n { x = x * m + 11 }
    return x
}"""
        remark = self.pair("constant_variable", before, [("x * m", "x * 0x5851f42d4c957f2d")], COUNTS,
                           BATCH, "for", gained=True)
        self.assertIn("write 0x5851f42d4c957f2d in place of m", remark["suggestion"])
        # A top-level const is read as its literal.
        named = [("    m = 0x5851f42d4c957f2d\n", ""), ("\nfn work", "\nconst m = 0x5851f42d4c957f2d\nfn work")]
        self.pair("constant_variable", before, named, COUNTS, BATCH, "for", gained=True)
        # A variable that changes later is not a constant.
        changed = before.replace("    return x", "    m = 5\n    for i in 0..n { x = x * m + 11 }\n    return x")
        self.assertEqual(self.explain(program(changed, COUNTS))["remarks"], [])

    def test_constant_in_an_element_loop(self):
        before = """
fn work(data: u8[], n: u64) -> u64 {
    found = 0
    mark = 201
    for x in data { if x == mark { found = found + 1 } }
    return found * 1000 + n
}"""
        self.pair("constant_variable", before, [("== mark", "== 201")], EMPTY.format(n=0) + BYTES.replace("+ 200", "+ 201"),
                  r"\bcmeq\b", "for", gained=True)

    def test_constant_divisor(self):
        before = """
fn work(n: u64) -> u64 {
    total = 7
    m = 1000003
    for i in 0..n { total = (total * 31 + i) % m }
    return total
}"""
        self.pair("constant_variable", before, [("% m", "% 1000003")], COUNTS, r"udiv|cbz", "m }")
        self.pair("constant_variable", before.replace("1000003", "64"), [("% m", "% 64")], COUNTS, r"udiv|cbz", "m }")
        # A zero divisor must keep its trap, so it gets no remark.
        zero = program(before.replace("1000003", "0"), "\n    print(work(1))")
        self.assertEqual(self.explain(zero)["remarks"], [])
        self.run_cmd(self.build(zero), status=70)

    def test_power_of_two(self):
        before = """
fn work(n: u64) -> u64 {
    total = 0
    for i in 0..n { total = total + (i % 8) }
    return total
}"""
        # The repeating pattern is summed once and multiplied.
        self.pair("power_of_two", before, [("i % 8", "i & 7")], COUNTS, r"\bmadd\b", "for", gained=True)
        other = program(before.replace("% 8", "% 7"), COUNTS)
        self.assertEqual(self.explain(other)["remarks"], [])

    def test_repeated_read(self):
        before = """
fn work(data: u64[], n: u64) -> u64 {
    total = 7
    for i in 0..n { total = (total * 31) ^ data[n - 1] }
    return total
}"""
        remark = self.pair("repeated_read", before, [
            ("    for i", "    last = data[n - 1]\n    for i"), ("^ data[n - 1] }", "^ last }"),
        ], WORDS, r"(?s)L0_0:.*b\.hs Ltrap", "- 1]", same=False)
        self.assertIn("data[n - 1]", remark["reason"])
        # The warning is real: the edited program reads before an empty loop.
        calls = "\n    d = array(1)\n    print(work(d, 0))"
        self.assertEqual(self.output(program(before, calls)), "7\n")
        # A write to the buffer in the loop may change the element.
        written = before.replace("fn work(data", "fn work(mut data").replace(
            "^ data[n - 1] }", "^ data[n - 1]\n        data[i] = total }")
        self.assertNotIn("repeated_read", [r["code"] for r in self.explain(
            program(written, WORDS.replace("work(", "work(mut ")))["remarks"]])

    def test_repeated_read_that_hides_a_pass(self):
        before = """
fn work(data: u64[], n: u64) -> u64 {
    total = 7
    for i in 0..n / 4 {
        r = i * 4
        total = total * 31 + (data[r + 1] ^ data[0]) + data[r + 3]
        total = total ^ (data[r] + data[r + 2])
    }
    return total
}"""
        # Two reads fewer leave the pass too few accesses, so it stays unnamed.
        few = self.explain(program(before.replace("        total = total ^ (data[r] + data[r + 2])\n", ""), WORDS))
        self.assertNotIn("hides", few["remarks"][0]["reason"])
        # Lengths around whole rows, and a row that would leave the buffer.
        remark = self.pair("repeated_read", before, [
            ("    for i", "    first = data[0]\n    for i"), ("^ data[0])", "^ first)"),
        ], WORDS, r"add x(\d+), x\1, #32\n", "0]", same=False, gained=True)
        self.assertIn("also hides rows with one length test before the loop", remark["reason"])
        short = "\n    d = array(7)\n    print(work(d, 8))"
        for source in (before, before.replace("    for i", "    first = data[0]\n    for i").replace("^ data[0]", "^ first")):
            self.run_cmd(self.build(program(source, short)), status=70)

    def test_text_growth(self):
        before = """
fn work(n: u64) -> string {
    out = "é"
    for i in 0..n { out = out + "bc" }
    return out
}"""
        self.pair("text_growth", before, [
            ('    out = "é"', '    out = "é"\n    parts = stringVector()\n    push(mut parts, out)'),
            ('out = out + "bc" }', 'push(mut parts, "bc") }\n    out = joinText(parts, "")'),
        ], COUNTS, "bl _?vx_concat", 'out = out + "bc"')
        # Numbers join the text one piece at a time, in either order.
        for piece, parts in (('text(i) + ";"', ["text(i)", '";"']), ('";" + text(i)', ['";"', "text(i)"])):
            pushes = "\n        ".join(f"push(mut parts, {part})" for part in parts)
            self.pair("text_growth", before.replace('"bc"', piece), [
                ('    out = "é"', '    out = "é"\n    parts = stringVector()\n    push(mut parts, out)'),
                (f"out = out + {piece} }}", f'{pushes} }}\n    out = joinText(parts, "")'),
            ], COUNTS, "bl _?vx_(?:concat|append_num)", "out = out + ")
        # Two additions in one loop share one remark, at the first of them.
        twice = before.replace('"bc" }', '"bc"\n        if i > 3 { out = out + "d" } }')
        remark, = self.explain(program(twice, COUNTS))["remarks"]
        self.assertEqual((remark["code"], remark["line"]), ("text_growth", 3))
        self.assertIn("in 2 places", remark["reason"])
        # Reading the text inside the loop needs every intermediate value.
        reads = before.replace('"bc" }', '"bc"\n        print(out) }')
        self.assertEqual(self.explain(program(reads, COUNTS))["remarks"], [])

    def test_allocation(self):
        before = """
fn work(n: u64) -> u64 {
    total = 0
    for i in 0..n {
        items = vector()
        push(mut items, i)
        push(mut items, i + total)
        total = total + items[1]
    }
    return total
}"""
        self.pair("allocation", before, [
            ("    for i", "    items = vector()\n    for i"), ("        items = vector()", "        clear(mut items)"),
        ], COUNTS, r"(?s)L0_0:.*vx_vector_new|L0_0:.*vx_vector_drop.*b\.lo L0_0", "items")
        # A buffer needs its zeros again. A fixed size cannot stop the program.
        scratch = before.replace("vector()", "array(2)").replace(
            "push(mut items, i)", "items[0] = i").replace("push(mut items, i + total)", "items[1] = i + total")
        for size, same in (("2", True), ("n + 2", False)):
            remark = self.pair("allocation", scratch.replace("array(2)", f"array({size})"), [
                ("    for i", f"    items = array({size})\n    for i"),
                (f"        items = array({size})", "        for mut x in items { x = 0 }"),
            ], COUNTS, r"(?s)L0_0:.*bl _(?:calloc|free).*b\.lo L0_0", "items", same=same)
            self.assertEqual("even if the loop never runs" in remark["suggestion"], not same)


class Calls(Case):
    """One pair for each reason the inliner gives."""

    def refused(self, before, edits, calls, why, helper="help", **more):
        remark = self.pair("call_not_inlined", before, edits, calls, rf"bl _?(?:vx_user\.)?{helper}\n",
                           more.pop("at", helper), **more)
        self.assertIn(why, remark["reason"])
        return remark

    def test_logic(self):
        work = """
fn help(c: u64) -> bool { return c >= 'a' OP c <= 'm' }
fn work(n: u64) -> u64 {
    total = 7
    for i in 0..n { if help(i) { total = total * 31 + i } }
    return total
}"""
        both = work.replace("OP", "&&")
        self.refused(both, [("return c >= 'a' && c", "if !(c >= 'a') { return false }\n    return c")], COUNTS, "with &&")
        either = work.replace("OP", "||").replace("c >= 'a'", "c < 'a'").replace("c <= 'm'", "c > 'm'")
        self.refused(either, [("return c < 'a' || c", "if c < 'a' { return true }\n    return c")], COUNTS, "with ||")

    def test_reused_name(self):
        self.refused("""
fn help(seed: u64) -> u64 {
    n = seed * 0x9e3779b97f4a7c15
    n = (n ^ (n >> 30)) * 0xbf58476d1ce4e5b9
    return n ^ (n >> 31)
}
fn work(n: u64) -> u64 {
    total = 7
    for i in 0..n { total = total + help(i) }
    return total
}""", [("    n = (n ^ (n >> 30)) * 0xbf58476d1ce4e5b9\n    return n ^ (n >> 31)",
        "    m = (n ^ (n >> 30)) * 0xbf58476d1ce4e5b9\n    return m ^ (m >> 31)")], COUNTS, "same name twice")

    def test_length_and_shape(self):
        work = """
fn help(x: u64) -> u64 {
BODY}
fn work(n: u64) -> u64 {
    total = 7
    for i in 0..n { total = total + help(i) }
    return total
}"""
        long = "    a = x + 1\n    b = a * 3\n    c = b ^ x\n    d = c * 5\n    return d ^ a\n"
        self.refused(work.replace("BODY", long), [("    d = c * 5\n    return d ^ a", "    return (c * 5) ^ a")],
                     COUNTS, "more than three assignments", same=False)
        shape = "    if x == 0 { return 9 }\n    if x == 8 { return 5 }\n    return x * 3\n"
        self.refused(work.replace("BODY", shape), [
            ("total = total + help(i) }", """
        y = i * 3
        if i == 0 { y = 9 }
        if i == 8 { y = 5 }
        total = total + y }""")], COUNTS, "one `if", same=False)
        divide = "    return (x + 9) / (x + 1)\n"
        self.refused(work.replace("BODY", divide), [("total + help(i)", "total + (i + 9) / (i + 1)")],
                     COUNTS, "plain arithmetic", same=False)

    def test_operations(self):
        calls = EMPTY.format(n=0) + BYTES
        self.refused("""
fn help(mut d: u8[], i: u64) { d[i] = i & 127 }
fn work(mut data: u8[], n: u64) -> u64 {
    for i in 0..n { help(mut data, i) }
    total = 0
    for x in data { total = total * 31 + x }
    return total
}""", [("i: u64) { d[i] = i & 127 }", "i: u64) -> u64 {\n    d[i] = i & 127\n    return 0\n}")],
                     calls.replace("work(", "work(mut "), "returns nothing", at="help(")
        self.refused("""
fn help(d: u64[], i: u64) -> u64 { return d[i] ^ i }
fn work(data: u64[], n: u64) -> u64 {
    total = 7
    for i in 0..n { total = total * 31 + help(data, i) }
    return total
}""", [("help(data, i)", "(data[i] ^ i)")], WORDS, "reads or writes a u64[]", same=False)

    def test_other_values(self):
        self.refused("""
struct Point {
    x: u64
    y: u64
}
fn help(x: u64) -> Point { return Point(x + 1, x * 3) }
fn work(n: u64) -> u64 {
    total = 7
    for i in 0..n {
        p = help(i)
        total = total * 31 + (p.x ^ p.y)
    }
    return total
}""", [("p = help(i)", "p = Point(i + 1, i * 3)")], COUNTS, "values other than u64 and bool", same=False)

    def test_budget(self):
        steps = "".join(f"    t = (t ^ d[(t + {k}) & 7]) * 31\n" for k in range(8))
        warm = "".join(f"    total = total + help(data, {k})\n" for k in range(4))
        loop = "    for i in 0..n { total = total * 31 + help(data, i) }\n"
        before = f"""
fn help(d: u8[], i: u64) -> u64 {{
    t = i
{steps}    return t
}}
fn work(data: u8[], n: u64) -> u64 {{
    total = 7
{warm}{loop}    return total
}}"""
        remark = self.refused(before, [
            (loop, "    return rest(data, n, total)\n"), ("    return total\n}", "}\n"),
            ("fn work", "fn rest(data: u8[], n: u64, start: u64) -> u64 {\n    total = start\n" + loop
             + "    return total\n}\nfn work"),
        ], "".join(f"""
    d{n} = bytes(8)
    d{n}[{n % 8}] = {n + 1}
    print(work(d{n}, {n}))""" for n in SIZES), "limit of instructions", same=False)
        self.assertIn("function of its own", remark["suggestion"])

    def test_silent_calls(self):
        # Recursion, large bodies and calls outside loops give no remark.
        big = "".join(f"    a{k} = x * {k + 3} + {k}\n    if a{k} == 77 {{ return {k} }}\n" for k in range(30))
        source = f"""
fn deep(n: u64) -> u64 {{
    if n == 0 {{ return 1 }}
    return deep(n - 1) * 3 + 1
}}
fn big(x: u64) -> u64 {{
{big}    return a0
}}
fn once(c: u64) -> bool {{ return c > 3 && c < 9 }}
fn main() {{
    total = 0
    for i in 0..9 {{ total = total + deep(i) + big(i) }}
    print(total)
    print(once(total))
}}
"""
        self.assertEqual(self.explain(source)["remarks"], [])

    def test_one_remark_per_helper(self):
        source = """
fn help(c: u64) -> bool { return c > 3 && c < 9 }
fn main() {
    total = 0
    for i in 0..9 { if help(i) { total = total + 1 } }
    for i in 0..9 {
        for j in 0..9 { if help(i + j) { total = total + 1 } }
        if help(i * 2) { total = total + 1 }
    }
    print(total)
}
"""
        remark, = self.explain(source)["remarks"]
        self.assertEqual((remark["line"], remark["loop_depth"]), (7, 2))
        self.assertIn("2 more calls in loops stay too", remark["reason"])


class Suggestions(Case):
    """Follow each suggestion exactly as written and compare the output."""

    def follow(self, group, least, programs=None):
        root = self.base / group
        root.mkdir()
        version = self.run_cmd(VELA, "--version").stdout
        direct = BUILT.exists() and self.run_cmd(BUILT, "--version").stdout == version
        vela = BUILT if direct else VELA

        def attempt(job):
            k, source = job
            path = root / f"{k}.vel"

            def explain(text):
                path.write_text(text)
                done = subprocess.run([vela, "explain", path, "--json"], capture_output=True, text=True)
                if done.returncode:
                    raise ValueError(f"{done.stdout}{done.stderr}\n{text}")
                report = json.loads(done.stdout)
                self.assertEqual(report["omitted"], 0)
                return report["remarks"]
            first, found = explain_apply.attempt(explain, source)
            return first, [(source, remark, text) for remark, text in found]

        def compare(k):
            part = edited[k:k + 40]
            path = explain_apply.bundle(root / f"b{k}", [text for source, _, text in part for text in (source, text)])
            self.run_cmd(vela, "build", path, "-o", path.with_suffix(""))
            shown = re.split(r"(?m)^## \d+\n", self.run_cmd(path.with_suffix("")).stdout)[1:]
            self.assertEqual(len(shown), 2 * len(part))
            for (source, remark, text), old, new in zip(part, shown[::2], shown[1::2]):
                self.assertTrue(old)
                self.assertEqual(new, old, f"{remark and remark['suggestion']}\n{source}\n{text}")

        with ThreadPoolExecutor(4) as pool:
            done = list(pool.map(attempt, enumerate(programs or explain_apply.GROUPS[group]())))
            edited = [e for _, found in done for e in found]
            list(pool.map(compare, range(0, len(edited), 40)))
        # A check that silences a remark would otherwise pass here.
        count = Counter((r["code"], r["same_results"]) for first, _ in done for r in first)
        for key, n in least.items():
            self.assertGreaterEqual(count[key], n, key)

    def test_walks(self):
        self.follow("walks", {("bounds_check", True): 240, ("bounds_check", False): 180, ("vector_loop", True): 10})

    def test_names(self):
        self.follow("names", {("bounds_check", True): 8})

    def test_counts(self):
        self.follow("counts", {("while_loop", True): 30})

    def test_masks(self):
        self.follow("masks", {("power_of_two", True): 18})

    def test_literals(self):
        self.follow("literals", {("constant_variable", True): 140})

    def test_texts(self):
        self.follow("texts", {("text_growth", True): 40})

    def test_allocations(self):
        self.follow("allocations", {("allocation", True): 36, ("allocation", False): 20})

    def test_repeats(self):
        self.follow("repeats", {("repeated_read", False): 300})

    def test_places(self):
        self.follow("places", {("allocation", True): 5, ("text_growth", True): 3, ("repeated_read", False): 7})

    def test_helpers(self):
        self.follow("helpers", {("call_not_inlined", True): 34, ("call_not_inlined", False): 39})

    def test_random_programs(self):
        self.follow("wild", {("allocation", True): 40, ("text_growth", True): 30, ("repeated_read", False): 150},
                    explain_apply.wild(int(os.environ.get("VELA_EXPLAIN_SEEDS", 150))))

    def only(self, body, *codes, head="fn work(data: u8[], n: u64) -> u64"):
        remarks = self.explain(f"{head} {{\n{body}\n}}\n")["remarks"]
        self.assertEqual([r["code"] for r in remarks], list(codes), remarks)
        return remarks[0] if remarks else None

    def test_quoted_source(self):
        # A long piece or one with a control character is not repeated.
        for piece in ('"\x1b[31m"', '"a\tb"', '"a\u202eb"', '"' + "x" * 300 + '"', '"a" +\n            "b"'):
            remark = self.only(f'    out = ""\n    for i in 0..n {{ out = out + {piece} }}\n    return out', "text_growth", head="fn work(n: u64) -> string")
            self.assertIn("`push(mut parts, …)` in place of `out = out + …`", remark["suggestion"])
        self.only("    t = 0\n    for i in 0..n { t = t + (i" + " + 1" * 60 + ") % 8 }\n    return t")

    def test_reported_cases(self):
        # `%` binds tighter than `+`, and `&` binds looser.
        for text, old, new in (("t + i % 8", "i % 8", "(i & 7)"), ("t + i % 8 * 3", "i % 8", "(i & 7)"),
                               ("t + 3 * i % 8", "3 * i % 8", "(3 * i & 7)")):
            remark = self.only(f"    t = 0\n    for i in 0..n {{ t = {text} }}\n    return t", "power_of_two")
            self.assertIn(f"write `{new}` in place of `{old}`, with the parentheses", remark["suggestion"])
        # A text that starts again, or that an early return reads.
        for line in ('if c == 32 { word = "" } else { word = word + "x" }', 'if c == 32 { return word + "]" }\n        word = word + "x"'):
            self.only(f'    word = ""\n    for c in data {{\n        {line}\n    }}\n    return word', head="fn work(data: u8[]) -> string")
        # The loop already gives x a value.
        remark = self.only("    t = 1\n    for i in 0..data.len {\n        x = data[i]\n        x = x * 3\n        t = t * 31 + x\n    }\n    return t",
                           "bounds_check")
        self.assertIn("write `for item in data` in place of `for i in 0..data.len` and item in place of data[i]", remark["suggestion"])
        # A signed constant keeps its type.
        for value in ("i64(-3)", "i64(5)"):
            remark = self.only(f"    x = i64(7)\n    m = {value}\n    for i in 0..n {{ x = m * x + 11 }}\n    return x", "constant_variable",
                               head="fn work(n: u64) -> i64")
            self.assertIn(f"write {value} in place of m in this loop", remark["suggestion"])
            self.assertIn(f"write `const m = {value}` above `fn work`", remark["suggestion"])
        # A vector that the loop gives away, or whose name the function uses again.
        made = "    for i in 0..n {\n        v = vector()\n        push(mut v, i)\n        REST\n    }\n"
        self.only("    t = 0\n" + made.replace("REST", "w = move v\n        t = t + w[0]") + "    return t")
        self.only("    t = 0\n" + made.replace("REST", "t = t + v[0]") * 2 + "    return t")
        # A block that not every pass gets to.
        for body, words in (("if i == 5000 {\n            v = vector()\n            push(mut v, i)\n            t = t + v[0]\n        }", "every pass that gets here allocates"),
                            ("v = vector()\n        push(mut v, i)\n        t = t + v[0]", "every pass allocates")):
            remark = self.only(f"    t = 0\n    for i in 0..n {{\n        {body}\n    }}\n    return t", "allocation")
            self.assertTrue(remark["reason"].startswith(words), remark["reason"])
        remark = self.only("    t = 0\n    for c in 0..n { if t > 3 && data[n - 1] > t { t = t + 1 } }\n    return t", "repeated_read")
        self.assertTrue(remark["reason"].startswith("every pass that gets here checks"), remark["reason"])


class Report(Case):
    def test_order_cap_and_text(self):
        hot = "    for i in 0..data.len { total = (total * 31) ^ data[i] }\n"
        source = (
            "fn fold(data: u8[]) -> u64 {\n    total = 1\n" + hot * 9
            + "    for r in 0..3 { for i in 0..data.len { total = (total * 33) ^ data[i] } }\n"
            + '    return total\n}\nfn main() {\n    d = bytes(5)\n    note = "é"\n'
            + '    for i in 0..4 { note = note + "x" }\n'
            + "".join(f"    s{k} = 0\n    for i in 0..d.len {{ s{k} = (s{k} * 31) ^ d[i] }}\n" for k in range(4))
            + "    print(note)\n    print(fold(d) ^ s0 ^ s1 ^ s2 ^ s3)\n}\n"
        )
        report = self.explain(source)
        rows = [(r["loop_depth"], r["code"], r["line"]) for r in report["remarks"]]
        self.assertEqual(rows, [(2, "bounds_check", 12), (1, "text_growth", 18)]
                         + [(1, "bounds_check", k) for k in range(3, 12)] + [(1, "bounds_check", 20)])
        self.assertEqual(report["omitted"], 3)
        self.assertIn("not a profile", report["notice"])
        self.assertEqual(set(report), {"ok", "file", "static", "notice", "remarks", "omitted"})
        self.assertEqual(set(report["remarks"][0]), {
            "code", "file", "line", "column", "function", "loop_depth", "reason", "suggestion", "same_results"})
        text = self.run_cmd(VELA, "explain", "example.vel").stdout
        self.assertTrue(text.startswith("example.vel:12:72  [bounds_check] data[i] is checked"), text)
        self.assertEqual(text.count("\n"), 12 * 2 + 2)
        self.assertIn("3 more", text)

    def test_loop_depth_counts_callers_and_inlined_functions(self):
        source = """
fn fold(data: u8[]) -> u64 {
    total = 1
    for i in 0..data.len { total = (total * 31) ^ data[i] }
    return total
}
fn unused(data: u8[]) -> u64 {
    total = 1
    for i in 0..data.len { total = (total * 37) ^ data[i] }
    return total
}
fn main() {
    d = bytes(5)
    total = 0
    for i in 0..3 { for j in 0..3 { total = total + fold(d) } }
    print(total)
}
"""
        # The inliner removes every call of fold, but its loop still runs.
        self.assertNotIn("bl _fold", self.body(source, "main"))
        remark, = self.explain(source)["remarks"]
        self.assertEqual((remark["function"], remark["loop_depth"], remark["line"]), ("fold", 3, 4))
        # Without main every function is part of the report.
        library = source.split("fn main")[0]
        self.assertEqual([r["function"] for r in self.explain(library)["remarks"]], ["fold", "unused"])

    def test_hostile_names(self):
        # Text output replaces what could steer a terminal. JSON stays exact.
        loop = "fn work(data: u8[]) -> u64 {\n    t = 1\n    for i in 0..data.len { t = t * 31 ^ data[i] }\n    return t\n}\n"
        folder = self.base / "a\x1b[31m\u202eb"
        folder.mkdir()
        (folder / "part.vel").write_text(loop)
        (folder / "main.vel").write_text("import part\nfn main() {\n    d = bytes(5)\n    print(part.work(d))\n}\n")
        for name, source in ((f"{folder.name}/main.vel", None), ("x\x1b]0;t\x07\ny\x9b.vel", loop), ("e\x1b[2J.vel", "fn main() { print(1) }\n")):
            if source:
                (self.base / name).write_text(source)
            text = self.run_cmd(VELA, "explain", name).stdout
            self.assertNotRegex(text, r"[\x00-\x09\x0b-\x1f\x7f-\x9f\u202a-\u202e]")
            self.assertIn("\ufffd", text)
            # A remark takes two lines and the notice one, whatever the name holds.
            self.assertEqual(len(text.splitlines()), 2 if "No remarks" in text else 3, text)
            report = json.loads(self.run_cmd(VELA, "explain", name, "--json").stdout)
            self.assertEqual(report["file"], name)
            for remark in report["remarks"]:
                self.assertTrue(remark["file"].endswith(f"{folder.name}/part.vel" if source is None else name), remark["file"])

    def test_module_paths_and_columns(self):
        (self.base / "fold.vel").write_text(
            'fn run(data: u8[]) -> u64 {\n    total = 1\n'
            '    for i in 0..data.len { if "é" == "é" { total = (total * 31) ^ data[i] } }\n    return total\n}\n')
        report = self.explain('import fold\nfn main() {\n    d = bytes(5)\n    print(fold.run(d))\n}\n')
        remark, = report["remarks"]
        self.assertTrue(remark["file"].endswith("fold.vel"))
        self.assertEqual((remark["line"], remark["function"]), (3, "fold.run"))
        line = (self.base / "fold.vel").read_text().splitlines()[2]
        self.assertTrue(line[remark["column"] - 1:].startswith("i] }"))

    def test_loops_that_passes_replaced_are_silent(self):
        source = """
fn main() {
    d = bytes(9)
    w = array(9)
    total = 0
    for x in d { total = total + x }
    for x in w { total = total + x }
    for i in 0..w.len { total = total + w[i] }
    for i in 0..500 { total = total * 0x5851f42d4c957f2d + 11 }
    n = 0
    while n < total { n = n * 2 + 1 }
    print(total + n)
}
"""
        self.assertEqual(self.explain(source)["remarks"], [])
        text = self.run_cmd(VELA, "explain", "example.vel").stdout
        self.assertTrue(text.startswith("No remarks for example.vel.\n"))

    def test_loops_no_suggestion_fits_are_silent(self):
        # Other steps and starts, a changed counter, bound, divisor or element,
        # an index with a second use, a text that is read and an early return.
        source = """
fn step2(data: u8[]) -> u64 {
    t = 1
    i = 0
    while i < data.len {
        t = (t * 31) ^ data[i]
        i = i + 2
    }
    return t
}
fn late(data: u8[]) -> u64 {
    t = 1
    i = 3
    while i < data.len {
        t = (t * 31) ^ data[i]
        i = i + 1
    }
    return t
}
fn twice(data: u8[], c: u64) -> u64 {
    t = 1
    i = 0
    while i < data.len {
        t = (t * 31) ^ data[i]
        if t == c { i = i + 1 }
        i = i + 1
    }
    return t
}
fn maybe(data: u8[], c: u64) -> u64 {
    t = 1
    i = 0
    if c > 3 { i = 2 }
    while i < data.len {
        t = (t * 31) ^ data[i]
        i = i + 1
    }
    return t
}
fn grows(n: u64) -> u64 {
    v = vector()
    push(mut v, 1)
    t = 1
    for i in 0..v.len {
        t = (t * 31) ^ v[i]
        push(mut v, t)
    }
    i = 0
    while i < v.len {
        if v.len < n { push(mut v, i) }
        t = (t * 31) ^ v[i]
        i = i + 1
    }
    return t
}
fn uses(data: u8[]) -> u64 {
    t = 1
    for i in 0..data.len { t = (t * 31) ^ (data[i] + i) }
    return t
}
fn text2(s: string) -> string {
    s2 = s
    for i in 0..s.len {
        s2 = s2 + "x"
        if s2 == "axx" { return s2 }
    }
    return s2
}
fn swapped(mut a: u64[], n: u64) -> u64 {
    t = 1
    for i in 0..n {
        t = t * 31 + a[0]
        a[i] = t
    }
    return t
}
fn changing(n: u64) -> u64 {
    m = 7
    t = 1
    for i in 0..n {
        t = (t * 31 + i) % m
        m = m + 1
    }
    return t
}
fn early(data: u64[], n: u64) -> u64 {
    t = 1
    for i in 0..n {
        if i >= data.len { return t }
        t = t * 31 + data[i]
    }
    return t
}
"""
        self.assertEqual(self.explain(source)["remarks"], [])

    def test_guide(self):
        root = Path(__file__).resolve().parents[3]
        guide = (root / "docs/explain.md").read_text()
        standalone, legacy = guide.split("## Legacy optimizer\n")
        # Each example belongs to a different optimizer. Only the legacy
        # section promises the full text report and the table of codes.
        fold = re.search(r"```vela\n(.*?)```", standalone, re.S)[1]
        (self.base / "fold.vel").write_text(fold)
        report = json.loads(self.run_cmd(VELA, "explain", "fold.vel", "--self-hosted", "--json").stdout)
        self.assertEqual([(r["function"], r["code"]) for r in report["remarks"]], [("fold", "bounds_check")])
        source = re.search(r"```vela\n(.*?)```", legacy, re.S)[1]
        output = re.search(r"```text\n(.*?)```", legacy, re.S)[1]
        (self.base / "report.vel").write_text(source)
        self.assertEqual(self.run_cmd("env", "VELA_DRIVER=legacy", VELA, "explain", "report.vel").stdout, output)
        # The table lists every code in the order that breaks ties.
        report = (root / "packages/vela/src/explain.rs").read_text()
        self.assertEqual(re.findall(r"^\| `(\w+)`", legacy, re.M), re.findall(r'Self::\w+ => "(\w+)"', report))

    def test_bad_input(self):
        (self.base / "bad.vel").write_text("fn main() { print(missing) }\n")
        checked = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
        failed = self.run_cmd(VELA, "explain", "bad.vel", "--json", status=1)
        self.assertEqual((failed.stdout, failed.stderr), (checked.stdout, checked.stderr))
        self.assertFalse(json.loads(failed.stdout)["ok"])
        self.run_cmd(VELA, "explain", "absent.vel", status=1)
        usage = self.run_cmd(VELA, "explain", "bad.vel", "--fast", status=1).stderr
        self.assertIn("invalid options for 'explain'", usage)
        self.assertIn("vela explain FILE [--json]", self.run_cmd(VELA, "--help").stdout)


if __name__ == "__main__":
    unittest.main()
