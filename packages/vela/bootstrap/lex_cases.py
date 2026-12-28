"""Token boundaries, escaped quotes and error offsets in the bootstrap lexer."""
from itertools import product


def sources():
    for expression in ("1 + f(2 + g(3, h(4)), arr[i + k(5)]) * 6",
                       "x + f(2 + g(3, h(4 + )))", "x + [1, y + z[i + ]]",
                       "x + f(fn[x](y) { return x + y * f(x) })"):
        yield "fn f() { return " + expression + " }"
    # Cross the end of one or more batches. Embedded NUL in a literal and
    # non-ASCII input exercise the byte offset after rebasing.
    for size in (83, 84, 85, 170, 2048):
        prefix = "fn f() {\n" + "x = 0\n" * size + "// São\r\n"
        for tail in ('return "é\0"', "return @", "return 1 }", "return 🌊"):
            yield prefix + tail
    yield "fn f() { for i in 0..n { print(i) } }"
    yield "fn f() { for i in 0..3 { print(i) } // trailing comment"
    yield "fn f() -> u64 { //\0 comments skip NUL\r\n return 1 }"
    for prefix in ("0", "12_3", "1.25", "0xE", "5_"):
        for suffix in ("", ".", ".0", "._", "..n", "e-2", "E+3_4", "e+", "a_b", "é"):
            yield "fn f() { return " + prefix + suffix + " }"
    for first, second in product("-.=!<>&|", ">=.<&|"):
        yield "fn f() { return a " + first + second + " b }"
    for quote in ("'", '"'):
        for count in range(5):
            for tail in (quote, quote + "x" + quote, "\0", "\n", "\r", ""):
                yield 'fn f() { x = "São"\n return ' + quote + "é" + "\\" * count + tail
    for ch in (";", "@", "\0", "ç", "🌊", "\u2028", "\t"):
        yield 'fn f() { x = "São"\n return x' + ch + " }"
