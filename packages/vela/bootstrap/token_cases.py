"""Token text in the tree: split names, decoded strings, NUL and UTF-8 neighbours."""
from itertools import product

# Whatever may stand between two tokens, with the bytes that shift positions.
GAPS = ("", " ", "\t ", "\n", "\r", "\r\n", " // São ⚓\n", "//\n", " \n// a.b(\r\n\t", "// \0\n")
WIDE = ("é", "\u00a0", "\u2028", "\ufeff", "🌊")
# One spelling of every token kind the lexer produces.
KINDS = ("name", "_", "x9", "12", "0xfF", "1_0", "1.5", "2e-3", "'a'", "'\\x7f'", "'\\''",
         '"text"', '"a\\nb"', '""', '"é"', "fn", "return", "mut", "move", "if", "true", "u64",
         *"( ) [ ] { } . , : ~ ! + - * / % & | ^ < > = ?".split(),
         *"-> .. == != <= >= << >> && ||".split())
ESCAPES = (r"\n", r"\r", r"\t", r"\\", r"\"")


def sources():
    # A dotted name joins two tokens. Its text appears nowhere in the source
    # when anything separates them, and a line break can end the statement.
    for before, after in product(GAPS, repeat=2):
        dotted = f"pkg{before}.{after}name"
        for text in (dotted, dotted + "(x)", dotted + "\n(x)", dotted + "[x]", f"pkg{before}.{after}len",
                     f"pkg{before}.{after}len(x)", f"({dotted}(x))", f"g({dotted}(x), {dotted})"):
            yield "fn f() { return " + text + " }"
        yield "fn f() { " + dotted + " = 1 }"
        yield f"fn f(x: {dotted}) -> {dotted} {{}}"
        yield f"fn f(x: Result<{dotted}>, g: fn({dotted}) -> {dotted}) {{}}"
        yield f"struct T {{ a: {dotted}\nb: {dotted} }}"
    for gap in GAPS:
        for text in ("x{0}?", "x{0}+{0}y", "f{0}({0}x{0},{0}mut{0}y{0})", "a{0}[{0}i{0}]", "[{0}x{0},{0}]",
                     "-{0}x", "({0}x{0})", "fn{0}[{0}a{0}]{0}({0}b{0}){0}{{{0}}}", "({0}x{0}?{0}+{0}y{0})"):
            yield "fn f() { return " + text.format(gap) + " }"
            yield "fn f() { return (" + text.format(gap) + ") }"
        for text in ("a{0}={0}b", "a{0}={0}move{0}b", "a[0]{0}={0}b", "a.b{0}={0}c", "return{0}move{0}x",
                     "if{0}x{0}{{{0}}}{0}else{0}{{{0}}}", "if{0}x{0}{{{0}}}{0}else{0}if{0}y{0}{{{0}}}",
                     "while{0}x{0}{{{0}}}", "for{0}mut{0}v{0}in{0}x{0}{{{0}}}", "for{0}i{0}in{0}0{0}..{0}x{0}{{{0}}}"):
            yield "fn f() { " + text.format(gap) + " }"
            yield "fn f() {" + gap + text.format(gap) + gap + "}" + gap
    # Text beyond ASCII never forms a token, but it moves every offset.
    for kind, wide in product(KINDS, WIDE):
        yield f"fn f() {{ return {wide}{kind} }}"
        yield f"fn f() {{ return {kind}{wide} }}"
        yield f"fn f() {{ return x {wide} {kind} }}"
        yield f"fn f() {{ return //{wide}\n{kind}//{wide}\n}}"
        yield f'fn f() {{ x = "{wide}"\n return ("{wide}\\t" + {kind} "{wide}" }}'
        yield f"{kind}{wide}"
        yield f"// {wide}\n{kind}"
    # NUL is only allowed in a comment. Try both sides of every token kind.
    for kind in KINDS:
        for text in (f"\0{kind}", f"{kind}\0", f"{kind} \0", f"//\0\n{kind}//\0", f"{kind[:1]}\0{kind[1:]}",
                     f'"é{kind}\0"', f"'\0{kind}"):
            yield "fn f() { return " + text + " }"
            yield text
    # Escapes are decoded into the side buffer. Mix them with plain strings,
    # which stay in the source, and with dotted names in the same buffer.
    for size in range(4):
        for parts in product(ESCAPES, repeat=size):
            text = "".join(parts)
            yield f'fn f() {{ return "{text}" }}'
            yield f'fn f() {{ return "é{text}" + "🌊".b("{"-".join(parts)}⚓") + m.g("{text}", "plain", "{text}é") }}'
    for text in (r"\\\\", r"\\n", r"\\\n", r"\"//\"", r"//\n", r"\t\0", r"\q", r"é\q", r"\é", r"\n\n\q",
                 r"\u0041", r"\x41", r"\'", "\\", r"\\\ "):
        yield f'fn f() {{ return "{text}" }}'
        yield f'fn f() {{ x = "a\\tb"\n y = m . f("{text}", "\\n")\n return "{text}" }}'
    for size in (1, 2, 40, 1000):
        yield "fn f() { return [" + 'm . f("\\n", "plain", "é\\\\"), ' * size + "] }"
        yield 'fn f() { return "' + r"\n\\\"" * size + '" }'
        yield 'fn f() { return "' + r"\n\\\"" * size + '\\q" }'
        yield 'fn f() { x = "\\t"\n return "' + "🌊\\n" * size + '" + m\n.f }'
