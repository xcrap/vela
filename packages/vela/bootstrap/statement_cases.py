"""Blocks and statement decisions shared by the differential parser hosts."""
from itertools import product


def sources():
    for line, stmt in product(("", " ", "\n", "\r", "\r\n", "// café\n", "// no newline"),
                              ("return", "return 1", "return move x", "if ok {}", "while x {}",
                               "a = 1", "x", "for mut v in items {}")):
        yield "fn f() { " + stmt + line + " return }"
    for text in ("", "return", "return move x", "return\nmove x", "return move\nx",
                 "return // comment\r1", "return café", "return // EOF", "return move",
                 "if x {} else if y {} else {}", "if x {}\nelse\nif y { return }",
                 "if x {} else", "if x else {}", "else {}", "while x { if y { return } }",
                 "while {", "while x { a b }", "for v in items {}", "for mut i in 0..3 {}",
                 "for i in 0..3 { a[i] = i }", "for mut v in items { v = 1 }",
                 "for x in [] {}", "for x in y + z {}", "for x 0..3 {}", "for x in {}",
                 "x = move y", "x\n= 2", "x =\n 2", "a[1] = x", "a.field = f(x)",
                 "a + b = 1", "f() = 0", "x y", "fn[](x) { return x }",
                 "while x { break }", "while x { continue }", "for i in 0..3 { if i { break } continue }",
                 "break", "continue", "break x", "continue // café\n", "break = 1", "continue()",
                 "break\ncontinue", "for v in items { while x { break } continue }",
                 "breaker = 1", "continued = 2", "f(break)"):
        yield 'fn f() { label = "São"\n' + text + " }"
    for text in ("fn f()", "fn f() x", "fn f() {", "fn f() { x", "fn f() { return",
                 "fn f() { // EOF", "fn f() { if x { return 1 }", "fn f() { }}"):
        yield text
    # The target is an expression. Parentheses preserve its kind, .len
    # isn't a writable field and only a variable can consume a move.
    for left, tail in product(
        ("x", "(x)", "a.field", "(a.field)", "a[i + 1]", "(a[i])", "a.len",
         "f(x)", "a + b", "a?", "true", "[x]"),
        ("", " = 7", " = move src", " = move", " = move f()", " = move\nsrc",
         " =\nmove src", " =\n", "\n= 1", " // café\r\n= 1", " == 1", " = a = b"),
    ):
        yield 'fn f() { label = "São"\n' + left + tail + "\nreturn }"
    # Check that invalid loops use the start expression's position and
    # mutable ranges are rejected before parsing even a malformed end.
    for mut, start, tail in product(
        ("", "mut "),
        ("items", "(items)", "a.field", "a[i]", "x + 1", "f(x)", "2", "[]"),
        (" {}", " ..end {}", "\n.. \nend {}", " .. {}", " ..bad( {}", " ..end..more {}"),
    ):
        yield f'fn f() {{ label = "São"\nfor {mut}i in {start}{tail} }}'
    for text in ("for", "for mut", "for mut in items {}", "for mut i", "for i \n items {}",
                 "for i in", "for i in ..n {}", "for mut i in ..n {}", "for mut mut in xs {}",
                 "for mut\nx\nin\nxs { x = move other }", "for i in xs { for j in i..n {} }"):
        yield "fn f() { " + text + " }"
    # Statements at depth 47 are accepted and the next level is rejected,
    # including a chain of else-if clauses with no deeper braces.
    for depth in (0, 1, 45, 46, 47, 48, 49, 128):
        for keyword in ("if x", "while x", "for x in a", "for i in 0..1"):
            yield "fn f() {" + (keyword + " {") * depth + "return" + "}" * (depth + 1)
        yield "fn f() {" + "if x {} else " * depth + "if y {} }"
