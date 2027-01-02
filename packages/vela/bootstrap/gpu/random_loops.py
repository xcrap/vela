"""Random loops for random_loops_test.py, close to what the shader got wrong before.

    addresses   indices that subtract, and signed numbers that a power of two divides
    shared      iterations that change the same element, or nearly do it in one step
    quotients   indices that divide by an argument or a length, which may be zero, and stops after a store

Each loop is a function. Those of one family take the same arguments. A program
of the first two families runs all its loops in a row, and each starts from the
same arrays. The loops of the third may end the program, so main.vel chooses one.
"""
from collections import namedtuple

# arguments: of every loop. call: what main passes. setup: the arrays, for the sizes n and m. changed: those that a loop stores to.
Family = namedtuple("Family", "loop arguments call setup changed")
ELEMENTS = {"u8[]": ("h ^ u64({})", "i & 255"), "u32[]": ("h ^ u64({})", "u32(i * 2654435761 & 4294967295)"), "u64[]": ("h ^ {}", "i * 11400714819323198485")}
# Random words and the f32 number 1.5. See program for the other f32 numbers.
WORDS = """    v = 88172645463325252 + m
    for i in 0..w.len {
        v = v ^ (v << 13)
        v = v ^ (v >> 7)
        v = v ^ (v << 17)
        a[i] = u32(v >> 31 & 4294967295)
        w[i] = v >> ((v & 1) * (v >> 9 & 63))
        x[i] = v >> 23 & 255
        f[i] = f32(1.5)
    }
"""

SMALL = (127 - 60) << 23  # 2^-60, below what the quick version accepts. See vela_enough in prelude.vel.


def counted(r, counters, i):
    """A number below 300, or the negative of one, that often depends on an inner loop."""
    e = r.choice(counters * 3 + [f"(w[{i}] & 15)", f"u64(a[{i}] & u32(7))", f"(x[{i}] & 15)", f"{i} % 9", f"popcount(w[{i}])", f"u64(u32({i}) % u32(11))"])
    return r.choice([e] * 6 + [f"({e} + 1)", f"({e} ^ 1)", f"({e}) * 3", f"({e} << 1)", f"({e} >> 1 << 1)", f"({e} & 7)", f"({e} | 1)", f"(90 - ({e}))",
                               f"u64(u32({e}) * u32(3))", f"u64(u32({e}) + u32(2))", f"({e}) / 3 * 3", f"(0 - {e})", f"~({e})", f"u64(i64({e}) - i64(9))"])


def signed(r, e, i, depth=0):
    """An i64 that a power of two divides, often more than once."""
    number = r.choice([f"i64({e})", f"i64({e}) - i64({r.choice((3, 40, 200, 70000))})", f"i64(w[{i}])", f"i64(u64(a[{i}]))", f"i64(w[{i}] ^ 9223372036854775808)",
                       f"i64(x[{i}]) - i64(128)", f"i64({e}) * i64(w[{i}])", f"i64({i}) - i64(n / 2)"])
    if depth < 2 and r.random() < 0.4:
        number = signed(r, e, i, depth + 1)
    return f"(({number}) {r.choice('/%')} i64({1 << r.choice((1, 1, 2, 3, 4, 8, 8, 16, 31, 32, 33, 52, 62))}))"


def remainder(r, e, i):
    """The same as a number from 0 to 255, for an index."""
    k = r.choice((1, 2, 4, 16, 64, 128))
    return r.choice([f"u64({signed(r, e, i)} % i64({k}) + i64({k}))", f"u64(i64({k}) - {signed(r, e, i)} % i64({k}))", f"(u64({signed(r, e, i)}) & 255)",
                     f"(u64({signed(r, e, i)}) % 200)", f"u64((i64({e}) + i64({i} % 64)) / i64({r.choice((2, 4, 8))}))"])


def place(r, counters, i):
    """An index that subtracts. Its terms are below 300 each, so 900 more keep it inside."""
    e = r.choice([i, i, f"({i} + m)", f"({i} + 300)", f"({i} + u64(k))", f"(w[{i}] % 5000)", f"u64(a[{i}] & u32(4095))", "n / 2", f"({i} / 9)", f"({i} * 3 / 4)", "base"])
    for _ in range(r.choice((1, 1, 2))):
        term = counted(r, counters, i) if r.random() < 0.4 else remainder(r, r.choice(counters), i)
        e = f"({term} + {e})" if r.random() < 0.1 else f"({e} {r.choice('--+')} {term})"
        if r.random() < 0.2:
            e = f"({e} {r.choice('+-')} {r.choice(('1', 'u64(k)', 'm', 'u64(j)'))})"
    return e + " + 900" if r.random() < 0.8 else "900 + " + e


def store(r, test):
    """A loop over rows and columns, or over one range, that stores bytes at places that subtract."""
    if r.random() < 0.3:
        at = r.choice(("i", "i * 2", "i * u64(j)", "(r - i)", "(u64(k) + r - i)", "(u64(j) * r - i * 7)"))
        for _ in range(r.choice((1, 2))):
            at += r.choice((" + m - u64(k)", " + 100 - u64(j)", " + 64", " + u64(k)"))
        return ["for i in 0..r {", test("i"), f"z[{at}] = x[i]", "}"]
    row, columns = r.choice((("8", "8"), ("W", "W"), ("W", "u64(k)"), ("W", "8"), ("W", "45"), ("(u64(j) + 1)", "8"), ("45", "u64(k)")))
    at = f"y * {row}"
    for _ in range(r.choice((1, 2, 2, 3))):
        at += r.choice((" + u64(k)", " + u64(j)", " + m", " + 100", " + 50 - u64(j)", " + 3", " + (m - u64(k))"))
    at += f" + {columns} - c" if r.random() < 0.75 else " + c"
    body = [f"z[{at}] = x[y * 8 + c]"] if r.random() < 0.6 else [f"at = {at}", "z[at] = x[y * 8 + c]"]
    if r.random() < 0.3:
        body = ["if x[y * 8 + c] & 1 == 1 {", *body, "}"]
    return ["for y in 0..r - 12 {", f"for c in 0..{columns} {{", test("c"), *body, "}", "}"]


def behind(r, test):
    """Rows of bytes that the checked version stored 4 GiB too far without ^ zero: the counter is
    subtracted in the middle of the sum, and a row is as long as an argument says."""
    columns = r.choice(("3", "5", "u64(k)"))
    terms = r.choice(([" + 50", " + (m - u64(k))", f" + {columns}"], [" + 3", " + u64(j)", " + u64(k)"]))
    terms.insert(r.choice((1, 1, 3)), " - c")
    at = "y * W" + "".join(terms)
    body = [f"at = {at}", "z[at] = y & 255"] if r.random() < 0.6 else [f"z[{at}] = y & 255"]
    outside = r.random() < 0.4
    return ["for y in 0..r - 12 {", test("y") if outside else "", f"for c in 0..{columns} {{", "" if outside else test("c"), *body, "}", "}"]


def address(r, real):
    """A loop that loads, stores or updates at a place that subtracts. With real it tests an f32, which
    leaves it only the checked version. Returns its kind and its lines."""
    def test(i): return f"if f[{i}] > f32(9.0) {{ continue }}" if real else ""
    kind = r.choice(("load", "load", "load", "store", "store", "update"))
    if kind == "store":
        return kind, r.choice((store, store, behind))(r, test)
    turns = r.choice(("w[i] % 6", "6", "u64(a[i] & u32(7))", "(w[i] - w[i + 1]) % 6", "u64(j)", "x[i] & 3"))
    base = "base = " + r.choice(("i + 64", "w[i] % 4000 + 8", "i * 3 / 4 + u64(k)", "n / 3 + x[i]"))
    own = r.random() < 0.4
    counter = "u64(q)" if own else "c"
    at = place(r, [counter], "i")
    if kind == "load":
        array, item = r.choice((("x", "{}"), ("x", "{}"), ("x", "{}"), ("a", "u64({})"), ("w", "{}")))
        if r.random() < 0.4:
            body = [f"at = {at}", f"s = s * 31 + {item.format(array + '[at]')}"]
        else:
            body = [f"s = s * 31 + {item.format(f'{array}[{at}]')}"]
        if r.random() < 0.5:
            body.append(f"s = s ^ u64({signed(r, counter, 'i')})")
        if r.random() < 0.2:
            body.append(f"if {signed(r, counter, 'i')} {r.choice(('<', '>', '==', '!='))} i64({r.choice((0, 1, 7))}) {{ s = s + u64(i64(s) / i64({1 << r.randrange(1, 63)})) }}")
    else:
        array, item = r.choice((("wide", f"u64({signed(r, 'i', 'i')})"), ("big", "a[i]"), ("big", "u32(1)"), ("wide", "w[i]"), ("wide", "1"), ("wide", "w[i]")))
        body = [f"{array}[{at}] = {array}[{at}] + {item}"] if r.random() < 0.4 else [f"at = {at}", f"old = {array}[at]", f"{array}[at] = old + {item}"]
    inner = ["q = u32(0)", f"while q < u32({turns}) {{", *body, "q = q + u32(1)", "}"] if own else [f"for c in 0..{turns} {{", *body, "}"]
    return kind, ["for i in 0..n - 4000 {", test("i"), base, "s = 0", *inner, "z[i] = s & 255" if kind == "load" else "", "}"]


class Shared:
    """Loops whose iterations change elements that others change as well."""
    INDICES = ("j", "j", "j", "j", "l", "l", "jj", "jj", "w[i] % m", "(z >> 3) % m", "i / 3 % m", "m - 1", "slot(z, m)", "0", "i % m", "u64(out[i]) % m")
    NARROW = ("u32(1)", "x0", "x0", "u32(4294967295)", "x0 * u32(3)", "u32(i & 255)", "(x0 >> 3)")
    WIDE = ("1", "z", "z", "4294967295", "4294967296", "(z << 32)", "18446744073709551615", "u64(x0)", "i", "(z >> 32)", "z * 3", "9223372036854775808")

    def __init__(self, r, real):
        self.r, self.names = r, 0
        groups = [self.update() for _ in range(r.choice((1, 1, 1, 2, 2, 3)))]
        body, mixed = [], r.random() < 0.35
        while any(groups):
            left = [group for group in groups if group]
            body.append((r.choice(left) if mixed else left[0]).pop(0))
        if real:
            # It ends the device's loop somewhere between the updates if f[i] is no ordinary number.
            at = r.randrange(len(body) + 1)
            body[at:at] = ["e = f[i] * f32(0.5)", "if e > f32(1000.0) { out[i] = u32(3) }"]
        shape = r.random()
        if shape < 0.12: body = [f"for c in 0..{r.choice((1, 2, 3))} {{", *body, "}"]
        elif shape < 0.2: body = ["if x0 & u32(3) != u32(1) {", *body, "}"]
        head = r.choice(("for i in 0..n {",) * 6 + ("for i in 0..a.len {", "for i in 1..n {"))
        self.lines = [head, "j = w[i] % m", "l = u64(a[i] >> 7) % m", "jj = w[i] % m", "x0 = a[i]", "z = w[i]", *body, "}"]

    def name(self, kind):
        self.names += 1
        return f"{kind}{self.names}"

    def value(self, array):
        return self.r.choice(self.WIDE if array == "wide" else self.NARROW)

    def combined(self, old, array, ops):
        """An expression that is an update of the element old, or nearly one."""
        r = self.r
        op, value, other = r.choice(ops), self.value(array), self.value(array)
        literal = (lambda n: str(n)) if array == "wide" else (lambda n: f"u32({n})")
        p = r.random()
        if p < 0.5: return f"{old} {op} {value}"
        if p < 0.62 and op != "-": return f"{value} {op} {old}"
        if p < 0.8: return f"{old} {op} {value} {r.choice(ops)} {other}" if "+" in ops else f"({old} {op} {value}) {op} {other}"
        return r.choice((f"{value} - {old}", f"{old} {op} {old}", f"({old} {op} {value}) {r.choice('|&^+')} {other}", f"{old} * {literal(3)}",
                         f"{value} - ({old} - {other})", f"({old} {op} {value}) + ({other} {r.choice('&|')} {literal(7)})"))

    def between(self, array, ops, index):
        """A statement in the middle of an update, which may or may not matter."""
        r = self.r
        element = f"{array}[{r.choice(self.INDICES)}]"
        lines = r.choice(([f"out[i] = {r.choice(('x0', 'u32(5)', 'x0 + u32(i & 7)'))}"], [f"{self.name('f')} = z * 5 + 1"],
                          [f"jj = {r.choice(('(jj + 1) % m', 'l', 'jj'))}"], ["x0 = x0 + u32(1)"], [f"{element} = {element} {ops[0]} {self.value(array)}"],
                          [f"out[i] = u32({element}{' & 4294967295' if array == 'wide' else ''})"], ["if x0 & u32(1) == u32(0) { continue }"],
                          ["if x0 & u32(1) == u32(0) { out[i] = u32(9) }"], ["z = z ^ 12345"]))
        # Often change what the index is made of, between the read and the store.
        if index == "jj" and r.random() < 0.5: lines.append(r.choice(("jj = (jj + 1) % m", "jj = l", "jj = j")))
        if "out" in index and r.random() < 0.5: lines.append(r.choice(("out[i] = x0", "out[i] = u32(i & 1023)")))
        return lines

    def update(self):
        r = self.r
        array = r.choice(("bins", "bins", "wide", "wide", "wide", "more"))
        ops = r.choice(("+", "+", "+", "+-", "+-", "|", "^", "&"))
        index = r.choice(self.INDICES)
        # Nearly always the same index, sometimes one that is often equal.
        again = index if r.random() < 0.88 else r.choice(("j", "l", "jj", "(j + 1) % m", "m - 1", index + " / 1"))
        element, target = f"{array}[{index}]", f"{array}[{again}]"
        def some(p): return self.between(array, ops, index) if r.random() < p else []
        form = r.random()
        if form < 0.2:
            return [f"{element} = {self.combined(target, array, ops)}"]
        old, new = self.name("old"), self.name("next")
        if form < 0.55:
            lines = [f"{old} = {element}", *some(0.5), f"{target} = {self.combined(old, array, ops)}"]
            if r.random() < 0.1: lines.insert(r.randint(1, len(lines) - 1), f"{old} = {self.value(array)}")
            return lines
        if form < 0.75:
            lines = [f"{new} = {self.combined(element, array, ops)}", *some(0.5), f"{target} = {new}"]
            if r.random() < 0.07: lines.append(f"{array}[{r.choice(self.INDICES)}] = {new}")
            return lines
        if form < 0.92:
            return [f"{old} = {element}", *some(0.3), f"{new} = {self.combined(old, array, ops)}", *some(0.3), f"{target} = {new}"]
        last = f"{target} = {self.combined(old, array, ops)}"
        return [f"{old} = {element}", r.choice((f"for d in 0..2 {{ {last} }}", f"if x0 & u32(1) == u32(0) {{ {last} }}",
                                                f"if x0 & u32(1) == u32(0) {{ {last} }} else {{ {last} }}"))]


def shared(r, real):
    return "update", Shared(r, real).lines


def divided(r, names, depth=0):
    """An index that divides, often by something that can be zero."""
    e = r.choice(["i", "i", "i", "(i + 3)", "(i * 2)", "w[i] % 4000", "(a.len - 1)", "(out.len - 1)", "i % 50", "(299 - i)"] + names)
    if depth < 2 and r.random() < 0.35:
        e = divided(r, names, depth + 1)
    by = r.choice(["n"] * 5 + ["m", "m", "x.len", "a.len", "p", "p", "7", "(n + k)", "(n / k)", "(n / m)", "(i / n + 1)", "(n - k)", "(n & 7)", "(n % m)", "(n * m)",
                               "(m * 2)", "(n | 1)", "(n >> 1)", "u64(u32(n & 65535))", "part(n, m)", "(i / n)", "(n + 1)"] + names * 2)
    e = r.choice([f"{e} / {by}"] * 6 + [f"part({e}, {by})", f"{e} % {by}", e, e])
    if r.random() < 0.25:
        e = f"({e}) * {r.choice(('m', 'n', 'k', '3', 'x.len'))} + {r.choice(('i % n', 'i % m', 'k', '0', 'i / n', '1'))}"
    return f"({e})"


def late(r):
    """A loop that may have to stop after it changed its own element. Running such an iteration
    again would change the element back, and then nothing stops it."""
    change = f"out[i] = out[i] ^ u32({r.choice(('i * 7', 'w[i] & 255', 'i + k', 'w[i] % (n + 1)'))} & 4095)"
    at = f"u64(out[i]) {r.choice(('+ k', '/ n', '+ i % 9', '* 2', '+ m', '% n', ''))}"
    item = f"s = s * 31 + {r.choice((f'u64(a[{at}])', f'x[{at}]'))}"
    form = r.random()
    if form < 0.4: lines = [f"if {r.choice(('w[i] & 1 == 0', 'i % 3 != 1', 'n > 0'))} {{", change, "}", item]
    elif form < 0.7: lines = [f"for c in 0..{r.choice(('1', '3', '(k & 7) + 1'))} {{", change.replace("i * 7", "i * 7 + c"), "}", item]
    else: lines = [f"for c in 0..{r.choice(('3', '5'))} {{", change, item, "}"]
    return "late", ["for i in 0..out.len {", "s = i", *lines, r.choice(("z[i] = s & 255", "out[i] = out[i] + u32(s & 7)")), "}"]


def quotient(r, real):
    """A loop that loads at such indices, also under conditions and in inner loops."""
    if r.random() < 0.3:
        return late(r)
    names, lines = [], [f"p = {r.choice(('n', 'n', 'm', 'n / m', 'n + 1', 'n + k', 'i / n', 'x.len', 'n * 2', 'i % n', 'n - 1'))}", "s = i"]
    if r.random() < 0.15: lines.append(f"p = p {r.choice('+*-')} {r.choice(('1', 'k', '9223372036854775808'))}")
    if r.random() < 0.5:
        lines.append(f"y = {divided(r, [])}")
        names.append("y")
    def item(): return f"s = s * 31 + " + (f"u64(a[{divided(r, names)}])" if r.random() < 0.7 else f"x[{divided(r, names)}]")
    for t in range(r.choice((1, 1, 2, 3))):
        form = r.random()
        if form < 0.5: lines.append(item())
        elif form < 0.65: lines.append(f"if {r.choice(('w[i] & 1 == 1', 'n > 0', 'n > 0 && m > 0', 'i > 9', 'n != 0', 'p > 0'))} {{ {item()} }}")
        elif form < 0.85:
            names.append(f"c{t}")
            lines += [f"for c{t} in {r.choice(('0', '1', '1', '(k & 7)', '(n & 3)'))}..{r.choice(('(n & 7)', '6', '(m & 7) + 2', '(w[i] & 3) + 1'))} {{", item(), "}"]
            names.pop()
        else: lines += [f"if {r.choice(('s & 1 == 0', 'i == 7'))} {{ continue }}", item()]
    return "quotient", ["for i in 0..out.len {", *lines, r.choice(("out[i] = u32(s & 4294967295)", "out[i] = u32(s & 4294967295)", "z[i] = s / n & 255")), "}"]


ADDRESSES = Family(
    address, "x: u8[], a: u32[], w: u64[], f: f32[], n: u64, r: u64, W: u64, m: u64, k: u32, j: u32, mut z: u8[], mut big: u32[], mut wide: u64[]",
    "x, a, w, f, n, n / m, m, 300, u32(45), u32(7), mut z, mut big, mut wide",
    "    x = heap(n)\n    a = u32s(n)\n    w = array(n)\n    f = f32s(n)\n    z = heap(n)\n    big = u32s(n)\n    wide = array(n)\n", "z: u8[], big: u32[], wide: u64[]")
SHARED = Family(
    shared, "x: u8[], a: u32[], w: u64[], f: f32[], n: u64, m: u64, mut bins: u32[], mut more: u32[], mut wide: u64[], mut out: u32[]",
    "x, a, w, f, n, m, mut bins, mut more, mut wide, mut out",
    "    x = heap(n)\n    a = u32s(n)\n    w = array(n)\n    f = f32s(n)\n    out = u32s(n)\n    bins = u32s(m)\n    more = u32s(m)\n    wide = array(m)\n",
    "bins: u32[], more: u32[], wide: u64[], out: u32[]")
QUOTIENTS = Family(quotient, "a: u32[], x: u8[], w: u64[], n: u64, m: u64, k: u64, mut out: u32[], mut z: u8[]", None, None, "out: u32[], z: u8[]")
HELPERS = "fn part(a: u64, b: u64) -> u64 { return a / b }\nfn slot(z: u64, m: u64) -> u64 { return (z >> 5) % m }\n"


def function(family, name, lines):
    text, depth = f"fn {name}({family.arguments}) {{\n", 1
    for line in lines:
        if not line: continue
        if line == "}": depth -= 1
        text += "    " * depth + line + "\n"
        if line.endswith("{"): depth += 1
    return text + "}\n"


def show(family):
    """A function that prints a checksum of the arrays and gives them the values that each loop starts from."""
    arrays = [part.split(": ") for part in family.changed.split(", ")]
    text = f"fn show(title: string, {', '.join(f'mut {name}: {t}' for name, t in arrays)}) {{\n    h = 1469598103934665603\n"
    for name, t in arrays:
        mixed, first = ELEMENTS[t]
        text += f"    for i in 0..{name}.len {{\n        h = ({mixed.format(name + '[i]')}) * 1099511628211\n        {name}[i] = {first}\n    }}\n"
    return text + '    print(title + " " + text(h))\n}\n'


def program(family, loops, sizes):
    """Run every loop for all sizes, first with ordinary f32 numbers, then with numbers that the quick version leaves
    to the checked one, and then with one that the device cannot hold, where it has to give up after it stored a lot."""
    passed = ", ".join("mut " + part.split(":")[0] for part in family.changed.split(", "))
    text = HELPERS + "".join(function(family, name, lines) for name, _, lines in loops) + show(family) + "fn run(n: u64, m: u64) {\n" + family.setup + WORDS
    text += f'    show("start", {passed})\n    for turn in 0..3 {{\n'
    for name, _, _ in loops:
        text += f"        {name}({family.call})\n        show(\"{name}\", {passed})\n"
    text += f"        for i in 0..n {{ f[i] = f32FromBits(u32({SMALL})) }}\n        if turn == 1 {{\n            f[n / m / 2] = f32FromBits(u32(1))\n            f[n / 3] = f32FromBits(u32(1))\n        }}\n    }}\n}}\nfn main() {{\n"
    return text + "".join(f"    run({n}, {m})\n" for n, m in sizes) + "}\n"


def chosen(family, loops):
    """Run the loop that the first argument names, with n, m, k and the lengths of a and x from the others."""
    text = HELPERS + "".join(function(family, name, lines) for name, _, lines in loops) + show(family)
    text += "fn number(at: u64) -> u64 {\n    n = 0\n    given = arg(at)\n    for c in given { n = n * 10 + (c - 48) }\n    return n\n}\n"
    text += "fn main() {\n    n = number(2)\n    m = number(3)\n    k = number(4)\n    a = u32s(number(5))\n    x = heap(number(6))\n    w = array(300)\n    out = u32s(300)\n    z = heap(300)\n"
    text += "    for i in 0..a.len { a[i] = u32(i * 2654435761 & 4294967295) }\n    for i in 0..x.len { x[i] = i * 77 & 255 }\n    for i in 0..w.len { w[i] = i * 11400714819323198485 }\n"
    text += "    which = number(1)\n" + "".join(f"    if which == {at} {{ {name}(a, x, w, n, m, k, mut out, mut z) }}\n" for at, (name, _, _) in enumerate(loops))
    return text + '    show("end", mut out, mut z)\n}\n'
