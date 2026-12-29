"""Both sides of each recursion limit, alone and combined with the others."""
from itertools import product

# Each form adds one level of parsing depth. A chain adds height instead.
WRAPS = {
    "group": ("(", ")"), "call": ("f(", ")"), "method": ("m.f(", ")"), "cast": ("u64(", ")"),
    "array": ("[", "]"), "index": ("a[", "]"), "not": ("!", ""), "minus": ("-", ""),
    "invert": ("~", ""), "second": ("f(y, mut ", ", z)"), "right": ("(1 - ", ")"),
    "try": ("(", ")?"), "text": ('f("\\n", ', ")"),
}
LEAVES = ("x", "7", "1.5", "'a'", '"a"', '"\\t"', "true", "x.len", "x.y", "x[0]", "[]", "[x]", "f()", "f(x)",
          "m.f()", "m.f(x)", "u64(x)", "dict()", "-x", "x?", "(x)", "fn[](){}", "fn[a](b){ return a + -b * 2 }")
STATEMENTS = ("if x {", "while x {", "for i in 0..9 {", "for mut v in x {", "if x { y = 1 } else {")


def nest(before, text, after, depth):
    return before * depth + text + after * depth


def sources():
    for before, after in WRAPS.values():
        for depth in (*range(29, 35), *range(60, 67), 200):
            yield "fn f() { return " + nest(before, "x", after, depth) + " }"
        for depth in (31, 32, 62, 63, 64):
            # The level below the limit fails on what it contains, and an
            # unclosed one reports the missing delimiter or the end of file.
            for text in ("x + 1", "x?", "f()", "[]", "'\\q'", ")", "x y"):
                yield "fn f() { return " + nest(before, text, after, depth) + " }"
            yield "fn f() { return " + before * depth
            yield "fn f() { return " + before * depth + "x"
            yield "fn f() { return " + before * depth + "x" + after * (depth - 1) + " }"
    # Alternate two forms, so that a counter kept by only one path shows up.
    for (a, b) in product(WRAPS, repeat=2):
        for depth in (15, 16, 30, 31, 32, 33):
            before, after = WRAPS[a][0] + WRAPS[b][0], WRAPS[b][1] + WRAPS[a][1]
            yield "fn f() { return " + nest(before, "x", after, depth) + " }"
    # Chains grow the height of everything on their left. Vary where the
    # chain sits: before, inside or after a nested operand.
    for chain, depth in product((0, 1, 30, 31, 32, 33, 61, 62, 63, 64), (0, 1, 30, 31, 32, 62, 63)):
        deep = nest("(", "x", ")", depth)
        for text in ("1 + " * chain + deep, deep + " + 1" * chain, nest("(", "x" + " + 1" * chain, ")", depth),
                     "a * " + deep + " - 1" * chain, "f(" + "1 - " * chain + "2, " + deep + ")"):
            yield "fn f() { return " + text + " }"
    # Each kind of operand reports a height of its own. The next operator
    # adds one level and shows whether that height was right.
    for leaf, depth in product(LEAVES, (59, 60, 61, 62, 63)):
        for text in (leaf + " + 1", leaf + "?", leaf + "? + 1", "1 + " + leaf, "f(1, " + leaf + ") * 2"):
            yield "fn f() { return " + nest("(", text, ")", depth) + " }"
    # Precedence climbs through ten levels before it reaches the operand.
    climb = "a || b && c == d < e | f ^ g & h << i + j * k"
    for depth in (0, 1, 50, 51, 52, 53, 54, 55, 61, 62):
        yield "fn f() { return " + nest("(", climb, ")", depth) + " }"
        yield "fn f() { return " + nest("(", climb + "?", ")", depth) + " + 1 }"
    for head in STATEMENTS:
        for depth in (*range(44, 51), 300):
            for body in ("", "x", "return -x", "return move x", "a = 1", "a[0] = 1"):
                yield "fn f() { " + nest(head + " ", body, " }", depth) + " }"
            yield "fn f() { " + (head + "\n") * depth
            yield "fn f() { " + (head + "\n") * depth + "x" + "\n}" * (depth - 1)
        # A header is parsed before its block can exceed the limit.
        yield "fn f() { " + (head + " ") * 48 + "if ( {"
    # else-if chains deepen without a brace. End them at each possible place.
    for depth in (*range(44, 51), 300):
        chain = "if x {} else " * depth
        for tail in ("{}", "if y {}", "if y {} else {}", "", "x", "if", "{", "if y { z"):
            yield "fn f() { " + chain + tail + " }"
        yield "fn f() { " + "if x { y = 1 }\nelse\n" * depth + "{ z = 1 }\n}"
    # Reach both limits at once. The recursion here is as deep as it gets.
    for statements, depth in product((46, 47, 48), (62, 63, 64)):
        for before, after in (("(", ")"), ("f(", ")"), ("a[", "]"), ("-", "")):
            deep = nest(before, "x", after, depth)
            closure = nest(before, "fn[](){ " + nest("if x { ", "return " + deep, " }", statements) + " }",
                           after, depth)
            yield "fn f() { " + nest("while x { ", "return " + deep, " }", statements) + " }"
            yield "fn f() { " + nest("while x { ", "return " + closure, " }", statements) + " }"
    # A failure at the limit must not affect the next function or closure.
    yield "fn f() { x = " + "(" * 63 + "x" + ")" * 63 + "\n y = " + "!" * 63 + "x }\nfn g() { return f(x) }"
