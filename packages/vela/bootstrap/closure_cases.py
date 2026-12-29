"""Closure capture and parameter lists, bodies, placement and limits."""
from itertools import product


def sources():
    # The seed marks a function while its body is open. Two closures side by
    # side are accepted, one inside the other is rejected at the inner fn.
    for text in ("[fn[](){}, fn[](){}]", "f(fn[](){}, fn[x](y){ return x })",
                 "fn[](){} + fn[](){}", "f(fn[](){ g(1) })? + 1", "!fn[](){}", "(fn[](){})",
                 "fn[](){}()", "fn[](){}.len", "fn[](){}[0]", "a[fn[](){}]",
                 "fn[](){ return fn[](){} }", "fn[](){ x = [fn[](){}] }",
                 "fn[](){ if a { while b { c(fn[](){}) } } }",
                 "f(fn[](){}, g(fn[](){ h(fn[](){}) }))"):
        yield "fn f() { return " + text + " }"
        yield 'fn f() { label = "São"\n g = ' + text + "\n return }\nfn h() { k = fn[](){} }"
    # Captures and parameters share one list in the tree, split by a count.
    names = [f"n{i}" for i in range(5)]
    for left, right in product(range(4), repeat=2):
        captures = ", ".join(names[:left])
        for step in (1, 2):
            params = ", ".join(("mut " if i % step else "") + name
                               for i, name in enumerate(names[:right]))
            for body in ("", " return n0 ", "\n n1 = n0\n return n1\n"):
                yield f"fn f() {{ g(fn[{captures}]({params}) {{{body}}}) }}"
    for gap in ("\n", " // São ⚓\n", "\r\n\t"):
        yield "fn f() { g = " + gap.join("fn [ x , y ] ( mut a , b ) { return a }".split()) + " }"
        yield "fn f() { g = " + gap.join("fn [ x , y ] ( mut a , b c".split()) + " }"
    # A closure body starts a new statement depth and a new expression depth.
    for depth in (45, 46, 47, 48, 49):
        inner = "if x { " * depth + "return" + " }" * depth
        yield f"fn f() {{ g(fn[]() {{ {inner} }}) }}"
        yield "fn f() { " + "while x { " * depth + "g = fn[](){ return }" + " }" * depth + " }"
        yield ("fn f() { " + "if x { " * depth + f"g(fn[]() {{ {inner} }})" + " }" * depth + " }")
    for depth in (61, 62, 63, 64, 65):
        inner = "(" * depth + "x" + ")" * depth
        yield f"fn f() {{ return fn[]() {{ return {inner} }} }}"
        yield "fn f() { return " + "(" * depth + "fn[](){ return x }" + ")" * depth + " }"
        yield ("fn f() { return " + "(" * depth + f"fn[]() {{ return {inner} }}" + ")" * depth + " }")
        # The height of the body must not leak into the enclosing expression.
        yield f"fn f() {{ return fn[]() {{ return {inner} }} + 1 + 2 }}"
    # Every body form ends the closure at its own brace.
    for body in ("x", "x\n", "x = 1", "x[0] = 1", "x.y = 1", "x = move y", "return", "return x",
                 "return move x", "if x {} else {}", "if x {} else if y {}", "while x {}",
                 "for i in 0..x {}", "for mut v in x {}", "x y", "return move", "if", "}", "{"):
        yield f"fn f() {{ g(fn[x](y) {{ {body} }}, z) }}"
