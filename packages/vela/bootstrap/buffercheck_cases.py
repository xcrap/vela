"""Compare buffer bind and return verdicts between the seed and rebuilt drivers."""
import json
import subprocess

GOOD = """
fn fresh(n: u64) -> u8[] { return heap(n) }
fn owned(n: u64) -> u64[] {
    a = array(n)
    return move a
}
fn make(n: u64) -> f64[] { return floats(n) }
fn shift(make: fn(u64) -> u8[]) -> u8[] { return make(2) }
fn start(cb: scoped fn(u64) -> f64[]) -> f64[] { return cb(4) }
fn again(input: Blob) -> u8[] { return thaw(input) }
fn main() {
    b = owned(0)
    c = fresh(0)
    d = shift(fresh)
    e = start(make)
    f = again(freeze(d))
    print(b.len + c.len + d.len + e.len + f.len)
}
"""

# Each case fails with a stable diagnostic code and message.
BAD = {
    "rebind": "fn main() {\n    a = heap(1)\n    a = heap(2)\n}\n",
    "plain": "fn f() -> u8[] {\n    a = heap(1)\n    return a\n}\nfn main() { x = f()\n print(x.len) }\n",
    "nonfresh": "fn f(n: u64) -> u8[] {\n    return n\n}\nfn main() { }\n",
    "scalar": "fn f(n: u64) -> u8[] {\n    return move n\n}\nfn main() { }\n",
    "wrongtype": "fn f() -> u64[] {\n    a = heap(1)\n    return move a\n}\nfn main() { }\n",
    "moved": "fn f() -> u8[] {\n    a = heap(1)\n    b = a\n    return move a\n}\nfn main() { }\n",
    "param": "fn f(a: u8[]) -> u8[] {\n    return move a\n}\nfn main() { }\n",
    "unknown": "fn f() -> u8[] {\n    return move missing\n}\nfn main() { }\n",
    "zero": "fn f() -> u8[] {\n    return heap()\n}\nfn main() { }\n",
}


# Wrong argument shape takes priority over type checking the length.
# The return type of a callback overrides the module function it shadows.
ORIGINS = {
    "marker": ("fn f() -> u64[] { return array(mut missing) }", "arity"),
    "extra": ("fn f() -> f64[] { return floats(1, 2) }", "arity"),
    "length": ("fn f() -> f64[] { return floats(false) }", "type_mismatch"),
    "precision": ("fn f() -> u64[] { return floats(2) }", "type_mismatch"),
    "direct": ("fn f() -> u8[] { return fresh(1, 2) }", "arity"),
    "shadow": ("fn f(fresh: fn(u64) -> u64) -> u8[] { return fresh(1) }", "buffer_escape"),
    "absent": ("fn f() -> u8[] { return unknown(1) }", "buffer_escape"),
    "word_overflow": ("fn f() -> u64[] { return array(1 << 60) }", "invalid_constant"),
    "byte_overflow": ("fn f() -> u8[] { return heap(1 << 63) }", "invalid_constant"),
}


def run(driver, source):
    done = subprocess.run([driver, "check", source, "--json"], capture_output=True)
    return done.returncode, done.stdout, done.stderr


def check(folder, seed, rebuilt):
    rejected = 0
    for name, text in {"good": GOOD, **BAD}.items():
        source = folder / f"buffer_{name}.vel"
        source.write_text(text)
        old, new = run(seed, source), run(rebuilt, source)
        if old != new:
            raise ValueError(f"buffer verdict differs for {name}")
        if name != "good" and old[0] == 0:
            raise ValueError(f"buffer case {name} was accepted")
        rejected += name != "good"
    if run(rebuilt, folder / "buffer_good.vel")[0] != 0:
        raise ValueError("valid buffer returns were rejected")
    for name, (decl, code) in ORIGINS.items():
        source = folder / f"buffer_{name}.vel"
        source.write_text(decl + "\n" + GOOD)
        old, new = run(seed, source), run(rebuilt, source)
        if old != new or not old[0] or json.loads(old[1]).get("code") != code:
            raise ValueError(f"buffer origin differs for {name}: {old} vs {new}")
        rejected += 1
    # Compare emitted limits and the native null/length guards as well.
    for name, text in {
        "owned": GOOD,
        "scan": "import scan\nfn f(b: u8[]) -> u64[] { return scan.lineLengths(b) }\n",
        "native": "extern fn receive(n: u64) -> u8[]\nfn f(n: u64) -> u8[] { return receive(n) }\n",
    }.items():
        source = folder / f"buffer_{name}.vel"
        source.write_text(text)
        one, two = (subprocess.check_output([driver, "asm", source]) for driver in (seed, rebuilt))
        if one != two:
            raise ValueError(f"buffer lowering changed assembly for {name}")
    print(f"Buffer rules matched on three assembly outputs and {rejected} rejections")
