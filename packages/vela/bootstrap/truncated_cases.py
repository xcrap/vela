"""Programs cut, changed or joined at every token."""
import re

# Together these reach every declaration, statement and expression form.
PROGRAMS = (
    'import lib\nimport other // São\nstruct Row { name: string, id: u64\n at: lib.Point }\n'
    'extern fn load(mut data: u8[], n: u64) -> Result\nextern fn stop()\n',
    'fn use(f: scoped fn(mut u64[], lib.Row,) -> Result<lib.Row>, mut b: u8[], g: fn()) -> Result<bool> {\n'
    ' return f(mut b, lib . Row("é", 1),)\n}\n',
    'fn a(n: u64) -> u8[] {\n b = heap(n + 0x1_0)\n b[n - 1] = \'\\n\' // ⚓\n b.x = -1.5e-3?\n c = move b\n'
    ' return move c\n}\n',
    'fn l(xs: u64[]) {\n for mut x in xs { x = (x\n + 1) * 2 }\n for i in 0..xs.len { print(xs[i]) }\n'
    ' while !done && ~x != 3 { x = [1, 2,] }\n if a { return } else if b { f(1) } else { return "é\\t" }\n}\n',
    'fn c() {\n g = fn[a, b](mut x, y) { x[0] = a <= b\n return lib.go(y)? }\n [fn[](){}]\n lib.f(true, "", \'\\\'\')\n}\n',
)
TOKEN = re.compile(r"""//[^\r\n]*|"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|[0-9][0-9_]*\.[0-9][\w+-]*"""
                   r"""|\w+|->|\.\.|[=!<>]=|<<|>>|&&|\|\||\S""", re.ASCII)
EXTRA = ("\n", " ", "x", "0", '"', "'", "(", ")", "]", "{", "}", ".", ",", "=", "+", "?", "fn", "mut", "\0", "é")


def sources():
    for program in PROGRAMS:
        yield program
        # Every prefix, so each token also ends early in the middle.
        for end in range(len(program)):
            yield program[:end]
        spans = [match.span() for match in TOKEN.finditer(program)]
        for index, (start, end) in enumerate(spans):
            before, token, after = program[:start], program[start:end], program[end:]
            yield before + after
            yield before + token + " " + token + after
            yield before + "\n" + token + after
            # A closing brace after the cut finishes some of the blocks.
            for tail in (" }", " } }", ")", "]\n}", "\n", " // é"):
                yield before + tail
            yield before + EXTRA[index % len(EXTRA)] + after
            yield before + EXTRA[index * 7 % len(EXTRA)] + " " + token + after
            if index + 1 < len(spans):
                following = program[slice(*spans[index + 1])]
                yield before + following + " " + token + program[spans[index + 1][1]:]
    # Cut the whole set as well, so an error can follow complete declarations.
    joined = "\n".join(PROGRAMS)
    for match in TOKEN.finditer(joined):
        yield joined[:match.end()]
