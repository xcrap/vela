"""Constants, enums, match arms and three-part names for both parser hosts."""
from itertools import product
import re

# Tokens stand apart so that every boundary is a place to stop. Lines matter:
# a constant ends at its newline and an arm must start on a fresh one.
PROGRAM = """// ç⚓
const depth = - 64 + limits . most
const label = "São"
enum Loan { None , Shared
Mutable , }
fn f ( match : Loan , n : u64 ) -> bool {
match match {
None { return n == ownership . Loan . len }
Shared , Mutable {
match ( pick ( n ) ) {
match , const { enum = Loan . Shared }
else { match ( n ) }
}
}
}
}
"""


def body(text):
    return 'fn f() { label = "São"\n' + text + "\nreturn }"


def sources():
    # Only 'len' and the reserved words are unavailable as names.
    for word in ("x", "len", "length", "const", "enum", "match", "string", "fn", "else", "Result", "_", "true"):
        yield f"const {word} = 1"
        yield f"enum {word} {{ A }}"
        yield f"enum E {{ A, {word}, B }}"
        yield body(f"match x {{ {word} {{}} }}")
    for line, tail in product(("", " ", "\r", "\n", "\r\n", " // café\n", "// no newline"),
                              ("", "fn f() {}", "const y = 2", "enum E { A }", "import z")):
        yield "const x = 1" + line + tail
        yield "enum E { A }" + line + tail
    for line in ("", ",", ", ", " ", "\n", "\r", ",\n", ",,", "\n,", " // no newline", " // ç\r\n"):
        yield "enum E { A" + line + "B }"
        yield "enum E { A" + line + "}"
        yield body("match x { A {}" + line + "B {} }")
        yield body("match x { A" + line + "B {} }")
    for value in ("", "1 +\n 2", "\n1", "1\n+ 2", "(1\n+ 2)", "-1", "f(x)", '"é"', "'x'", "'é'", "a.b.c", "a.b\n.c",
                  "fn[](x) { return x }", "mut x", "move x", "[1]", "1 2", "1, 2", "= 1", "0x", "yes && no",
                  "match x { A {} }", "{}", "1 }"):
        yield "// ç⚓\nconst x = " + value
        yield "const x = " + value + "\nfn f() {}"
    for text in ("const", "const x", "const x 1", "const x: u64 = 1", "const x\n= 1", "const\nx = 1", "const = 1",
                 "enum", "enum E", "enum E\n{\nA\n}", "enum E {}", "enum E {,}", "enum E { A: u64 }", "enum E { A(x) }",
                 "enum E { A = 1 }", "enum E { A }}", "enum E.F { A }", "match x { A {} }", "mut const x = 1",
                 "extern const x = 1", "const x = 1\nimport y", "enum E { A }\nimport y", "import const\nconst x = 1"):
        yield text

    # Stop at each boundary, then leave out one token at a time.
    tokens = [match.span() for match in re.finditer(r"\S+", PROGRAM)]
    for start, end in tokens:
        yield PROGRAM[:end]
        yield PROGRAM[:start] + PROGRAM[end:]

    # match starts a statement only before a word or literal, or when a block
    # follows its closing parenthesis on the same line.
    subjects = ("", " x", "(x)", " (x)", "((x))", "(f(x), g(y))", "()", "(x)?", "(x) == y", "(x).a", "(x\n)", "(\nx)",
                " f(x)?", " a.b", " a[0]", " x == y", " -x", " !x", "[0]", " [x]", " 1", " 'c'", ' "{"', '("{")',
                " match", "(match)", " fn[](x) { return x }", " move x", " else", " true", ".a", ".f(x)",
                "\nx", "\n(x)", " // {\n(x)", "(x", "(")
    tails = ("", " {}", " { A {} }", "\n{ A {} }", " // ç\n{ A {} }", " { else {} }", " {", " = 1", " = move y")
    for subject, tail in product(subjects, tails):
        yield body("match" + subject + tail)
    for text in ("if match {}", "while match {}", "for match in xs {}", "for x in match {}", "x = match",
                 "x = match x {}", "x = match(x) {}", "x = move match", "return match", "return match x {}", "return move match",
                 "match = move match", "f(match x)", "g(fn[match](x) { match x { A {} } })", "match x { A {} } y = 1",
                 "match x { A {} }\nelse {}", "if x { match(x) } else { match x { A {} } }", "match(x) match(y)",
                 "const x = 1", "const = 1", "const", "const(x)", "const.a = 1", "const[0] = 1", "const\nx = 1",
                 "const 1", "const {", "if x { const y = 1 }", "x = const y", "enum E { A }", "enum = 1", "enum(x)",
                 "enum\nE", "let x = 1"):
        yield body(text)

    arms = ("A {}", "A, B {}", "A,\nB {}", "A\n, B {}", "A\n{}", "A, {}", ", A {}", "A B {}", "else {}", "else\n{}",
            "else, A {}", "A, else {}", "A.B {}", "a.A.B {}", "A\n.B {}", "A, B.C {}", "1 {}", "mut A {}", "(A) {}",
            "A => {}", "A: {}", "A", "A {", "A }", "A { return x }", "A { x = 1 y = 2 }",
            "A { match x { B {} } }", "A { match(x) }")
    for arm, tail in product(arms, ("", "\nB {}", " B {}", "\nelse {}", "\nelse {}\nB {}", ",")):
        yield body("match x { " + arm + tail + " }")

    # The dot of a third part must stay on the line outside delimiters.
    names = ("a.b.c", "a.b.len", "a.b.c(", "a.b.c(x)", "a.b.len(x)", "a.b\n.c", "a\n.b.c", "a.b.\nc", "a.b.c.d",
             "a.b.len.c", "a.len.b", "a.b.c[0]", "a.b[0]", "a.b(x).c", "a.b.c?", "a.b.fn", "a.b.1", "a.b.", "a.b..c",
             "a . b . c", "(a.b\n.c)", "(a\n.b\n.len)", "f(a.b\n.c, a.b.c)", "[a.b.c]", "x[a.b\n.c]", "-a.b.c",
             "a.b.c + a.b.len", "a.b // é\n.c")
    for name, form in product(names, ("x = {}", "{}", "{} = 1", "return {}", "if {} {{}}", "match {} {{ A {{}} }}",
                                      "for i in {} {{}}", "for i in {}..a.b.c {{}}")):
        yield body(form.format(name))
    for kind in ("a.b", "a.b.c", "a.", "Result<a.b>", "Result<a.b.c>", "fn(a.b) -> a.c", "a.b[]", "enum", "match"):
        yield f"fn f(x: {kind}) -> {kind} {{}}"
        yield f"struct S {{ x: {kind} }}"

    # An arm nests like any block. Depth 47 is accepted and the next is not.
    for depth, (start, end, levels) in product(range(45, 50), (
        ("match x { A {", "} }", 1), ("match (x) { else {", "} }", 1), ("match x { A {}\nB, C {", "} }", 1),
        ("if x { match x { A {", "} } }", 2), ("match x { A { for i in a {", "} } }", 2),
    )):
        whole, rest = divmod(depth, levels)
        yield "fn f() {" + "while y {" * rest + start * whole + " return " + end * whole + "}" * (rest + 1)
