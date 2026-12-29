"""Long lists, node density and positions beyond 16 bits."""
from itertools import product

SIZES = (0, 1, 2, 3, 4, 15, 16, 17, 63, 64, 65, 255, 256, 257, 1023, 1025)


def sources():
    for size in SIZES:
        numbers = [str(i) for i in range(size)]
        names = [f"n{i}" for i in range(size)]
        for comma in ("", ","):
            tail = comma if size else ""
            for opening, closing in (("f(", ")"), ("m.f(", ")"), ("dict(", ")"), ("[", "]")):
                yield f"fn f() {{ x = {opening}{', '.join(numbers)}{tail}{closing} }}"
            yield f"fn f() {{ x = f({', '.join('mut ' + n for n in names)}{tail}) }}"
            yield f"fn f() {{ x = fn[{', '.join(names)}{tail}](mut a) {{ return a }} }}"
            yield f"fn f() {{ x = fn[a]({', mut '.join(names)}{tail}) {{ return a }} }}"
            yield f"fn f({', '.join(n + ': u64' for n in names)}{tail}) {{}}"
            yield f"fn f(g: fn({', '.join('mut u8[]' for _ in names)}{tail}) -> bool) {{}}"
            yield f"struct T {{ {', '.join(n + ': m.R' for n in names)}{tail} }}"
            # No body follows, so the declaration itself has to pay for every
            # word that describes it.
            for ty in ("u64", "m.R", "Result<m.R>", "fn()", "scoped fn() -> void", "fn(u64,) -> m.R"):
                yield f"extern fn f({', '.join(n + ': ' + ty for n in names)}{tail})"
        yield "struct T {\n" + "\n".join(n + ": string" for n in names) + "\n}"
        yield "\n".join("import " + n for n in names) + "\nfn f() {}"
        yield "\n".join(f"fn {n}() {{ return {n} }}" for n in names)
        yield "\n".join(f"struct {n} {{ x: u64 }}\nextern fn {n}()" for n in names)
        # The error follows a long list that has already been built.
        yield f"fn f() {{ x = [{', '.join(numbers)} }}"
        yield f"fn f() {{ x = f({', '.join(numbers)} mut }}"
    # These have the most nodes per token. A writer that sizes its buffer
    # from the token count has to leave room for the statement nodes too.
    for line, size in product(("x", "0", "-x", "a?", "f()", "[]", "return", "x = y", "a + b", "-1?",
                               "!!!x", '""', "'a'", "true", "if x {}", "while x {}", "for v in x {}",
                               "for i in 0..x {}", "a[0] = x", "a.b = x", "a = move b", "return move x",
                               "return x", "if x {} else if y {} else {}", "fn[](){}", "fn[a](b){}",
                               "fn[](){ x }", 'm.f("\\n")', 'm . f ( "\\"" , "\\\\\\t" )'),
                              (1, 2, 7, 300, 3000)):
        yield "fn f() {\n" + (line + "\n") * size + "}"
    for size in (1, 2, 300):
        yield "fn f() { x }\n" * size
        yield "fn f() {}" * size
        yield "fn f(){x}" * size + "\nfn"
    # Offsets, names and strings that need more than 16 bits, or a page.
    for size in (254, 4096, 65534, 65535, 65536, 70000):
        yield "// " + "é" * size + "\nfn f(a: u64) { m.g(a, \"\\n\", b[a]) }"
        yield "// " + "x" * size + "\nfn f() { return @ }"
        word = "n" * size
        yield f"fn {word}({word}: {word}) {{ {word} = {word}.{word}({word}.{word}, {word}[{word}]) }}"
        yield f'fn f() {{ return "{word}" + "{word}\\n" + "\\t{word}" + {word} }}'
        yield f'fn f() {{ return "{word}\\q" }}'
        yield f'fn f() {{ return "{word}'
