"""Compare call-site diagnostics from the seed and rebuilt compilers."""
import json
import subprocess

HEAD = "fn one(a: u64) -> u64 { return a }\nfn pair(a: u64, b: u64) -> u64 { return a + b }\n"
HEAD += "fn put(mut v: u64[], n: u64) { v[0] = n }\nfn peek(v: u64[]) -> u64 { return v[0] }\n"
HEAD += "fn two(mut a: u64[], b: u64[]) { a[0] = b[0] }\n"
HEAD += "fn rows(mut v: vector, w: vector) { }\n"
CASES = (
    "one(1)", "one()", "one(1, 2)", "pair(1)", "pair(1, 2, 3)", "one(mut 1)",
    "put(v, 1)", "put(mut v, 1)", "peek(mut v)", "peek(v)", "peek([1, 2])",
    "peek(v[0])", "put(mut v[0], 1)", "put(mut f(v), 1)", "two(mut v, v)",
    "two(mut v, w)", "two(v, mut w)", "two(mut v, mut v)", "rows(mut m[0], m[1])",
    "rows(mut m[0], m[0])", "rows(m[0], m[0])", "rows(mut m, m[0])",
    "pair(peek(mut v), 2, 3)", "pair(1, put(mut v, 2))", "missing(v)",
)


def source(call):
    return (HEAD + "fn f() {\n v = array(2)\n w = array(2)\n"
            f" m = vector(2)\n {call}\n}}\nfn main() {{ f() }}\n")


def native_modes(folder):
    """Check all marker combinations against the released access contracts."""
    import ctypes as c
    import sys

    library = folder / "native-modes.dylib"
    linux = sys.platform == "linux"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, folder / "front/callcheck.s", "-o", library], check=True)
    name = "vela_native_arguments"
    plan = getattr(c.CDLL(str(library)), "vx_user." + name if linux else name)
    word, size = c.c_uint64, c.c_size_t
    plan.argtypes = c.c_char_p, size, c.POINTER(word), size, word, size, c.c_void_p, size
    plan.restype = word
    checked = 0
    for operation, tags, modes in (
        (b"home", b"", b""), (b"arg", b"u", b"V"),
        (b"scan.little64", b"au", b"bV"), (b"scan.putVarint", b"auu", b"BVV"),
        (b"copyBytes", b"auauu", b"BVbVV"), (b"hex.decode", b"sa", b"VB"),
        (b"jsonNumericRows", b"ssudw", b"VVVDB"), (b"jsonRows", b"ssdw", b"VVDB"),
        (b"net.read", b"Sauu", b"SBVV"), (b"net.write", b"Sauu", b"SbVV"),
        (b"net.schedule", b"ESubuu0", b"RSVVVVH"), (b"net.submit", b"Eusu00", b"RVVVHH"),
        (b"other", b"0", b"V"), (b"net", b"0", b"V"),
        (b"net.running", b"E", b"r"), (b"net.peerHost", b"S", b"s"),
    ):
        n = len(tags)
        for mask in range(1 << n):
            # Walk linked nodes in reverse physical order. The first record
            # is empty. Marker bits on later arguments must not hide earlier errors.
            nodes = (word * (5 * (n + 1)))()
            want = bytearray(modes)
            for i, mode in enumerate(modes):
                marked = mask >> i & 1
                nodes[5 * (n - i)] = marked << 24
                nodes[5 * (n - i) + 4] = n - i - 1
                if marked != (mode in b"BSDR"):
                    want[i] |= 128
            raw = b"!" + tags + b"!"
            out = c.create_string_buffer(raw, len(raw))
            args = operation, len(operation), nodes, len(nodes), n
            if plan(*args, n + 1, c.byref(out, 1), n) or out.raw != raw:
                raise ValueError(f"{operation} arity mismatch did not preserve the plan")
            if plan(*args, n, c.byref(out, 1), n) != 1 or out.raw != b"!" + want + b"!":
                raise ValueError(f"wrong native mode or overwrite for {operation} {mask=}")
            checked += 1
    return checked


def check(folder, seed, rebuilt):
    modes = native_modes(folder)
    path = folder / "calls_case.vel"
    seen = set()
    for call in CASES:
        path.write_text(source(call))
        outputs = []
        for driver in (seed, rebuilt):
            done = subprocess.run([driver, "check", path, "--json"], capture_output=True, text=True)
            outputs.append((done.returncode, done.stdout, done.stderr))
        if outputs[0] != outputs[1]:
            raise ValueError(f"call check diverged for {call}")
        seen.add(json.loads(outputs[0][1]).get("code", "ok"))
    if not {"ok", "arity", "borrow_conflict", "borrow_mode", "buffer_argument"} <= seen:
        raise ValueError(f"lost diagnostic coverage: {seen}")
    count = check_plans(path, seed, rebuilt)
    print(f"Call checks matched {len(CASES)} call sites, {count} lowering and loan plans "
          f"and {modes} native marker masks")


# Compare against specific pre-migration diagnostics as well as against the
# independent seed. Whole-table loans apply even to different indices. A
# malformed view's own argument errors take precedence over a loan conflict.
PLANS = """
struct Message { tag: u64, body: Blob }
fn build(m: Message) -> Result<Message> { return success(m) }
fn checkValue(m: Message, r: Result<Message>, data: u8[], f: fn(u64) -> u64,
              cb: scoped fn(u64) -> u64) -> u64 {
    return cb(f(m.tag)) + data.len
}
fn id(n: u64) -> u64 { return n }
fn copy(mut a: u8[], b: u8[]) { a[0] = b[0] }
fn back(b: u8[], mut a: u8[]) { a[0] = b[0] }
fn read(a: u8[], b: u8[]) { }
fn table(a: byteVectors, b: byteVector) { }
fn writeRow(mut a: byteVector, b: byteVectors) { }
fn floatsOnly(a: f64[]) { }
fn test(input: u8[], action: fn(mut u8[], u8[])) {
    a = heap(8)
    b = heap(8)
    frozen = freeze(a)
    m = Message(8, frozen)
    rows = byteVectors(2)
    other = vectors(2)
    f = floats(3)
    %s
}
fn main() { data = heap(1)
    test(data, copy)
}
"""
EXPECTED = {
    "read(frozen, m.body)": "ok",
    "read(a, view(a, 0, 3))": "ok",
    "copy(mut a, view(a, 0, 3))": "borrow_conflict",
    "copy(mut a, view(a, 0))": "arity",
    "copy(mut a, view(a, true, 3))": "type_mismatch",
    "copy(mut a, missing(a))": "buffer_argument",
    "copy(mut a, view(b, 0, 3))": "ok",
    "back(view(a, 1, 2), mut a)": "borrow_conflict",
    "copy(mut input, a)": "read_only",
    "copy(mut frozen, a)": "read_only",
    "copy(mut m.body, a)": "read_only",
    "copy(mut m, a)": "not_buffer",
    "copy(mut missing, a)": "unknown_name",
    "copy(mut a, missing)": "unknown_name",
    "copy(mut a, f)": "type_mismatch",
    "floatsOnly(f)": "ok",
    "table(rows, rows[1])": "ok",
    "table(other, rows[0])": "type_mismatch",
    "writeRow(mut rows[0], rows)": "borrow_conflict",
    "writeRow(mut missing[0], rows)": "unknown_name",
    "action(mut b, a)": "ok",
    "action(mut b, b)": "borrow_conflict",
    "action(b, a)": "borrow_mode",
    "print(checkValue(m, build(m), a, id, fn[](n) { return n }))": "ok",
}


NATIVE = """
import net
import hex
import scan
fn receive(mut socket: Socket) {}
fn probe(shared: u8[], table: dict, stream: Socket, events: Reactor) {
    dst = heap(8)
    src = heap(8)
    words = array(8)
    fields = dict()
    peer = net.socket()
    nextPeer = net.socket()
    queue = net.reactor()
    %s
}
fn main() {}
"""
NATIVE_CASES = {
    'print(copyBytes(mut dst, 1, src, 2, 3))': "ok",
    'print(copyBytes(mut dst, 1, dst, 2, 3))': "borrow_conflict",
    'print(copyBytes(mut dst, 1, mut src, 2, 3))': "borrow_mode",
    'print(copyBytes(dst, 1, mut src, 2, 3))': "borrow_mode",
    'print(copyBytes(mut dst, missing, mut src, 2, 3))': "unknown_name",
    'print(copyBytes(mut shared, 1, mut src, 2, 3))': "read_only",
    'print(copyBytes(mut unknown, 1, src, 2))': "arity",
    'print(hex.decode("ab", mut dst))': "ok",
    'print(hex.decode(false, dst))': "type_mismatch",
    'print(hex.decode("ab", dst))': "borrow_mode",
    'print(hex.encode(mut dst))': "borrow_mode",
    'print(scan.putVarint(mut dst, 0, 7))': "ok",
    'print(scan.putVarint(dst, 0, 7))': "borrow_mode",
    'print(scan.equal(src, dst))': "ok",
    'print(internKey(mut fields, "key"))': "ok",
    'print(internKey(fields, missing))': "borrow_mode",
    'print(internKey(mut table, "key"))': "read_only",
    'print(jsonEvents("{}", mut words))': "ok",
    'print(jsonEvents("{}", words))': "borrow_mode",
    'print(jsonNumericRows("[]", "", 0, mut fields, mut words))': "ok",
    'print(jsonRows("[]", "", mut fields, words))': "borrow_mode",
    'print(net.pending(queue))': "ok",
    'print(net.running(mut queue))': "borrow_mode",
    'print(net.id(events))': "ok",
    'out = net.step(mut events, 0)': "read_only",
    'out = net.step(queue, 0)': "borrow_mode",
    'out = net.step(mut queue, 0)': "ok",
    'out = net.peerHost(peer)': "ok",
    'out = net.port(mut peer)': "borrow_mode",
    'out = net.peerPort(stream)': "ok",
    'out = net.accept(mut peer, mut nextPeer)': "ok",
    'out = net.accept(mut peer, mut peer)': "borrow_conflict",
    'out = net.read(mut peer, mut dst, 0, 8)': "ok",
    'out = net.read(mut peer, dst, 0, 8)': "borrow_mode",
    'out = net.write(mut peer, src, 0, 8)': "ok",
    'out = net.write(mut peer, mut src, 0, 8)': "borrow_mode",
    'out = net.spawn(mut peer, receive)': "ok",
    'out = net.spawn(mut peer, mut receive)': "borrow_mode",
    'out = net.spawn(mut stream, mut receive)': "read_only",
    'out = net.spawn(mut unknown, mut receive)': "unknown_name",
}


def plans():
    for call, code in NATIVE_CASES.items():
        yield call, NATIVE % call, code
    for call, code in EXPECTED.items():
        yield call, PLANS % call, code
    # More than 16 arguments forces the spill path. Scope offsets differ
    # by five, so 40 names congest just 16 initial buckets in an 80-slot table.
    params = ", ".join(f"mut p{i}: u8[]" for i in range(40))
    body = "\n".join(f"a{i} = heap(1)" for i in range(40))
    for last, code in ((39, "ok"), (15, "borrow_conflict")):
        values = ", ".join(f"mut a{i}" for i in [*range(39), last])
        text = f"fn many({params}) {{}}\nfn main() {{\n{body}\nmany({values})\n}}\n"
        yield f"many(...a{last})", text, code


def check_plans(path, seed, rebuilt):
    count = 0
    for name, program, code in plans():
        path.write_text(program)
        reports = []
        for driver in (seed, rebuilt):
            done = subprocess.run([driver, "check", path, "--json"], capture_output=True, text=True)
            actual = json.loads(done.stdout).get("code", "ok")
            if actual != code or done.returncode != (code != "ok"):
                raise ValueError(f"{name} expected {code}, got {done.stdout}")
            reports.append((done.stdout, done.stderr))
        if reports[0] != reports[1]:
            raise ValueError(f"call plan diagnostics diverged for {name}")
        if code == "ok":
            assembly = [subprocess.check_output([driver, "asm", path]) for driver in (seed, rebuilt)]
            if assembly[0] != assembly[1]:
                raise ValueError(f"call plan assembly diverged for {name}")
        count += 1
    return count
