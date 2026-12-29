"""Compare statement-flow diagnostics and code from the seed and rebuilt drivers."""
import ctypes as c
import json
import subprocess
import sys


def field_plans(stage, linux):
    """Every valid start and width for a nested record in an eight-word destination."""
    word, size = c.c_uint64, c.c_size_t

    class FieldWrite(c.Structure):
        _fields_ = [("action", word), ("ty", word)]

    decide = getattr(stage, "vx_user.vela_field_write" if linux else "vela_field_write")
    decide.argtypes = [c.POINTER(word), size, *([c.c_char_p, size] * 3), word, word]
    decide.restype = FieldWrite
    outer = ord("#")
    nested = outer | (1 << 32)
    types = [ord("u"), ord("i"), ord("b"), ord("f"), ord("e") | (2 << 32)] * 2
    count = 0

    def probe(base, member, expected, ty=0, write=True, bound=outer):
        nonlocal count
        got = decide(fields, len(fields), labels, len(labels), base, len(base), member, len(member),
                     bound, write)
        want = ord(expected) if isinstance(expected, str) else expected
        if (got.action, got.ty) != (want, ty):
            raise ValueError(f"field write {start=} {width=} {base=} {member=} {write=} "
                             f"got {(got.action, got.ty)} instead of {(want, ty)}")
        count += 1

    for start in range(8):
        for width in range(1, 9 - start):
            prefix = [(f"a{i}".encode(), ord("s")) for i in range(start)]
            tail = [(f"b{i}".encode(), ord("B")) for i in range(8 - start - width)]
            inner = [(f"m{i}".encode(), types[i]) for i in range(width)]
            fields = (word * 32)()
            labels = b""
            for row, entries in enumerate((prefix + [(b"part", nested)] + tail, inner)):
                for i, (name, ty) in enumerate(entries):
                    at = 16 * row + 2 * i
                    fields[at], fields[at + 1] = len(labels) | len(name) << 32, ty
                    labels += name
            probe(b"", b"part", start, nested)
            for i, (name, ty) in enumerate(inner):
                probe(b"part", name, start + i, ty)
            for i, (name, ty) in enumerate(tail):
                probe(b"", name, start + width + i, ty)
            probe(b"part", b"m0", "R", write=False)
            probe(b"part", b"m8", "F", nested, write=False)
            probe(b"lost", b"m0", "G", outer, write=False)
            probe(b"part", b"m0", "H", bound=outer | 256)
            probe(b"", b"part", "N", bound=outer | 256)
    return count


def plans(folder):
    """Call the actual Vela decision with a tree and a one-entry scope."""
    linux = sys.platform == "linux"
    library = folder / "flow.dylib"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, folder / "front/flow.s", "-o", library], check=True)
    stage = c.CDLL(str(library))
    decide = getattr(stage, "vx_user.vela_statement" if linux else "vela_statement")
    word, size = c.c_uint64, c.c_size_t
    decide.argtypes = [c.POINTER(word), size, c.c_char_p, size, c.c_char_p, size,
                       c.POINTER(word), size, word, size]
    decide.restype = word
    # Name x, one hash bucket. Source also contains a fresh destination y.
    name = 1 << 32
    hashed = (1 ^ ord("x")) * 0x100000001b3
    link = ((hashed ^ (hashed >> 32)) & 0xffffffff) << 32
    cases = field_plans(stage, linux)

    def test(node, want, tag, ty, writable=True, byte=False, level=1, depth=1, fresh=False):
        nonlocal cases
        place = ord(tag) | writable << 8 | byte << 9 | level << 32
        scope = (word * 7)(1, 2, name, ty, 0, link, place)
        tree = (word * 10)(0, 0, 0, 0, 0, node, 0, name + fresh, name, 0)
        got = decide(tree, len(tree), b"xy", 2, b"x", 1, scope, len(scope), 1, depth)
        if got != ord(want):
            raise ValueError(f"statement plan {got} instead of {want} for {node=} {place=} {ty=}")
        cases += 1

    # Probe raw trees too. The expression link is word three, and a
    # Result<record> retains both owned fields and its final error word.
    class ReturnPlan(c.Structure):
        _fields_ = [("action", word), ("keep", word)]

    returns = getattr(stage, "vx_user.vela_return_plan" if linux else "vela_return_plan")
    returns.argtypes = [c.POINTER(word), size, word, word, word, size, word]
    returns.restype = ReturnPlan
    for node, child, tag, payload, action, width, mask in (
        (37, 0, "0", "0", "N", 0, 0), (37, 0, "u", "0", "!", 0, 0),
        (37, 0, "a", "0", "B", 0, 0), (38, 0, "u", "0", "M", 0, 0),
        (37, 2, "w", "0", "B", 0, 0), (37, 2, "F", "0", "B", 0, 0),
        (37, 2, "u", "0", "R", 1, 0), (37, 2, "s", "0", "R", 1, 1),
        (37, 2, "R", "0", "Y", 2, 3), (37, 2, "?", "B", "Y", 2, 3),
        (37, 2, "#", "0", "Y", 3, 5), (37, 2, "?", "#", "Y", 4, 13),
    ):
        tree = (word * 15)(0, 0, 0, 0, 0, node, 0, 0, child, 0, 1, 0, 0, 0, 0)
        got = returns(tree, len(tree), 1, ord(tag), ord(payload), 3, 5)
        if got.action != ord(action) | width << 8 or got.keep != mask:
            raise ValueError(f"return plan changed for {node=} {child=} {tag=} {payload=}")
        cases += 1

    # Assignment to new, scalar, contextual Result, unavailable and loop names.
    test(32, "N", "X", ord("u"), fresh=True)
    test(32, "S", "X", ord("s") | 256)
    test(32, "C", "X", ord("#") | 256 | (7 << 32))
    test(32, "M", "?", ord("m"), False)
    test(32, "L", "?", ord("l"), False)
    test(32, "R", "X", ord("u"), False)
    for ty, byte, want in (("u", True, "B"), ("u", False, "W"), ("f", False, "F")):
        test(32, want, "E", ord(ty), byte=byte)
    # A move from an outer block or a mutable parameter is forbidden.
    for tag in "BVSRDHNA":
        test(33, "M", tag, ord("a"), fresh=True)
        test(33, "o", tag, ord("a"), fresh=True, writable=False)
        test(33, "o", tag, ord("a"), fresh=True, depth=2)
        test(33, "o", tag, ord("a"), fresh=True, level=0, depth=0)
        test(33, "r", tag, ord("a"), depth=2)
    for tag, ty, byte, yes, no in (
        ("B", "a", True, "B", "b"), ("B", "a", False, "W", "b"),
        ("B", "g", False, "F", "b"), ("V", "a", True, "U", "v"),
        ("V", "a", False, "V", "v"), ("S", "t", False, "S", "v"),
        ("D", "d", False, "D", "d"), ("H", "a", False, "H", "d"),
        ("T", "B", False, "i", "i"), ("T", "s", False, "x", "x"),
    ):
        test(34, yes, tag, ord(ty), True, byte)
        test(34, no, tag, ord(ty), False, byte)
    update = getattr(stage, "vx_user.vela_vector_update" if linux else "vela_vector_update")
    update.argtypes = decide.argtypes + [word]
    update.restype = word

    def mutation(op, want, tag, ty, count=1, writable=True, byte=False, marker=True, second=False):
        nonlocal cases
        place = ord(tag) | writable << 8 | byte << 9
        scope = (word * 7)(1, 2, name, ord(ty), 0, link, place)
        tree = (word * 15)(0,0,0,0,0, 5 | marker << 24,0,name,0,2, 1 | second << 24,0,0,0,0)
        got = update(tree, len(tree), b"x", 1, b"x", 1, scope, len(scope), 1, count, ord(op))
        if got != ord(want):
            raise ValueError(f"{op} update plan {got} instead of {want} for {place=} {ty=}")
        cases += 1

    for tag, ty, byte, action in (
        ("V", "a", False, "w"), ("V", "a", True, "b"), ("S", "t", False, "s"),
        ("B", "a", False, "w"), ("B", "a", True, "b"), ("B", "g", False, "F"),
    ):
        mutation("s", action, tag, ty, byte=byte)
        mutation("s", "R", tag, ty, byte=byte, writable=False)
        if tag != "B":
            mutation("c", "C" if tag == "S" else "Z", tag, ty, byte=byte)
            mutation("p", action.upper(), tag, ty, 2, byte=byte)
    mutation("p", "M", "V", "a", marker=False)
    mutation("p", "A", "V", "a", 2, second=True)
    mutation("c", "T", "B", "a", 2)
    mutation("s", "A", "?", "m", 2)
    mutation("p", "?", "?", "l")
    mutation("c", "R", "V", "a", 2, writable=False)

    # Use real node layouts, including a decoded qualified name on the
    # side and an occupied destination x. Node y is the fresh alternative.
    create = getattr(stage, "vx_user.vela_construct" if linux else "vela_construct")
    create.argtypes = decide.argtypes[:-2] + [c.c_char_p, size, word, size]
    create.restype = word

    def constructor(f, want, n=0, value=0, used=0, busy=False, mut=False, numeric=True, side=False):
        nonlocal cases
        scope = (word * 7)(1, 2, name, ord("t"), 0, link, ord("S"))
        source, decoded = b"xy", b""
        if side:
            decoded, ref = f.encode(), (1 << 63) | len(f) << 32
        else:
            source, ref = source + f.encode(), len(f) << 32 | 2
        call = (11 if f else 6) | n << 32
        arg = (1 if numeric else 5) | mut << 24
        tree = (word * 20)(0,0,0,0,0, 32,0,name + (not busy),2,0,
                           call,0,ref,3 if n else 0,0, arg,0,value,0,0)
        got = create(tree, len(tree), source, len(source), b"x", 1, scope, len(scope),
                     decoded, len(decoded), 1, used)
        if got != ord(want):
            raise ValueError(f"{f} constructor plan {got} instead of {want} for {n=} {used=} {busy=}")
        cases += 1

    constructor("", "A", 4, used=16380)
    constructor("", "!", 5, used=16380)
    constructor("", "r", 5, used=16380, busy=True)
    constructor("bytes", "Z", 1, 0, 16384)
    constructor("bytes", "!", 1, (1 << 64) - 1)
    constructor("bytes", "l", 1, name, busy=True, numeric=False)
    constructor("bytes", "l", 1, mut=True)
    constructor("bytes", "r", 1, busy=True)
    for f, ok, arity, rebound in [
        ("vectors", "R", "a", "t"), ("byteVectors", "P", "a", "t"),
        ("dict", "D", "d", "m"), ("wordMap", "H", "d", "m"),
        ("vector", "V", "v", "w"), ("stringVector", "S", "v", "w"),
        ("byteVector", "U", "v", "w")
    ]:
        constructor(f, ok, 1)
        constructor(f, arity, 1, mut=True)
        constructor(f, arity, 2)
        constructor(f, rebound, 2, busy=True)
    constructor("stringVector", "C", 1, name, numeric=False)
    for f, plan in (("net.socket", "N"), ("net.reactor", "E")):
        constructor(f, plan, side=True)
        constructor(f, "n", 1, busy=True, side=True)
        constructor(f, "s", busy=True, side=True)
    constructor("io.vector", chr(0), side=True)
    constructor("vectors", "a")
    constructor("vector", "V")
    constructor("dict", "D")
    return cases


GOOD = """
fn pair() -> Result<u64> { return success(3) }
fn fill() -> Result<u64> {
    data = heap(4)
    data[1] = 7
    words = array(2)
    words[0] = 9
    total = 1
    total = total + data[1] + words[0]
    n = pair()?
    return success(total + n)
}
fn make() -> Result<u64> { return fill() }
fn main() { print(make()?) }
"""

# Writing to an initially empty vector is valid if the RHS grows it first.
# aota and flzv collide in the scope hash table. The loan must end before
# the move, including after a resize of the table inside the loop.
STORES = """
fn add(mut v: vector) -> u64 {
    push(mut v, 0)
    return 17
}
fn number() -> Result<u64> { return success(4) }
fn main() {
    aota = [255]
    flzv = array(1)
    for mut x in aota {
""" + "".join(f"        temp{i} = {i}\n" for i in range(40)) + """
        x = x - temp1
    }
    data = move aota
    flzv[0] = data[0]
    for mut word in flzv { word = word + 1 }
    nums = floats(1)
    nums[0] = 2.5
    for mut n in nums { n = n * 2.0 }
    v = vector()
    v[0] = add(mut v)
    small = byteVector()
    push(mut small, 0)
    small[0] = flzv[0]
    labels = stringVector()
    push(mut labels, "v")
    labels[0] = labels[0] + text(v[0])
    counts = dict()
    ids = wordMap()
    counts[labels[0]] = small[0]
    ids[0] = counts["v17"]
    held = number()
    held = failure("retry")
    print(held.error)
    print(ids[0] + u64(nums[0]))
}
"""

BODIES = {
    "field_result": ('x = success(1); x.value = missing', "not_struct"),
    "field_moved": ("a = heap(1); b = move a; a.key = missing", "use_after_move"),
    "field_loan": ("a = [1]; for mut x in a { a.key = missing }", "borrow_conflict"),
    "field_number": ("n = 0; n.key = missing", "not_struct"),
    "field_nested_number": ("n = 0; n.key.id = missing", "nested_field"),
    "field_unknown": ("n.key.id = missing", "unknown_name"),
    "allocations": ("a = bytes(16384); b = []; c = bytes(0)", None),
    "allocation_limit": ("a = bytes(16384); b = [0]", "buffer_limit"),
    "allocation_huge": ("a = bytes(0xffffffffffffffff)", "buffer_limit"),
    "allocation_order": ("a = bytes(16384); a = [missing]", "buffer_rebind"),
    "length_first": ("a = []; a = bytes(missing)", "buffer_length"),
    "rows": ("r = vectors(2); q = byteVectors(0)", None),
    "rows_rebind": ("a = 1; a = vectors()", "buffer_rebind"),
    "rows_mut": ("a = 1; b = byteVectors(mut a)", "arity"),
    "push_missing": ("push(mut missing)", "unknown_name"),
    "push_argument": ("a = vector(); push(mut a, mut missing)", "arity"),
    "push_range": ("a = byteVector(); push(mut a, 256)", "invalid_constant"),
    "push_moved": ("a = vector(); b = move a; push(mut a)", "use_after_move"),
    "clear_borrow": ("a = vector(); for mut x in a { clear(mut a) }", "borrow_conflict"),
    "clear_marker": ("a = vector(); clear(a)", "borrow_mode"),
    "clear_type": ("a = [1]; clear(mut a, 0)", "type_mismatch"),
    "sort_float": ("a = floats(2); sort(mut a)", "type_mismatch"),
    "sort_arity": ("sort(mut missing, 1)", "arity"),
    "sort_marker": ("sort(missing, 1)", "borrow_mode"),
    "vector_clone": ('a = stringVector(); push(mut a, "x"); b = stringVector(a); print(b[0])', None),
    "vector_arity": ("a = vector(1,2)", "arity"),
    "vector_mut": ("a = 1; b = byteVector(mut a)", "arity"),
    "maps": ("a = dict(1); b = wordMap(2)", None),
    "map_rebind": ("a = 1; a = dict(mut a)", "buffer_rebind"),
    "map_arity": ("a = wordMap(1,2)", "arity"),

    "moved": ("a = heap(4); b = move a; a[0] = 1", "use_after_move"),
    "moved_name": ("a = heap(1); b = move a; a = 0", "use_after_move"),
    "rhs_first": ("a = heap(1); b = move a; a = missing", "unknown_name"),
    "reassign": ("for n in 0..1 { n = 2 }", "read_only"),
    "result": ("readFile(\"a\")", "unused_result"),
    "unused": ("1 + 2", "unused"),
    "buffer": ("heap(4)", "buffer_context"),
    "type": ('x = 1; x = "s"', "type_mismatch"),
    "readonly": ("a = [1]; for x in a { a[0] = 2 }", "read_only"),
    "loan": ("a = [1]; for mut x in a { a = 2 }", "borrow_conflict"),
    "move_outer": ("a = [1]; if true { b = move a }", "move_scope"),
    "rebind_first": ("a = [1]; if true { a = move a }", "buffer_rebind"),
    "byte_limit": ("a = [0]; a[0] = 256", "invalid_constant"),
    "empty_first": ("a = []; a[0] = missing", "invalid_constant"),
    "loop_byte": ("a = [0]; for mut x in a { x = 256 }", "invalid_constant"),
    "blob": ("a = [1]; b = freeze(a); b[0] = 1", "read_only"),
    "string": ('s = "a"; s[0] = 1', "not_buffer"),
    "float": ("a = floats(2); a[1] = 1", "type_mismatch"),
    "string_vector": ("s = stringVector(); s[0] = 1", "type_mismatch"),
    "bad_key": ("d = dict(); d[0] = 1", "type_mismatch"),
}


CASES = {
    "field_writes": ("""
struct Point { x: i64, y: f64, z: bool }
struct Row { head: string, a: Point, b: Point, tail: string }
fn main() {
    p = Point(-4, 1.0, true)
    row = Row("h", p, p, "t")
    row.b.x = 23
    row.a = row.b
    row.b.y = 5.0
    row.b.z = false
    row.tail = row.head + row.tail
    print(row.a.x)
    print(row.b.y)
    print(row.b.z)
    print(row.tail)
}
""", None),
    "good": (GOOD, None),
    "net": ("import net\nfn main() { a = net.socket()\nb = net.reactor() }", None),
    "net_arity": ("import net\nfn main() { a = 1\na = net.socket(1) }", "arity"),
    "net_rebind": ("import net\nfn main() { a = 1\na = net.reactor() }", "buffer_rebind"),
    "sort_readonly": ("fn f(a: f64[]) { sort(mut a) }\nfn main() {}", "read_only"),
    "updates": ("""
fn main() {
    a = stringVector()
    push(mut a, "z" + text(1))
    push(mut a, "a")
    sort(mut a)
    first = a[0]
    clear(mut a)
    print(first)
    b = byteVector()
    push(mut b, "zy")
    push(mut b, 97)
    sort(mut b)
    print(b[0])
    clear(mut b)
    print(b.len)
    c = array(2)
    c[0] = 9
    sort(mut c)
    print(c[1])
}
""", None),
    "stores": (STORES, None),
    "return_order": ("fn main() { return missing }", "unknown_name"),
    "return_void": ("fn main() { return }", None),
    "return_buffer": ("fn f() -> f64[] { return }\nfn main() {}", "buffer_escape"),
    "return_moved": ("fn f() -> u8[] { a = heap(1)\nreturn move a }\nfn main() {}", None),
    "return_borrow": ("fn f(a: u8[]) -> u8[] { return move a }\nfn main() {}", "buffer_escape"),
    "return_record": ("""
struct Data { key: string, n: u64, body: Blob }
fn build(n: u64) -> Result<Data> {
    b = heap(n)
    if n == 0 { return failure("empty") }
    return success(Data("name" + text(n), n, freeze(b)))
}
fn main() {
    d = build(3)?
    print(d.key)
    print(d.n)
}
""", None),
    "typed_result": ("fn r() -> Result<u64> { return success(1) }\nfn main() { r() }\n", "unused_result"),
    "return": ("fn f() -> u64 { return }\nfn main() { f() }\n", "type_mismatch"),
    "parameter": ("fn f(n: u64) { n = 2 }\nfn main() { f(1) }\n", "read_only"),
}
for path, code in (
    ("pair.x", "read_only"), ("pair.y", "unknown_field"), ("other.x", "unknown_field"),
    ("key.x", "nested_field"), ("other", "unknown_field"), ("key", "read_only"),
):
    CASES["field_param_" + path.replace(".", "_")] = (
        "struct Pair { x: u64 }\nstruct Row { key: string, pair: Pair }\n"
        f"fn f(r: Row) {{ r.{path} = missing }}\nfn main() {{}}\n", code,
    )
for name, (body, code) in BODIES.items():
    CASES[name] = ("fn main() {\n" + body.replace("; ", "\n") + "\n}\n", code)
for ty in ("u8[]", "u64[]", "f64[]", "vector", "byteVector", "stringVector", "wordMap", "dict"):
    CASES["borrow_" + ty.replace("[]", "")] = (f"fn f(v: {ty}) {{ v[0] = 1 }}\nfn main() {{}}\n", "read_only")

# tools/compare_compilers.py also consumes the complete programs by name.
BAD = {name: source for name, (source, code) in CASES.items() if code}


def check(folder, seed, rebuilt):
    count = plans(folder)

    def run(driver, name, source):
        path = folder / f"flow_{name}.vel"
        path.write_text(source)
        out = []
        for command in (["check", path, "--json"], ["asm", path, "-o", path.with_suffix(".s")]):
            done = subprocess.run([driver, *command], capture_output=True, text=True)
            asm = path.with_suffix(".s").read_bytes() if command[0] == "asm" and done.returncode == 0 else b""
            out.append((done.returncode, done.stdout.replace(str(path), "F"), done.stderr.replace(str(path), "F"), asm))
        return out

    for name, (source, code) in CASES.items():
        expected = run(seed, name, source)
        if expected != run(rebuilt, name, source):
            raise ValueError(f"statement flow changed output for {name}")
        found = json.loads(expected[0][1]).get("code")
        if found != code or any(bool(row[0]) != bool(code) for row in expected):
            raise ValueError(f"expected {code} for {name}, got {expected[0]}")
    driver = seed if sys.platform == "linux" else rebuilt
    if subprocess.check_output([driver, "run", folder / "flow_field_writes.vel"]) != b"23\n5\nfalse\nht\n":
        raise ValueError("wrong values after nested record writes")
    if subprocess.check_output([driver, "run", folder / "flow_stores.vel"]) != b"retry\n260\n":
        raise ValueError("wrong values after indexed writes and moves")
    if subprocess.check_output([driver, "run", folder / "flow_return_record.vel"]) != b"name3\n3\n":
        raise ValueError("returned fields did not survive cleanup")
    if subprocess.check_output([driver, "run", folder / "flow_updates.vel"]) != b"a\n97\n0\n9\n":
        raise ValueError("wrong values after vector updates and sorting")
    print(f"Flow matched {count} statement plans and {len(CASES)} programs including field writes, indexing and moves")
