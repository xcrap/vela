"""Call, array and index grammar shared by the differential parser hosts."""


def sources():
    for opening, closing in (("f(", ")"), ("pkg.f(", ")"), ("u64(", ")"),
                             ("[", "]"), ("buf[", "]")):
        for body in ("", "x", "mut x", "mut", "mut x, y", "mutable", "mut mut x",
                     "x,", "x,y,", ",", ",x", "x,,y", "x y", "x // comment\n,y",
                     "x +\ny", "x\n+ y", "x\ny", "mut\n x,\n mut y,",
                     "a[b[i]]", "f(mut a, b[0] + 2,)", "[x, y,]", "f()?", "x?",
                     "fn[a](b) { return f(a, b) }", "'ü'", '"é", broken('):
            yield "fn f() { return " + opening + body + closing + " }"
        for tail in ("x", "x,", "x)", "x]", "x ?", "é", "x\n)", "mut ", "x + (y]"):
            yield 'fn f() { a = "São"\n return ' + opening + tail
        for n in (61, 62, 63, 64, 65):
            yield "fn f() { return " + opening * n + "x" + closing * n + " }"
    for text in ("f\n(x)", "a\n[i]", "pkg.f\n(x)", "f(pkg.f\n(x), a\n[i])",
                 "f(a[0]? + 1, mut b, [x, y],)?", "a[1, 2]", "arr[]", "fn[x](mut y) {}"):
        yield "fn f() { return " + text + " }"
    # The deepest child, not the last one, controls the enclosing tree limit.
    for n in (60, 61, 62, 63):
        arg = "g(" * n + "x" + ")" * n
        for body in (f"{arg}, y", f"y, {arg}"):
            yield f"fn f() {{ return f({body},)? + 1 }}"
            yield f"fn f() {{ return [{body},] + 1 }}"
    # The parser must distinguish a field named len from a method called len.
    # Bad names are reported before any error inside a later call or index.
    for name in ("obj", "length", "_", "u64", "i64", "f64", "dict", "true", "false",
                 "Result", "Blob", "if", "mut", "fn", "3", "'a'", '"é"'):
        for suffix in ("", "(", "\n(1)", "[0]", ".len", ".len()", ".field", ".if([",
                       ".\nfoo(mut x)", ".", ".len\n(x)", ".0", "\n.foo()", " // hi\n[1]"):
            yield "fn f() { return " + name + suffix + " }"
            yield "fn f() { return g(" + name + suffix + ",) }"
    for captures in ("", "x", "x,", "x,y", "mut x", "x y", "x,,", "if", "x\n,y"):
        for params in ("", "a", "a,b,", "mut a, b", "a,mut b,", "mut", "a,,", "if", "a b"):
            yield f"fn f() {{ return fn[{captures}]({params}) {{ return a }} }}"
    for closure in ("fn", "fn[]", "fn[](", "fn[()", "fn[x] x", "fn[](){ fn[](){} }",
                    "fn[](){ return fn }", "fn[](){ f(fn[x](y){}) }", "fn[](){}?"):
        yield "fn f() { return " + closure + " }"
