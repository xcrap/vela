"""Compare statement-flow diagnostics and code from the seed and rebuilt drivers."""
import ctypes as c
import json
import subprocess
import sys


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
    cases = 0

    def test(node, want, tag, ty, writable=True, byte=False, level=1, depth=1, fresh=False):
        nonlocal cases
        place = ord(tag) | writable << 8 | byte << 9 | level << 32
        scope = (word * 7)(1, 2, name, ty, 0, link, place)
        tree = (word * 10)(0, 0, 0, 0, 0, node, 0, name + fresh, name, 0)
        got = decide(tree, len(tree), b"xy", 2, b"x", 1, scope, len(scope), 1, depth)
        if got != ord(want):
            raise ValueError(f"statement plan {got} instead of {want} for {node=} {place=} {ty=}")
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
    "good": (GOOD, None),
    "stores": (STORES, None),
    "typed_result": ("fn r() -> Result<u64> { return success(1) }\nfn main() { r() }\n", "unused_result"),
    "return": ("fn f() -> u64 { return }\nfn main() { f() }\n", "type_mismatch"),
    "parameter": ("fn f(n: u64) { n = 2 }\nfn main() { f(1) }\n", "read_only"),
}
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
    if subprocess.check_output([driver, "run", folder / "flow_stores.vel"]) != b"retry\n260\n":
        raise ValueError("wrong values after indexed writes and moves")
    print(f"Flow matched {count} statement plans and {len(CASES)} programs including indexed writes and moves")
