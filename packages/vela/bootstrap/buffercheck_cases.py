"""Compare buffer bind and return verdicts between the seed and rebuilt drivers."""
import subprocess

GOOD = """
fn fresh(n: u64) -> u8[] { return heap(n) }
fn owned(n: u64) -> u64[] {
    a = array(n)
    return move a
}
fn main() {
    b = owned(0)
    c = fresh(0)
    print(b.len + c.len)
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
    print(f"Buffer rules matched on one accepted program and {rejected} rejections")
