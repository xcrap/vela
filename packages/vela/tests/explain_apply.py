"""Follow a suggestion of `vela explain` to the letter, and programs to try it on.

`variants` knows nothing about the compiler. It reads the suggestion, the line
and the column, and replaces text. A suggestion it cannot read is an error,
unless the remark says that the change is a rewrite by hand.
"""
import itertools
import random
import re

def place(source, line, column):
    rows = source.split("\n")
    return sum(len(r) + 1 for r in rows[:line - 1]) + column - 1


def bare(source):
    """Blank out literals and comments without moving anything."""
    return re.sub(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//.*',
                  lambda m: "//".ljust(len(m[0])) if m[0][0] == "/" else "_" * len(m[0]), source)


def close(source, start):
    """Return the offset after the brace that closes the first one from start."""
    depth = 0
    for m in re.finditer(r"[{}]", bare(source)[start:]):
        depth += 1 if m[0] == "{" else -1
        if depth == 0:
            return start + m.end()
    raise ValueError("open block")


def statement(source, start):
    """Return the end of the expression that starts at an offset."""
    text, depth = bare(source)[start:], 0
    for m in re.finditer(r"[(\[{]|[)\]}]|\n| *//", text):
        if m[0] in "([{":
            depth += 1
        elif m[0] in ")]}" and depth:
            depth -= 1
        elif depth == 0 and (m[0] != "\n" or text[:m.start()].strip()[-1:] not in ("", *"+-*/%&|^=<>,")):
            return start + m.start()
    return len(source)


def loop(source, at, head=""):
    """Return the innermost loop at an offset, or the one with a quoted header."""
    spans = [(m.start(), close(source, m.start())) for m in re.finditer(r"\b(?:for|while) ", bare(source))
             if source.startswith(head + " {" if head else "", m.start())]
    return max(s for s in spans if s[0] <= at < s[1])


def function(source, name):
    start = re.search(rf"\bfn {re.escape(name.split('.')[-1])}\(", source).start()
    return start, close(source, start)


def swap(text, old, new):
    """Replace a word or an expression wherever it stands on its own."""
    found = re.compile(r"(?<![\w.])" + re.escape(old) + (r"(?!\w)" if re.match(r"\w", old[-1]) else ""))
    if not found.search(text):
        raise ValueError(f"{old!r} is not in {text!r}")
    return found.sub(lambda _: new, text)


def last(text, old, new):
    head, found, tail = text.rpartition(old)
    if not found:
        raise ValueError(f"{old!r} is not in {text!r}")
    return head + new + tail


def rule(pattern):
    # `…` in a rule is quoted source, and NAME is one word.
    pattern = pattern.replace("`…`", "`(.+?)`").replace("NAME", r"(\w+)")
    return re.compile(pattern + r"\Z", re.S)


WALK = rule(r"(?:if .+? is always \w+\.len, )?write `…` in place of `…` and NAME in place of "
            r"(\w+\[\w+\])(?:\. Drop `…` and write `…` after the loop)?(?:\. With any other length the result changes)?")
COUNT = rule(r"write `(for \w+ in 0\.\..+?)` in place of `…`(?: and NAME in place of NAME in the loop)?"
             r"\. Drop `…` and write `…` after the loop")
LITERALS = rule(r"write ([^`]+?) in place of ([\w ]+?) in this loop(?:, or delete `…` and write `…` above `…`)?")
MASKS = rule(r"write (`.+`), with the parentheses, since & binds looser than %\. Both give the same u64")
PARTS = rule(r"write `…` and `…` before the loop, `(push\(.+?\))` in place of (each )?`…`, and `…` after the loop")
HOIST = rule(r"write `…` before the loop and `…` in its place(?:\. The size is then checked even if the loop never runs)?")
READ = rule(r"write `…` before the loop and NAME in place of (.+?) in it\. "
            r"A bad index then stops the program even if no pass would have read it")
LOGIC = rule(r"in (\S+), write `…` and `(return .+?)` in place of `…`")
RENAME = rule(r"in (\S+), write `…` in place of the second `…`, and NAME in place of NAME after that statement")
VALUE = rule(r"in (\S+), write `…` before the first brace and `…` as the last line\. Callers may ignore the value")


def holds(remark):
    """Whether a condition is true. Each generated n is the length of its data."""
    found = re.match(r"if (.+?) is always (\w+)\.len, ", remark["suggestion"])
    if found and remark["same_results"]:
        raise ValueError(f"a condition proves nothing: {remark['suggestion']}")
    return not found or found.groups() == ("n", "data")


def variants(source, remark):
    """Return the program after each edit that the suggestion offers."""
    text = remark["suggestion"]
    at = place(source, remark["line"], remark["column"])
    if "by hand" in text:
        if remark["same_results"]:
            raise ValueError(f"a rewrite by hand proves nothing: {text}")
        return []
    if m := LOGIC.match(text):
        name, first, second, old = m.groups()
        a, b = function(source, name)
        return [source[:a] + last(source[a:b], old, f"{first}\n    {second}") + source[b:]]
    if m := RENAME.match(text):
        name, new, old, word, before = m.groups()
        a, b = function(source, name)
        second = [k.start() for k in re.finditer(rf"\b{re.escape(old)}(?!=)", source[a:b])][1] + a
        end = source.index("\n", second)
        line = source[second:end].replace(old, new, 1)
        return [source[:second] + line + swap(source[end:b], before, word) + source[b:]]
    if m := VALUE.match(text):
        name, arrow, line = m.groups()
        a, b = function(source, name)
        return [source[:a] + source[a:b - 1].replace("{", arrow + " {", 1) + f"\n    {line}\n}}" + source[b:]]
    named = re.search(r"in place of `((?:for|while) .+?)`", text)
    a, b = loop(source, at, named[1] if named else "")
    before, body, after = source[:a], source[a:b], source[b:]
    if m := WALK.match(text):
        head, old, item, element, drop, end = m.groups()
        body = swap(body.replace(old, head, 1), element, item)
        if drop:
            body, after = last(body, drop, ""), f"\n    {end}{after}"
        return [before + body + after]
    if m := COUNT.match(text):
        head, old, k, i, drop, end = m.groups()
        if old not in body:
            raise ValueError(old)
        body = last(body, drop, "").replace(old, head, 1)
        if k:
            body = head + swap(body[len(head):], i, k)
        return [before + body + f"\n    {end}" + after]
    if m := MASKS.match(text):
        for edit in m[1].split(" and `"):
            new, old = re.fullmatch(r"`?(.+?)` in place of `(.+?)`", edit).groups()
            body = swap(body, old, new)
        return [before + body + after]
    if m := PARTS.match(text):
        make, first, push, each, old, end = m.groups()
        if "…" in old:
            # A piece can go on to the next lines. It ends with the statement.
            line, n, done = re.compile(re.escape(old.replace(" …", "")) + r"\s*"), 0, 0
            while found := line.search(bare(body), done):
                stop = statement(body, found.end())
                piece = push.replace("…", body[found.end():stop].rstrip())
                body, done, n = body[:found.start()] + piece + body[stop:], found.start() + len(piece), n + 1
        else:
            n, body = body.count(old), body.replace(old, push)
        if n < (2 if each else 1) or n > 1 and not each:
            raise ValueError(f"{n} places for {text}")
        return [f"{before}{make}\n    {first}\n    {body}\n    {end}{after}"]
    if m := READ.match(text):
        line, value, old = m.groups()
        return [f"{before}{line}\n    {swap(body, old, value)}{after}"]
    if m := HOIST.match(text):
        line, instead = m.groups()
        if source[at:at + len(line)] != line:
            raise ValueError(f"{line!r} is not at {source[at:at + 40]!r}")
        return [f"{before}{line}\n    {source[a:at]}{instead}{source[at + len(line):]}"]
    if m := LITERALS.match(text):
        values, names, delete, const, above = m.groups()
        new = body
        for value, name in zip(values.split(" and "), names.split(" and ")):
            new = swap(new, name, value)
        found = [before + new + after]
        if delete:
            start = source.index(above)
            if len(re.findall(rf"(?m)(?<![\w.]){re.escape(delete)}(?= *(?:\n|\}}))", source)) != 1:
                raise ValueError(f"{delete!r} is not one statement")
            kept = re.sub(rf"(?m)(?<![\w.]){re.escape(delete)}(?= *(?:\n|\}}))", "", source[start:])
            found.append(f"{source[:start]}{const}\n{kept}")
        return found
    raise ValueError(f"cannot follow: {text}")


# Programs. `E` stands for the element data[i] in a loop body.
SIZES = [1, 2, 3, 8, 9, 65]
FILL = {
    "u8[]": "    data = heap({n})\n    for j in 0..{n} {{ data[j] = (j * 37 + 90) & 255 }}\n",
    "u64[]": "    data = array({n})\n    for j in 0..{n} {{ data[j] = (j + 3) * 0x9e3779b97f4a7c15 }}\n",
    "vector": "    data = vector()\n    for j in 0..{n} {{ push(mut data, (j + 3) * 0x9e3779b97f4a7c15) }}\n",
    "byteVector": "    data = byteVector()\n    for j in 0..{n} {{ push(mut data, (j * 37 + 90) & 255) }}\n",
    "string": "    data = pad({n})\n",
}
PAD = """fn pad(n: u64) -> string {
    made = ""
    for j in 0..n {
        piece = slice("hello, vela", j % 11, j % 11 + 1)
        made = made + piece.value
    }
    return made
}
"""


def calls(kind, call, sizes=SIZES):
    """A main with one block per size, so that each has its own data."""
    blocks = "".join("    if true {\n" + FILL[kind].format(n=n).replace("    ", "        ", 1) + f"        {call.format(n=n)}\n    }}\n"
                     for n in sizes) if kind else "".join(f"    {call.format(n=n)}\n" for n in [0, *sizes, 64, 129, 500])
    return f"fn main() {{\n{blocks}}}\n"


READS = [
    "t = t + E", "t = t * 31 + E", "t = (t * 31) ^ E", "t = t * 31 + E * 3 % 8", "t = t * 5 - E", "t = t + E & 0xff",
    "x = E\n        x = x * 3\n        t = t * 31 + x",
    "x = E\n        item = x + 1\n        element = item * 2\n        t = t * 3 + element + x",
    "if E > 90 { t = t * 7 + 1 }", "if t > 3 && E != 90 { t = t * 7 + E } else { t = t + 1 }",
    "t = t * 31 + E + data[t % data.len]", "t = t * 3 + (E & data.len)", "t = t * 3 + (E ^ i)",
    "for j in 0..3 { t = t * 3 + E }", "for i2 in 0..2 { t = t * 3 + data[i2 % data.len] + E }",
    "t = t * 31 + twist(E)", "if t == 11 { return E }\n        t = t * 31 + E",
    "t = t * 31 + data[i] + data[(i)]", "t = t * 31 + E  // data[i] again",
    "if E == 'e' { t = t * 31 + 1 }", "t = t * 31 + data[data.len - 1 - i] + E",
]
WRITES = [
    "data[i] = E ^ 5", "data[i] = 7", "if E == 90 { data[i] = 0 }", "data[i] = data.len & 7", "data[i] = (E + i) & 127",
    "x = E\n        x = x * 3\n        data[i] = x & 255", "t = (t * 31 + 5) & 255\n        data[i] = E ^ t",
    "data[i] = E ^ 1\n        t = t * 3 + E", "data[i] = (E & 15) + 1\n        data[i] = E * 2",
    "data[i] = data[0] & 255", "for j in 0..2 { data[i] = (E * 3 + j) & 255 }",
]
RANGES = [
    ("", "for i in 0..data.len {", "", "t"), ("    m = data.len\n", "for i in 0..m {", "", "t"), ("", "for i in 0..n {", "", "t"),
    ("    i = 0\n", "while i < data.len {", "\n        i = i + 1", "t * 3 + i"),
    ("    i = 0\n", "while i < n {", "\n        i = 1 + i", "t * 3 + i"),
    ("    i = 0\n    m = data.len\n", "while i < m {", "\n        i = i + 1", "t * 3 + i"),
    ("    i = 0\n    ok = n > 2\n", "while i < data.len && ok {", "\n        i = i + 1", "t * 3 + i"),
]
TWIST = "fn twist(c: u64) -> u64 { return c * 3 + 1 }\n"


def walks():
    for kind, (setup, head, step, result) in itertools.product(FILL, RANGES):
        writes = WRITES if kind != "string" else []
        for write, line in [(False, r) for r in READS] + [(True, w) for w in writes]:
            mark = "mut " if write else ""
            shown = " + data[0] * 5 + data[data.len - 1]" if write else ""
            yield (f"{PAD if kind == 'string' else ''}{TWIST}fn work({mark}data: {kind}, n: u64) -> u64 {{\n    t = 1\n{setup}"
                   f"    {head}\n        {line.replace('E', 'data[i]')}{step}\n    }}\n    return {result}{shown}\n}}\n"
                   + calls(kind, f"print(work({mark}data, {{n}}))"))


NAMES = """fn work(names: stringVector, n: u64) -> string {
    t = ""
    BODY
    return t
}
fn main() {
    names = stringVector()
    print(work(names, 0))
    for j in 0..9 { push(mut names, "n" + text(j * j)) }
    print(work(names, 9))
}
"""


def names():
    for line in ('if names[i] > t { t = names[i] }', 's = names[i]\n        if s.len > 2 { t = s }', 't = t + names[i]',
                 't = names[i] + ","', 'if names[i] == "n9" { return names[i] }'):
        yield NAMES.replace("BODY", f"for i in 0..names.len {{\n        {line}\n    }}")
        yield NAMES.replace("BODY", f"i = 0\n    while i < names.len {{\n        {line}\n        i = i + 1\n    }}\n    t = t + text(i)")


def counts():
    for line, bound, end in itertools.product(
        ("x = x * 0x5851f42d4c957f2d + 11", "x = x * 0x5851f42d4c957f2d + 11\n        y = y * 5 + 3",
         "x = x + (i & 7)", "x = x + i * 3", "x = x + (i & 7) * 5", "k = x * 5 + 3\n        x = k", "if x == 9 { return i }\n        x = x * 5 + 3"),
        ("n", "n + 3", "9", "n % 40 + 2", "n && n < 100"), ("x", "x ^ i", "x ^ i * n")):
        setup = "    m = n\n" if "+" in bound else ""
        yield (f"fn work(n: u64) -> u64 {{\n    x = 7\n    y = 1\n{setup}    i = 0\n    while i < {bound} {{\n        {line}\n"
               f"        i = i + 1\n    }}\n    return ({end}) + y\n}}\n" + calls("", "print(work({n}))"))
    # A counter that also steps elsewhere, starts late or steps first.
    for body in ("i = i + 1\n        x = x * 5 + 3", "x = x * 5 + 3\n        if x == 38 { i = i + 1 }\n        i = i + 1", "x = x * 5 + 3\n        i = i + 2"):
        yield (f"fn work(n: u64) -> u64 {{\n    x = 7\n    i = 0\n    while i < n {{\n        {body}\n    }}\n    return x ^ i\n}}\n"
               + calls("", "print(work({n}))"))


def masks():
    shapes = [
        "t + i % 8", "t + (i % 8)", "t + i % 8 * 3", "t + 3 * i % 8", "t + i * i % 16", "t + (i + 3) % 8", "t + (i % 8 ^ 1)",
        "t + i % 8 + i % 4", "t + i % 8 + 5 * i % 8", "t - i % 8", "t + ~i % 8", "t + i % 8 % 4", "t + (i % 8 << 2)",
        "t + (3 & i % 8)", "t + (i % 8 | 3)", "t + i / 3 % 4", "t + i % 1", "t + i % 0x10", "t + (i % 8 + 1) * (i % 8)",
        "t + i % size", "t + i % 8 / 2", "i % 8 + t", "t + (i % 8 & 5) + 1", "t + step(i % 8)", "t + i % 80 % 8", "t + (i) % 8",
        "t + i % 8 + n % 8", "t + i % 32 - i % 2",
    ]
    for shape in shapes:
        yield (f"const size = 8\nfn step(k: u64) -> u64 {{ return k * 3 }}\nfn work(n: u64) -> u64 {{\n    t = 0\n"
               f"    for i in 0..n {{ t = {shape} }}\n    return t\n}}\n" + calls("", "print(work({n}))"))
    for line in ("if i % 8 == 3 { t = t + 1 }", "if 3 == i % 8 { t = t + 1 }", "if i % 8 > 3 { t = t + i % 8 }", "if i % 8 != 0 && i % 4 == 1 { t = t + 1 }"):
        yield (f"fn work(n: u64) -> u64 {{\n    t = 0\n    for i in 0..n {{ {line} }}\n    return t\n}}\n" + calls("", "print(work({n}))"))


def literals():
    values = {"u64": ("5", "0", "1", "64", "1000003", "0x5851f42d4c957f2d", "0xfffffffffffffffd", "3 * 7", "'a'"),
              "i64": ("i64(5)", "i64(-3)", "-7", "i64(-1)", "i64(64)", "i64(0) - 9", "i64(1) << 62"),
              "f64": ("2.5", "0.5", "-1.5", "1.0"), "bool": ("true", "false")}
    lines = ["x = x * m + 11", "x = m * x + 11", "x = x * m - m", "x = x - m * 3", "x = 11 + x * m", "x = x * (m + 2) + m",
             "x = x * 7 + 3 / m", "x = (x + 1000003) / m", "x = (x * 31 + 7) % m", "x = 9 - x / m + x % m"]
    extras = ["", "    x = x + m\n", "    m = m + 1\n    x = x + m\n"]
    for kind in ("u64", "i64"):
        for value, line, extra in itertools.product(values[kind], lines, extras):
            # A zero divisor stops both programs, which the pairs cover.
            if value == "0" and ("/" in line or "%" in line) or kind == "i64" and "3 / m" in line:
                continue
            line = line.replace("11 + x", "i64(11) + x").replace("9 - x", "i64(9) - x") if kind == "i64" else line
            if extra and value not in ("5", "i64(-3)", "0x5851f42d4c957f2d"):
                continue
            # Another m in the file rules out a constant of that name.
            other = "" if extra or line != lines[0] else "fn other(m: u64) -> u64 { return m }\n"
            yield (f"{other}fn work(n: u64) -> {kind} {{\n    x = {kind}(7)\n    m = {value}\n"
                   f"    for i in 0..n {{ {line} }}\n{extra}    return x\n}}\n" + calls("", "print(work({n}))"))
    for value in values["f64"]:
        yield (f"fn work(n: u64) -> f64 {{\n    x = 7.0\n    m = {value}\n    for i in 0..n {{ x = x * m + 1.0 }}\n    return x\n}}\n"
               + calls("", "print(work({n} % 30))"))
    # A name that the loop also uses as a field, two constants and a flag.
    yield ("struct P { m: u64 }\nfn work(n: u64) -> u64 {\n    p = P(9)\n    x = 7\n    m = 5\n    for i in 0..n { x = x * m + p.m }\n    return x\n}\n"
           + calls("", "print(work({n}))"))
    yield ("fn work(n: u64) -> u64 {\n    x = 7\n    a = 5\n    b = 3\n    for i in 0..n { x = x * a + b }\n    return x + a\n}\n"
           + calls("", "print(work({n}))"))
    for value in (*values["bool"], "n == 3"):
        yield (f"fn work(n: u64) -> u64 {{\n    x = 7\n    m = {value}\n    for i in 0..n {{ if m {{ x = x + 3 }} }}\n    return x\n}}\n"
               + calls("", "print(work({n}))"))
    yield ("enum Tone { Low, High }\nfn work(data: u8[], n: u64) -> u64 {\n    t = 0\n    m = 201\n    for c in data { if c == m { t = t + 1 } }\n"
           "    return t\n}\n" + calls("u8[]", "print(work(data, {n}))"))


def texts():
    lines = [
        'out = out + "x"', 'out = out + text(i)', 'out = out + "[" + text(i) + "]"', 'out = out + ("a" + text(i))',
        'if i % 3 == 0 { out = out + "x" }', 'if i % 3 == 0 { out = "" } else { out = out + "x" }',
        'out = out + "x"\n        if i == 5 { out = "z" }', 'out = out + "x"\n        out = out + text(i)', 'out = "x" + out',
        'out = out + "x" + out', 'out = out + "x"\n        if out == "éxx" { return out }', 'out = out + "x"\n        if out.len > 7 { out = "" }',
        'out = "" + out + "x"', 'r = slice("abc", i % 3, i % 3 + 1)\n        out = out + r.value', 'if i == 40 { return "early" }\n        out = out + "x"',
        'piece = text(i)\n        out = out + piece', 'parts = text(i)\n        out = out + parts', 'out = out + "x"\n        copy = out',
        'for j in 0..3 { out = out + text(j) }', 'for j in 0..3 { out = out + text(j) }\n        out = out + ";"',
        'for j in 0..3 { out = out + text(j) }\n        out = ""', 'out = out + "x}" + "{"', 'copy = out + "x"\n        out = copy',
        'out = out + "a rather long piece of text that does not fit into one short suggestion" + text(i)',
        'if i == 4 { return out + "]" }\n        out = out + "x"', 'out = out + "x"\n        if i == 4 { return out }',
        'out = out +\n            "x"', 'out = out + "x"  // out = out + "y"',
    ]
    for line, head in itertools.product(lines, ("for i in 0..n {", "i = 0\n    while i < n {", 'i = 0\n    while i < n && out.len < 90 {')):
        step = "\n        i = i + 1" if "while" in head else ""
        if step and "if i == 40" in line:
            step = "\n        i = i + 1"
        yield (f'fn work(n: u64) -> string {{\n    out = "é"\n    {head}\n        {line}{step}\n    }}\n    out = out + "."\n    return out\n}}\n'
               + calls("", "print(work({n} % 50))"))
    yield ('fn work(n: u64) -> string {\n    a = ""\n    b = "b"\n    for i in 0..n {\n        a = a + "x"\n        b = b + text(i)\n    }\n'
           '    for i in 0..n { a = a + b }\n    return a + b\n}\n' + calls("", "print(work({n} % 9))"))
    yield ('fn work(s: string) -> string {\n    word = ""\n    for c in s { if c == \' \' { word = "" } else { word = word + "x" } }\n    return word\n}\n'
           'fn main() {\n    print(work("ab cde"))\n    print(work("ab "))\n    print(work("abc"))\n}\n')


def allocations():
    makes = {
        "vector()": ["push(mut v, i)\n        push(mut v, t)\n        t = t * 3 + v[0] + v[1] + v.len"],
        "vector(4)": ["push(mut v, i)\n        t = t * 3 + v[0] + v.len"], "vector(n)": ["push(mut v, i)\n        t = t * 3 + v[0] + v.len"],
        "vector(i)": ["push(mut v, i)\n        t = t * 3 + v[0] + v.len"], "vector(size)": ["push(mut v, i)\n        t = t * 3 + v[0] + v.len"],
        "byteVector()": ["push(mut v, i & 255)\n        t = t * 3 + v[0] + v.len"],
        "stringVector()": ['push(mut v, text(i))\n        t = t * 3 + v.len\n        s = v[0]\n        t = t + s.len'],
        "heap(9)": ["v[i % 9] = 5\n        t = t * 3 + v[0] + v[4]"], "array(9)": ["v[i % 9] = t\n        t = t * 3 + v[0] + v[4]"],
        "heap(n + 1)": ["v[i] = 5\n        t = t * 3 + v[0] + v[n]"], "array(size)": ["v[i % size] = t\n        t = t * 3 + v[0]"],
        "heap(i + 1)": ["v[i] = 5\n        t = t * 3 + v[0] + v.len"], "array(twist(2))": ["v[i % 7] = t\n        t = t * 3 + v[0]"],
    }
    wraps = [
        "v = MAKE\n        USE", "if i % 3 == 1 {\n            v = MAKE\n            USE\n        }",
        "if i % 3 == 1 {\n            v = MAKE\n            USE\n        } else { t = t + 1 }",
        "v = MAKE\n        USE\n        if t == 77 { return t }", "t = t + 1\n        v = MAKE\n        USE\n        for x in v { TOUCH }",
        "v = MAKE\n        USE\n        w = move v\n        t = t + w.len", "size = i % 4 + 2\n        v = MAKE\n        USE",
        "if i % 2 == 0 {\n            v = MAKE\n            USE\n        } else {\n            v = MAKE\n            t = t + v.len\n        }",
    ]
    for (make, uses), wrap in itertools.product(makes.items(), wraps):
        for use in uses:
            touch = "t = t + x.len" if "string" in make else "t = t * 3 + x"
            body = wrap.replace("MAKE", make).replace("USE", use).replace("TOUCH", touch)
            setup = "" if "size = i" in wrap or "size" not in make else "    size = 6\n"
            for tail in ("", f"    for i in 0..3 {{\n        v = {make}\n        t = t * 3 + v.len\n    }}\n"):
                if tail and ("size" in make and not setup or wrap != wraps[0]):
                    continue
                yield (f"{TWIST}fn work(n: u64) -> u64 {{\n    t = 1\n{setup}    for i in 0..n {{\n        {body}\n    }}\n{tail}    return t\n}}\n"
                       + calls("", "print(work({n} % 70))"))


def repeats():
    lines = [
        "t = t * 31 + data[0]", "t = t * 31 + data[n - 1]", "t = t * 31 + data[k]", "t = t * 31 + data[k] * data[0]", "t = t * 31 + data[k] + data[i]",
        "if i % 3 == 1 { t = t * 31 + data[k] }", "if t > 5 && data[k] > 3 { t = t * 3 + 1 }", "h = 0\n        t = t * 31 + data[h]",
        "h = k\n        t = t * 31 + data[h]", "t = t * 31 + data[k]\n        k = (k + 1) % n", "t = t * 31 + data[data[k] % n]",
        "t = t * 31 + data[twist(k) % n]", "t = t * 31 + data[(k + 0)]", "value = data[k]\n        t = t * 31 + value",
        "for j in 0..2 { t = t * 31 + data[j % n] + data[k] }", "t = t * 31 + data[k] % 8 * 3", "t = t * 31 + data[data.len - 1]",
        "t = t * 31 + data['a' - 97]", "if data[k] == 90 { t = t + 1 }\n        t = t * 31 + data[k]",
    ]
    for kind, line, head in itertools.product(FILL, lines, ("for i in 0..n {", "while t < data[0] % 50 {", "for i in 0..data.len {")):
        if "while" in head and re.search(r"\bi\b", line):
            continue
        step = "\n        t = t + 1" if "while" in head else ""
        yield (f"{PAD if kind == 'string' else ''}{TWIST}fn work(data: {kind}, n: u64) -> u64 {{\n    t = 1\n    k = n / 2\n    {head}\n        {line}{step}\n"
               f"    }}\n    return t + k\n}}\n" + calls(kind, "print(work(data, {n}))"))


def places():
    """Loops in closures, match arms and nested blocks, and texts that outlive a pass."""
    body = ("t = 1\n        for i in 0..data.len { t = t * 31 + data[i] }\n        for i in 0..5 {\n            v = vector()\n            push(mut v, t)\n"
            "            t = t + v[0] + data[0]\n        }\n")
    yield (f"fn run2(n: u64, f: scoped fn(u64, u8[]) -> u64) -> u64 {{\n    data = heap(n)\n    data[0] = 7\n    return f(n, data)\n}}\n"
           f"fn work(n: u64) -> u64 {{\n    x = 5\n    return run2(n, fn[x](k, data) {{\n        {body}        return t + k + x\n    }})\n}}\n"
           "fn main() {\n    print(work(1))\n    print(work(9))\n}\n")
    yield (f"enum Tone {{ Low, High }}\nfn work(tone: Tone, data: u8[]) -> u64 {{\n    match tone {{\n        Low {{\n        {body}        return t\n        }}\n"
           f"        High {{\n        {body}        return t + 1\n        }}\n    }}\n}}\n"
           "fn main() {\n    data = heap(9)\n    data[3] = 9\n    print(work(Tone.Low, data))\n    print(work(Tone.High, data))\n}\n")
    arms = "match tone {\n            Low { LOW }\n            High { HIGH }\n        }"
    for low, high in (('out = out + "l"', 'out = out + "h"'), ('out = out + "l"', 'out = ""'), ("t = t + data[i]", "t = t * 3"),
                      ("t = t + data[n - 1]", "t = t * 3"), ("v = vector()\n push(mut v, t)\n t = t + v[0]", "t = t + 1")):
        yield ("enum Tone { Low, High }\nfn work(data: u8[], n: u64) -> string {\n    out = \"\"\n    t = 1\n    for i in 0..data.len {\n"
               f"        tone = Tone(i % 2)\n        {arms.replace('LOW', low).replace('HIGH', high)}\n    }}\n    return out + text(t)\n}}\n"
               + calls("u8[]", "print(work(data, {n}))"))
    # Each pass keeps a string of a vector that the next pass clears.
    for keep in ("last = v[0]", 'last = v[0] + ","', "if i % 2 == 0 { last = v[0] }"):
        yield (f'fn work(n: u64) -> string {{\n    last = "none"\n    for i in 0..n {{\n        v = stringVector()\n        push(mut v, "n" + text(i * 7))\n'
               f"        {keep}\n    }}\n    return last\n}}\n" + calls("", "print(work({n}))"))
    for read in ("t = t + names[k]", "if names[k] == \"n1\" { t = t + \"x\" }", "s = names[0]\n        t = s + text(i)"):
        yield (f"fn work(names: stringVector, k: u64) -> string {{\n    t = \"\"\n    for i in 0..5 {{\n        {read}\n    }}\n    return t\n}}\n"
               'fn main() {\n    names = stringVector()\n    for j in 0..4 { push(mut names, "n" + text(j)) }\n    print(work(names, 1))\n    print(work(names, 3))\n}\n')


def helpers():
    tests = [
        "a > 3 && b < 9", "a == 3 && b == a", "c == d && a > 3", "c && d", "!c && d", "c && !d", "a & 3 == b && d", "a > 3 && b < 9 && c",
        "(a > 3 && b < 9)", "a > 3 && (b < 9 || c)", "a > 3 || b < 9", "a == 3 || c", "c == d || a > 3", "c || d", "!c || !d", "a > 3 || b < 9 && c",
        "a > 3 || b < 9 || c", "a % 3 == 1 && b > 2", "a > 3 &&\n        b < 9", "a / b > 1 && c",
    ]
    for test, lead in itertools.product(tests, ("", "    e = a * 3\n    f = e ^ b\n", "    if a == 6 { return true }\n")):
        yield (f"fn help(a: u64, b: u64, c: bool, d: bool) -> bool {{\n{lead}    return {test}\n}}\nfn work(n: u64) -> u64 {{\n    t = 1\n"
               f"    for i in 0..n {{ if help(i % 13, i % 11 + 1, i % 2 == 0, i % 3 == 0) {{ t = t * 3 + 1 }} else {{ t = t + 2 }} }}\n    return t\n}}\n"
               + calls("", "print(work({n}))"))
    bodies = [
        "    x = a * 3\n    x = x ^ (x >> 3)\n    return x + a", "    x = a * 3\n    y = x + 1\n    x = x ^ y\n    return x * y",
        "    x = a * 3\n    x = x + x\n    x = x ^ 7\n    return x", "    x = a * 3\n    x = x + 1\n    if x > 9 { return x }\n    return a",
        "    x = a\n    x2 = a + 1\n    x = x + x2\n    return x * x2", "    x = a * 3\n    x = x + 1\n    return x + 1  // x",
        "    x = a\n    y = a\n    x = y + 2\n    y = x\n    return y", "    x = a\n    if a > 3 { x = 2 }\n    return x",
        "    x = a * 3\n    x = x + 1\n    if x > 9 { return x }\n    if x > 5 { return 1 }\n    return a",
    ]
    for body in bodies:
        yield (f"fn help(a: u64) -> u64 {{\n{body}\n}}\nfn work(n: u64) -> u64 {{\n    t = 1\n    for i in 0..n {{ t = t * 3 + help(i) }}\n    return t\n}}\n"
               + calls("", "print(work({n}))"))
    voids = ["d[i] = i & 127", "if i > 2 { d[i] = 5 }", "if i > 2 { return }\n    d[i] = 5", "d[i] = 1\n    d[0] = 9  // return"]
    for body in voids:
        yield (f"fn help(mut d: u8[], i: u64) {{\n    {body}\n}}\nfn work(mut data: u8[], n: u64) -> u64 {{\n    for i in 0..n {{ help(mut data, i) }}\n"
               "    t = 1\n    for c in data { t = t * 31 + c }\n    return t\n}\n" + calls("u8[]", "print(work(mut data, {n}))"))


class Wild:
    """A random program whose few names collide with each other and with those
    that suggestions introduce. It never traps, and every loop is short."""

    NUMBERS = ["x", "item", "k", "value", "t", "m", "at", "element"]
    TEXTS = ["out", "word", "parts", "fixed"]
    LISTS = ["v", "parts", "items", "x"]

    def __init__(self, seed):
        self.r = random.Random(seed)
        self.kind = self.r.choice(["u8[]", "u64[]", "vector", "byteVector"])
        self.write = self.r.random() < 0.3
        # Names in scope, with their types. Constants join the outer scope.
        self.scopes = [{"n": "u64", "t": "u64"}]
        self.fixed = {"n"}
        self.walked = []
        self.budget = 26

    def names(self, kind):
        return [n for scope in self.scopes for n, k in scope.items() if k == kind]

    def known(self, name):
        return any(name in scope for scope in self.scopes)

    def number(self, depth=0):
        r = self.r
        choice = r.random()
        if depth > 2 or choice < 0.4:
            return r.choice(self.names("u64") + ["n", str(r.choice([0, 1, 2, 3, 5, 7, 8, 64, 201]))])
        if choice < 0.6:
            return self.element()
        if choice < 0.66 and self.names("vector"):
            return r.choice(self.names("vector")) + ".len"
        if choice < 0.7:
            return "data.len"
        if choice < 0.74 and self.names("string"):
            return r.choice(self.names("string")) + ".len"
        if choice < 0.8:
            return f"mix({self.number(depth + 1)}, {self.number(depth + 1)})"
        a, b = self.number(depth + 1), self.number(depth + 1)
        op = r.choice(["+", "+", "*", "*", "-", "^", "&", "|", "%", "%", "/"])
        if op in "%/":
            b = r.choice(["8", "4", "16", "7", "1", *(["m"] if "m" in self.fixed and self.known("m") else [])])
        text = f"{a} {op} {b}"
        return f"({text})" if r.random() < 0.45 else text

    def element(self):
        r = self.r
        if self.walked and r.random() < 0.75:
            return f"data[{r.choice(self.walked)}]"
        return f"data[{r.choice(['0', 'data.len - 1', 'n / 2', *(f'{x} % data.len' for x in self.names('u64'))])}]"

    def test(self):
        r = self.r
        first = f"{self.number(1)} {r.choice(['<', '>', '==', '!=', '<=', '>='])} {self.number(1)}"
        if r.random() < 0.2:
            return f"small({self.number(1)}, {self.number(1)})"
        return f"{first} {r.choice(['&&', '||'])} {self.number(1)} > {self.number(1)}" if r.random() < 0.25 else first

    def piece(self):
        r = self.r
        return r.choice(['"x"', '"-"', f"text({self.number(1)} % 100)", *self.names("string")])

    def block(self, indent, depth):
        self.scopes.append({})
        lines = []
        for _ in range(self.r.randint(1, 4)):
            if self.budget <= 0 and lines:
                break
            self.budget -= 1
            lines += self.statement(indent, depth)
        scope = self.scopes.pop()
        self.fixed -= {n for n in scope}
        return lines

    def statement(self, indent, depth):
        r, pad = self.r, "    " * indent
        choice = r.random()
        if choice < 0.26:
            name = r.choice(self.NUMBERS)
            kinds = [s[name] for s in self.scopes if name in s]
            if name in self.fixed or kinds and kinds != ["u64"]:
                name = "t"
            value = self.number()
            if not self.known(name):
                self.scopes[-1][name] = "u64"
                if name == "m":
                    self.fixed.add(name)
                    value = r.choice(["8", "7", "0x5851f42d4c957f2d", "3"])
            return [f"{pad}{name} = {value}"]
        if choice < 0.36:
            return [f"{pad}t = t * {r.choice(['31', '5', '3', 'm' if 'm' in self.fixed and self.known('m') else '9'])} + {self.number(1)}"]
        if choice < 0.5:
            name = r.choice(self.TEXTS)
            kinds = [s[name] for s in self.scopes if name in s]
            if kinds and kinds != ["string"]:
                name = "out"
            if not self.known(name):
                piece = r.choice(['""', self.piece()])
                self.scopes[-1][name] = "string"
                return [f"{pad}{name} = {piece}"]
            if r.random() < 0.2:
                return [f"{pad}{name} = {self.piece()}"]
            # Texts could double on every pass, so add only short pieces.
            short = r.choice(['"x"', "text(t % 100)", '"a" + text(t % 9)', 'text(t & 7) + ","'])
            return [f"{pad}{name} = {name} + {short}"]
        if choice < 0.6:
            if self.write and self.walked and r.random() < 0.6:
                return [f"{pad}{self.element()} = ({self.number(1)}) & 255"]
            test = self.test()
            lines = [f"{pad}if {test} {{", *self.block(indent + 1, depth)]
            if r.random() < 0.4:
                lines += [f"{pad}}} else {{", *self.block(indent + 1, depth)]
            return [*lines, f"{pad}}}"]
        if choice < 0.72:
            name = r.choice(self.LISTS)
            if self.known(name):
                return [f"{pad}t = t + 1"]
            make = r.choice(["vector()", "vector()", "vector(8)", "vector(n)", "array(4)", "heap(n + 4)", "array(data.len + 4)"])
            self.scopes[-1][name] = "vector" if "vector" in make else "buffer"
            fill = f"push(mut {name}, {self.number(1)})" if "vector" in make else f"{name}[t % 4] = ({self.number(1)}) & 255"
            lines = [f"{pad}{name} = {make}", f"{pad}{fill}", f"{pad}t = t * 3 + {name}[0] + {name}.len"]
            if r.random() < 0.15 and not self.known("moved"):
                self.scopes[-1]["moved"] = self.scopes[-1].pop(name)
                self.scopes[-1][name] = "gone"
                lines += [f"{pad}moved = move {name}", f"{pad}t = t + moved.len"]
            return lines
        if choice < 0.76 and depth:
            return [f"{pad}if t % 97 == 3 {{ return t }}"]
        if depth >= 3:
            return [f"{pad}t = t ^ {self.number(1)}"]
        free = [n for n in ("i", "j", "h", "x", "k") if not self.known(n)]
        if not free:
            return [f"{pad}t = t + 2"]
        i = r.choice(free[:2] + free)
        whole = r.random() < 0.6
        bound = r.choice(["data.len", "n"]) if whole else r.choice(["3", "n / 2", "n & 7", "5"])
        self.scopes.append({i: "u64"})
        self.fixed.add(i)
        if whole or bound == "n / 2":
            self.walked.append(i)
        shape = r.random()
        if shape < 0.75:
            lines = [f"{pad}for {i} in 0..{bound} {{", *self.block(indent + 1, depth + 1), f"{pad}}}"]
        else:
            # The bound of a counting loop is a name, since the body may change it.
            more = r.choice(["", "", " && t != 5"])
            lines = [f"{pad}{i} = 0", f"{pad}while {i} < {bound}{more} {{", *self.block(indent + 1, depth + 1),
                     f"{pad}    {i} = {i} + 1", f"{pad}}}"]
        if whole or bound == "n / 2":
            self.walked.pop()
        self.fixed.discard(i)
        self.scopes.pop()
        if shape >= 0.75:
            self.scopes[-1][i] = "u64"
            self.fixed.add(i)
            if r.random() < 0.6:
                lines.append(f"{pad}t = t * 7 + {i}")
        return lines

    def source(self):
        body = []
        while self.budget > 0:
            self.budget -= 1
            body += self.statement(1, 0)
        shown = "".join(f"    t = t * 31 + {n}\n" for n in self.names("u64"))
        shown += "".join(f"    print({n})\n" for n in self.names("string"))
        mark = "mut " if self.write else ""
        test = self.r.choice(["a > 3 && b < 90", "a > b || b == 7", "a & 3 == 1 && b > a", "a == b || a > 9"])
        step = self.r.choice(["c = a * 3\n    c = c ^ b\n    return c + a", "return (a ^ b) * 5", "c = a + b\n    return c / 3"])
        return (f"fn small(a: u64, b: u64) -> bool {{ return {test} }}\nfn mix(a: u64, b: u64) -> u64 {{\n    {step}\n}}\n"
                f"fn work({mark}data: {self.kind}, n: u64) -> u64 {{\n    t = 1\n" + "\n".join(body) + f"\n{shown}    return t\n}}\n"
                + calls(self.kind, f"print(work({mark}data, {{n}}))", [1, 2, 7, 9]))


def wild(count=150, first=0):
    for seed in range(first, first + count):
        yield Wild(seed).source()


GROUPS = {"walks": walks, "names": names, "counts": counts, "masks": masks, "literals": literals, "texts": texts,
          "allocations": allocations, "repeats": repeats, "places": places, "helpers": helpers, "wild": wild}


def attempt(explain, source):
    """Return every program that one suggestion or all of them lead to."""
    found = []
    first = explain(source)
    for remark in filter(holds, first):
        for text in variants(source, remark):
            # A read that left an inner loop can leave the next one too.
            same = [[r[k] for k in ("code", "reason", "loop_depth")] for r in (*first, None, *explain(text)) if r]
            this = [remark[k] for k in ("code", "reason", "loop_depth")]
            if same[len(first):].count(this) >= same[:len(first)].count(this):
                raise ValueError(f"the remark stays after: {remark['suggestion']}\n{text}")
            found.append((remark, text))
    # Follow the first exact edit until none is left.
    text, remarks = source, first
    for _ in range(80):
        steps = [k for r in filter(holds, remarks) for k in variants(text, r)[:1]]
        if not steps:
            break
        text = steps[0]
        remarks = explain(text)
    else:
        raise ValueError(f"the suggestions never end:\n{text}")
    if text != source and all(text != t for _, t in found):
        found.append((None, text))
    return first, found


def bundle(folder, sources):
    """Write each program as a module and one entry that runs them in turn."""
    folder.mkdir(parents=True)
    entry = []
    for k, source in enumerate(sources):
        head, _, tail = source.rpartition("fn main() {")
        (folder / f"p{k}.vel").write_text(f"{head}fn run() {{{tail}")
        entry.append(f'    print("## {k}")\n    p{k}.run()\n')
    path = folder / "main.vel"
    path.write_text("".join(f"import p{k}\n" for k in range(len(sources))) + "fn main() {\n" + "".join(entry) + "}\n")
    return path
