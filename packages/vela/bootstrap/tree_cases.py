"""Cross-page operator trees, stable child IDs and cleanup on parse errors."""


def sources():
    for count in (15, 16, 17, 31, 32, 33):
        # The next operation may need a child from an earlier page.
        left = " - ".join(f"x{i}" for i in range(count + 1))
        right = " + ".join(f"y{i}" for i in range(count + 1))
        for value in (
            f"({left}) != ({right})",
            f"({left})? << ~({right})",
            f"({left}) + f(a[{right}], [{left}, {right}], mut z)",
            f"({left}) >= call(fn[x](y) {{ return {right} }})",
            f"({left}) + ({right} + )",
            f"({left}) + f({right}, bad[)",
            f"({left}) + ({right}]",
            f'({left}) + "\\q"',
        ):
            yield 'fn f() { label = "São ⚓"\n return ' + value + " }"

    # Tree size is independent of the expression depth limit. Many pages
    # must work inside an argument with a partially built outer expression.
    text = "a"
    for _ in range(10):
        text = f"({text} + {text})"
    yield f"fn f() {{ return x - y + sum({text}, z) }}"
    yield f"fn f() {{ return x - y + sum({text}, z + ) }}"
    # A previous expression can leave a partly filled final page.
    yield "fn f() { a = x * y - z\n b = a\n c = a + b\n return -c? }"
