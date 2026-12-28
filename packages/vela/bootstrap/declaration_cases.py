"""Preserve reserved words, token positions, and declaration boundaries."""
from itertools import product


def sources():
    words = ("fn extern mut move struct import string Blob return if else for in while true "
             "false u64 i64 f64 dict Result bool u8 void scoped vector Socket Reactor let "
             "byteVector vectors byteVectors stringVector wordMap _ __ A8 _1").split()
    for word in words:
        for spelling in (word, word + "x", "_" + word):
            yield f"fn {spelling}() {{}}"
            yield f"struct X {{ {spelling}: string }}"
    for line, tail in product(("", " ", "\r", "\n", "\r\n", "// café\n", "// no newline"),
                              ("", "fn f() {}", "import y", "struct Rec {}", "extern fn g()")):
        yield "import x" + line + tail
        yield "extern fn f() -> void" + line + tail
    for line in (",", ", ", " ", "\n", "\r", "// no newline", "// ç\r\n"):
        yield "struct T { a: string" + line + "b: u64 }"
        yield "fn f(mut a: u8[]" + line + "b: string) {}"
    for text in ("", "import", "import\nx", "import // hi", "import a.b", "import fn", "import 'x'",
                 "struct X {} import a", "extern", "extern fn f(", "extern fn f() {}",
                 "struct A { len: u64 }", "struct A { length: u64 }", "struct T { a: X, }",
                 "struct T {,}", "struct T { a: u64", "struct T { a: u64\n", "fn (",
                 "fn a()", "fn f(,) {}", "fn f(a: u64,) {}", "fn f(a: u64 b: u64) {}",
                 "fn f(mut) {}", "fn f() -> {}", 'fn f(x: u8[]) -> Result<X> { return x }'):
        yield "// ç⚓\n" + text
    # Stop at every token boundary to check EOF, name and punctuation
    # diagnostics separately from the success path.
    for source in ("struct Pair { x : u64 , y : string }",
                   "extern fn load ( mut data : u8[] , n : u64 ) -> Result",
                   "fn use ( f : fn ( u64 ) -> bool ) { return }"):
        words = source.split()
        for stop in range(1, len(words) + 1):
            yield "// ç⚓\n" + " ".join(words[:stop])
    for text in ("struct T { len }", "struct T { let len: u64 }", "struct T { fn }",
                 "struct T { ok: bool, len: void }", "struct X { x u64 }",
                 "fn g(mut fn) {}", "fn g(len: u64) {}", "fn g(x: u64, y) {}"):
        yield text
    # Captures reject mut. Parameters accept it. Check nesting before
    # checking the inner opening delimiters, and reset after each body.
    for captures, params in product(("", "x", "x, y,", "mut x", "x y", "x,,"),
                                    ("", "x", "mut x,", "x, mut y", "mut", ",", "x: u64")):
        yield f'fn f() {{ g = fn[{captures}]({params}) {{ return x }} }}'
    for text in ("fn", "fn[", "fn[]", "fn[](", "fn[](x)", "fn[]() { fn",
                 "fn[]() { fn[]() {} }", "fn[]() {}\nh = fn[]() {}",
                 "fn\n[x,]\n(mut y,) { for i in x { y[i] = i } }"):
        yield 'fn f() { label = "São"\ng = ' + text + " }"
