"""Check the real Result planner, including every legal managed-field mask."""
import ctypes as c
import subprocess
import sys


def check(folder, seed, rebuilt):
    lib = folder / "result.dylib"
    linux = sys.platform == "linux"
    flags = ["-shared", "-Wl,-z,noexecstack"] if linux else ["-dynamiclib"]
    subprocess.run(["cc", *flags, folder / "front/result_lower.s", "-o", lib], check=True)
    name = "vx_user.vela_result_plan" if linux else "vela_result_plan"
    plan = getattr(c.CDLL(str(lib)), name)
    word = c.c_uint64
    plan.argtypes = [word, word, word, c.c_void_p, word]
    plan.restype = word
    count = 0

    def probe(mode, n, mask, expected):
        nonlocal count
        size = len(expected) if expected else 15
        for capacity in (size, size - 1):
            buf = c.create_string_buffer(b"!" * 16, 16)
            got = plan(ord(mode), n, mask, buf, capacity)
            want = expected if capacity == size else b""
            if got != (len(want) or 2**64 - 1) or buf.raw != want.ljust(16, b"!"):
                raise ValueError(f"Result plan {mode} {n} {mask} {capacity}: {got} {buf.raw!r}")
            count += 1

    for n in range(1, 9):
        for mask in range(1 << n):
            failed = bytes(ord("T") if mask & (1 << i) else ord("0") for i in range(n)) + b"E"
            probe("S", n, mask, b"P" * n + b"T")
            probe("F", n, mask, failed)
            probe("?", n, mask, b"B+-C" + failed + b"YM")
    probe("?", 0, 0, b"B+-CXM")
    for args in [("S", 0, 0), ("F", 0, 0), ("?", 9, 0), ("?", 1, 2), ("X", 1, 0)]:
        probe(*args, b"")

    # A retained error crosses local cleanup and changes payload width twice.
    path = folder / "result_cleanup.vel"
    path.write_text("""
struct Row { name: string, a: u64, b: bool, owner: string, c: f64, d: u64, e: i64, tail: string }
fn load(n: u64) -> Result<u64> {
    if n == 0 { return failure("missing " + text(n)) }
    return success(n)
}
fn wrap(n: u64) -> Result<Row> {
    name = "row " + text(n)
    v = load(n)?
    return success(Row(name, v, true, name, 1.0, n, -1, name))
}
fn show(n: u64) -> Result {
    item = wrap(n)?
    return success(item.name + item.tail)
}
fn main() {
    print(show(1)?)
    print(show(0)?)
}
""")
    baseline = subprocess.check_output([seed, "asm", path])
    if baseline != subprocess.check_output([rebuilt, "asm", path]):
        raise ValueError("Result propagation changed assembly")
    print(f"Result lowering matched {count} plans and cross-payload cleanup assembly")
