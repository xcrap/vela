"""Compare whole programs where Vela types part of an expression.

exprtypes_cases.py tests the walk by itself. Here the host continues at the
first node that Vela does not read, and scopes, moves and loans keep changing
the names it sees. The first error in evaluation order must still win.
"""
from concurrent.futures import ThreadPoolExecutor
from itertools import combinations
import re
import subprocess

HEAD = """struct Item { name: string, n: u64 }
struct Pair { n: u64 }
fn id(n: u64) -> u64 { for i in 0..1 { print(i) }; return n }
fn tiny(n: u64, m: u64) -> u64 { s = n * 2; return s + m }
fn show(s: string, n: u64) -> string { return s + text(n) }
fn word(n: u64) -> Result<u64> { return success(n) }
"""
PROBE = """fn probe(a: u64, b: u64, c: u64, d: u64, e: u64, s: string, view: u8[], item: Item) -> Result<u64> {
    none = []
    gone = heap(1)
    owner = move gone
    lent = heap(2)
    for mut q in lent {
        %s
    }
    return success(owner.len + a)
}
fn main() { print(1) }
"""
# Operands with a period are replaced one or two at a time. Each expression
# mixes typed indexes and fields with calls where the host continues the walk.
MIXED = (
    "x = id(.a + 1) + view[.b ^ 1] * tiny(.c - 1, item.n + .d) - (.e << id(3)) / (.a | 1)",
    'x = "x" + text(.a * 2) + show("y" + text(.b), .c + id(.d)) + text(.e) + s',
    "x = .a < 3 && view[.b] == .c || !(id(.d) > .e) && item.name == s",
    "return success(.a + word(.b)? * .c - item.n + (word(.d)? & .e))",
    "view2 = [.a & 1, .b & 1, id(.c) & 1, .d & 1]",
    "if .a > id(.b) { print(.c) } else { print(tiny(.d, 1) + .e) }",
)
FAULTS = {
    "missing": "unknown_name", "gone": "use_after_move", "lent": "borrow_conflict", "view": "buffer_copy",
    "(1 / none.len)": "invalid_constant", "id(1, 2)": "arity",
    # Whether these fit depends on the operand they replace.
    '"t"': ..., "true": ..., "-1": ...,
}
# A body of main and the code of its first error, or None. A semicolon, which
# Vela does not have, stands for a newline here and in FUNCTIONS.
SCOPES = {
    "sibling blocks": ('if arg(1) == "" { x = 1; print(x + 1) } else { x = "s"; print(x + "t") }\n'
                       "x = 1.5\nprint(x * 2.0)", None),
    # The host would also miss a stale name. The operand after it tells which
    # side found the first error.
    "left a block": ('if arg(1) == "" { x = 1 }\nprint(x + "a")', "unknown_name"),
    "left a constant": ("if true { none = [] }\nprint(1 / none.len)", "unknown_name"),
    "loop variable again": ("n = heap(2)\nfor i in 0..3 { for j in 0..i { print(i * j) } }\n"
                            "for i in n { print(i + 1) }\nfor mut i in n { i = i + 2 }\n"
                            'for j in 0..2 { print("j" + text(j)) }', None),
    "left a loop": ('for i in 0..3 { print(i + 1) }\nprint(i + "a")', "unknown_name"),
    "left two loops": ("for i in 0..3 { for j in 0..3 { k = i + j; print(k) }; print(1 + k) }", "unknown_name"),
    "float elements": ("a = floats(3); for mut x in a { x = x + 1.0; if x == 1.0 { continue }; break }; "
                       "print(a[a.len - 1] + 1.0)", None),
    "float index mismatch": ("a = floats(2); print(a[0] + 1)", "type_mismatch"),
    "float loan": ("a = floats(2); for mut x in a { if x == 0.0 { print(a[0]) } }", "borrow_conflict"),
    "moved float": ("a = floats(2); b = move a; print(b[1] + a[0])", "use_after_move"),
    "loan ends": ("n = heap(3)\nfor mut i in n { i = 1 }\nprint(n.len + n[0])", None),
    "loan holds": ("n = heap(3)\nfor mut i in n { if i == 0 { print(1 + n.len) } }", "borrow_conflict"),
    "nested loan": ("n = heap(3)\nm = heap(2)\nfor mut i in n { for mut j in m { j = i }; i = m.len + 1 }\n"
                    "print(m.len + n.len)", None),
    "moved": ("n = heap(3)\nm = move n\nif m.len > 1 { print(2 * n.len) }", "use_after_move"),
    "moved in a block": ("if true { n = heap(3); m = move n; print(m.len + 1) }\nn = 2\nprint(n + 1)", None),
    # The scope's hash table grows with the names and forgets the ones of a block.
    "many names": ("a = 1\nif a == 1 { " + "; ".join(f"v{i} = {i}" for i in range(70)) +
                   "; print(a + v0 + v69) }\nb = 2\nprint(a + b)\nprint(b + v69)", "unknown_name"),
    # These two names have the same length and hash, see exprLookup.
    "equal hashes": ("aota = heap(2)\nflzv = 3\nfor mut i in aota { i = flzv + 1 }\n"
                     "print(aota.len + flzv)", None),
    "constant length": ("none = []\nif true { print(1 / none.len) }", "invalid_constant"),
    "constant moved": ("none = []\nkept = move none\nprint(1 / (kept.len + 0))", "invalid_constant"),
    "length after loan": ("none = [1]\nfor mut i in none { i = 2 }\nprint(1 / (none.len - 1))", "invalid_constant"),
    "variable divisor": ("zero = 0\nprint(1 / zero)", None),
    "assigned constant": ("x = 1\nx = 2 * 3 - 4\nx = x + (7 & 3)\nprint(x)\ny = -3\ny = -5\nprint(y)", None),
    "byte range": ("x = [1 + 2, 255 + 1]", "invalid_constant"),
    "moved base first": ("a = [1]; b = move a; print(a[missing] + b[0])", "use_after_move"),
    "loan before index": ("a = [1]; for mut n in a { print(a[id(1, 2)]) }", "borrow_conflict"),
    "bounds after move": ("a = [1]; b = move a; print(b[b.len] + missing)", "invalid_constant"),
    "bounds after loan": ("a = [1]; for mut n in a { n = 0 }; print(a[0 - 1])", "invalid_constant"),
    "index call first": ("a = [1]; print(a[id(1, 2)] + a[1])", "arity"),
    "nested field": ('p = Item("key", 2); print(p.name.len + missing)', "nested_field"),
    "held record": ('if true { p = Pair(2); print(p.n) }; p = Item("text", 7); print(p.name)', None),
    "field before call": ('p = Pair(2); a = [0]; print(a[p.other + id(1, 2)])', "unknown_field"),
    "result member": ('r = word(1); print(r.ok && r.other == 1)', "unknown_field"),
    "dynamic key": ('d = dict(); a = stringVector(); push(mut a, "k" + arg(1)); d[a[0]] = 2; '
                    'p = Pair(0); print(d[a[p.n]] + word(d[a[id(0)]])?)', None),
    "vector values": ('v = vector(); b = byteVector(); push(mut v, 3); push(mut b, 5); '
                      'print(pop(mut v) + pop(mut b))', None),
    "string pop in join": ('v = stringVector(); push(mut v, arg(1)); push(mut v, ","); '
                           'print(joinText(v, pop(mut v)))', None),
    "join shape before name": ('print(joinText(missing, mut later))', "arity"),
    "join type before separator": ('v = vector(); print(joinText(v, missing))', "type_mismatch"),
    "pop marker before name": ('print(pop(missing))', "borrow_mode"),
    "pop moved before arity": ('v = vector(); owner = move v; print(pop(mut v, missing))', "use_after_move"),
    "vector statements": ('v = stringVector(); push(mut v, "a"); joinText(v, ""); pop(mut v)', None),
    "dictionary reads": ('d = dict(); d["a"] = 2; print(hasKey(d, keyAt(d, 0))); '
                         'w = wordMap(); print(hasKey(w, valueAt(d, word(0)?)))', None),
    "dictionary marker before name": ('print(keyAt(missing, mut other))', "arity"),
    "dictionary before key": ('w = wordMap(); print(valueAt(w, missing))', "type_mismatch"),
    "moved dictionary": ('d = dict(); owner = move d; print(hasKey(d, missing))', "use_after_move"),
    "dictionary open key": ('w = wordMap(); v = vector(); push(mut v, 1); print(hasKey(w, pop(mut v)))', None),
    "dictionary open key first": ('d = dict(); print(valueAt(d, pop(mut missing)) + later)', "unknown_name"),
    "native outputs": ('d = dict(); out = array(32); internKey(mut d, "k"); '
                       'print(jsonRows(arg(1), "k", mut d, mut out) + jsonEvents(arg(2), mut out))', None),
    "native output same name": ('d = dict(); print(jsonRows("", "", mut d, mut d))', "type_mismatch"),
    "native statement output type": ('d = dict(); out = floats(3); jsonRows("", "", mut d, mut out)', "type_mismatch"),
    "native statement moved output": ('d = dict(); other = move d; internKey(mut d, missing)', "use_after_move"),
    "native output under shared loan": ('out = array(2); for n in out { jsonEvents("", mut out) }', "read_only"),
    "native output under exclusive loan": ('out = array(2); for mut n in out { print(jsonEvents("", mut out)) }', "borrow_conflict"),
    "native output after inline call": ('out = array(2); print(jsonEvents(text(tiny(1, 2)), mut out))', None),
    "native output after failed input": ('out = floats(1); print(jsonEvents(text(1 / 0), mut out))', "invalid_constant"),
    "dictionary statement": ('d = dict(); keyAt(d, "bad")', "type_mismatch"),
    "conversion before bounds": ('a = [1]; print(a[u64(-1)] + missing)', "invalid_constant"),
    "conversion type first": ('print(i64("⚓") + id(1, 2))', "type_mismatch"),
    "arity before operand": ('print(floatBits(mut missing))', "arity"),
    "nested conversions": ('p = Pair(2); print(u64(i64(f64(p.n + id(4)))) + popcount(p.n))', None),
    "preserve NaN bits": ('print(floatBits(fromBits(0x7ff8000000000042)))', None),
    "emit square root": ('print(1.0 / sqrt(0.0))', None),
    "records": ('p = Pair(1)\ni = Item("a", 2)\nprint(p.n + i.n)\ni = p', "type_mismatch"),
    "record operand": ('i = Item("a", 2)\nprint(1 + (i == i))', "type_mismatch"),
    "inlined names": ('s = "s"\nn = 1.5\nprint(tiny(2, 3) + 1)\nprint(s + text(n + 1.0))', None),
    "inlined operand": ('s = "s"\nprint(tiny(2, 3) + s)', "type_mismatch"),
    "propagated": ("print(word(2)? + 1)\nx = word(3)\nprint(x? + x?)", None),
    "propagated text": ("x = word(3)\nprint(\"a\" + x?)", "type_mismatch"),
    "propagated number": ("print(id(1)? + missing)", "type_mismatch"),
    "signed": ("x = i64(3)\nprint(x + 1 - (-2 * 4))\nprint(x < 9223372036854775807)", None),
    "signed limit": ("x = i64(3)\nprint(x + 9223372036854775808)", "integer_overflow"),
    "shift": ("x = i64(3)\nprint(x << 2)\nprint(x << x)", "type_mismatch"),
}
FUNCTIONS = {
    "propagation first": ("fn f() -> u64 { return word(1)? + missing }\nfn main() {}\n", "propagation"),
    "propagation of a name": ("fn f() -> u64 { x = word(1); return x? + missing }\nfn main() {}\n", "propagation"),
    "propagation later": ("fn f() -> u64 { return missing + word(1)? }\nfn main() {}\n", "unknown_name"),
    # A Result keeps the number of its struct, also when that is not the first.
    "nested value": ("struct Point { x: f64, y: f64 }\nstruct Box { point: Point, id: u64 }\n"
                     "fn main() { box = Box(Point(1.0, 2.0), 9); box.point.y = box.point.x; "
                     "print(f64(box.id) + box.point.y) }", None),
    "propagated record": ("fn pair() -> Result<Pair> { return success(Pair(1)) }\n"
                          "fn f(item: Item) -> Result<u64> { held = pair(); both = held?; return success(both.n + item.n) }\n"
                          'fn main() { print(f(Item("a", 2))?) }\n', None),
    "bad first member": ("struct Point { x: u64 }\nstruct Box { point: Point }\n"
                         "fn main() { b = Box(Point(1)); print(b.missing.x + other) }", "unknown_field"),
    "bad final member": ("struct Point { x: u64 }\nstruct Box { point: Point }\n"
                         "fn main() { b = Box(Point(1)); print(b.point.missing + other) }", "unknown_field"),
    "nested typed argument": ("struct Point { x: f64 }\nstruct Box { point: Point }\n"
                              "fn main() { b = Box(Point(1.0)); print(show(\"x\", b.point.x) + other) }",
                              "type_mismatch"),
    "qualified result and user type": ("fn take(n: i64, v: Result<u64>, item: Item) -> i64 { return n }\n"
                                       "fn main() { print(take(1, word(3), Item(\"a\", 2)) + 1) }", None),
    "shadowed by callback": ("fn id2(v: u64) -> u64 { return v }\n"
                             "fn f(word: fn(u64) -> u64) -> u64 { return word(1) + 1 }\n"
                             "fn main() { print(f(id2)) }", None),
    "call arity first": ("fn main() { print(show(missing) + other) }", "arity"),
    "call marker first": ("fn main() { print(show(\"a\", mut missing) + other) }", "borrow_mode"),
    "call first argument first": ("fn main() { print(show(1, mut missing) + other) }", "type_mismatch"),
    "call void before later operand": ("fn sink(n: u64) { print(n) }\n"
                                       "fn main() { print(sink(5) + missing) }", "void_value"),
    "call void checks arguments": ("fn sink(n: u64) { print(n) }\n"
                                  "fn main() { print(sink(false) + missing) }", "type_mismatch"),
    "inline constant first": ("fn zero() -> u64 { return 0 }\nfn main() { print(1 / zero() + missing) }",
                              "unknown_name"),
    "inline body first": ("fn main() { print(bad(3) + missing) }\n"
                          "fn bad(n: u64) -> u64 { return false + n }", "type_mismatch"),
    "inlined error": ("fn main() { print(leaf(1)) }\nfn leaf(n: u64) -> u64 { return n + m }\n", "unknown_name"),
    "inlined shadow": ("fn main() { m = 2; print(leaf(1) + m) }\nfn leaf(n: u64) -> u64 { return n + m }\n",
                       "unknown_name"),
    "closure": ("fn run(f: scoped fn(u64) -> u64) -> u64 { return f(2) + 1 }\n"
                "fn main() { k = 3; s = 1.5; print(run(fn[k](s) { t = s + k; return t * 2 }) + 1); print(s + 0.5) }\n",
                None),
    "closure name": ("fn run(f: scoped fn(u64) -> u64) -> u64 { return f(2) + 1 }\n"
                     "fn main() { k = 3; print(run(fn[](s) { return s + k })) }\n", "unknown_name"),
    "closure operand": ("fn run(f: scoped fn(u64) -> u64) -> u64 { return f(2) + 1 }\n"
                        "fn main() { k = 3; print(run(fn[k](s) { return s + 1.5 }) + missing) }\n", "type_mismatch"),
    "after a closure": ("fn run(f: scoped fn(u64) -> u64) -> u64 { return f(2) + 1 }\n"
                        "fn main() { k = 3; print(run(fn[k](s) { return s + k }) + s) }\n", "unknown_name"),
}


def programs():
    """Yield a name, a program and the code of its first error, None or ... for either."""
    for label in ("files", "sqlite.exec", "sqlite.query", "sqlite.batch", "sqlite.scan"):
        imports = "" if label == "files" else "import sqlite\n"
        low, high = (1, 2) if label == "files" else (2, 6)
        # Compare actual instructions as well as types. The overload changes
        # either the native symbol or the mode after the padded SQL bindings.
        for count in range(low, high + 1):
            args = ", ".join(f'arg({i})' for i in range(count))
            yield f"{label} {count}", imports + f"fn main() {{ print({label}({args})?) }}\n", None
        for args, code in (("", "arity"), ("1, mut missing", "type_mismatch"),
                           ('"São", mut missing', "borrow_mode"),
                           ('"a", text(pop(mut missing))', "unknown_name")):
            yield f"{label} {args}", imports + f"fn main() {{ print({label}({args})? + later) }}\n", code
        # A standalone statement goes straight to the emitter without a walk.
        yield f"{label} statement", imports + f"fn main() {{ {label}() }}\n", "arity"
    for name, (body, code) in SCOPES.items():
        yield name, f"{HEAD}fn main() {{\n{body}\n}}\n".replace(";", "\n"), code
    for name, (source, code) in FUNCTIONS.items():
        yield name, (HEAD + source).replace(";", "\n"), code
    for number, line in enumerate(MIXED):
        parts = re.split(r"\.([a-e])\b", line)
        slots = range(1, len(parts), 2)

        def fill(changes):
            line = "".join(changes.get(i, part) for i, part in enumerate(parts))
            return HEAD.replace(";", "\n") + PROBE % line

        yield f"mixed {number}", fill({}), None
        for slot in slots:
            for fault, code in FAULTS.items():
                yield f"mixed {number} {slot} {fault}", fill({slot: fault}), code
        # Of two errors the seed reports one. Kinds differ, so order shows.
        for one, two in combinations(slots, 2):
            yield f"mixed {number} {one} {two}", fill({one: "missing", two: "(1 / none.len)"}), "unknown_name"
            yield f"mixed {number} {two} {one}", fill({one: "(1 / none.len)", two: "missing"}), "invalid_constant"


def check(folder, seed, rebuilt):
    cases = list(programs())

    def run(job):
        index, (name, source, code) = job
        path = folder / f"walk_{index}.vel"
        path.write_text(source)
        rows = [[subprocess.run([driver, *command], capture_output=True, text=True) for command in
                 (["check", path, "--json"], ["asm", path])] for driver in (seed, rebuilt)]
        expected, actual = ([(done.returncode, done.stdout, done.stderr) for done in row] for row in rows)
        for command, before, after in zip(("check", "asm"), expected, actual):
            if before != after:
                raise ValueError(f"typing part of an expression changed {name} ({command}): "
                                 f"{before!r}, {after!r}\n{source}")
        found = re.search(r'"code":"(\w+)"', expected[0][1])
        found = found and found[1]
        if code is not ... and found != code:
            raise ValueError(f"wrong outcome for {name}: {found} instead of {code}\n{source}")
        if found is None and (expected[0][0] or expected[1][0] or not expected[1][1]):
            raise ValueError(f"no assembly for accepted {name}: {expected[0][2]}{expected[1][2]}\n{source}")
        return found is None

    with ThreadPoolExecutor(4) as pool:
        accepted = sum(pool.map(run, enumerate(cases)))
    print(f"Expressions typed in part matched {accepted} programs and {len(cases) - accepted} first errors")
