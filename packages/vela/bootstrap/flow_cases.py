"""Compare statement-flow diagnostics and code from the seed and rebuilt drivers."""
import subprocess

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

# Each case reaches one classification: moved, loaned, read-only, unused
# result, unused expression, buffer context and a bad return.
BAD = {
    "moved": 'fn main() {\n    a = heap(4)\n    b = move a\n    a[0] = 1\n}\n',
    "reassign": 'fn f(n: u64) {\n    n = 2\n}\nfn main() { f(1) }\n',
    "result": 'fn r() -> Result<u64> { return success(1) }\nfn main() {\n    r()\n}\n',
    "unused": 'fn main() {\n    1 + 2\n}\n',
    "buffer": 'fn main() {\n    heap(4)\n}\n',
    "return": 'fn f() -> u64 {\n    return\n}\nfn main() { f() }\n',
    "type": 'fn main() {\n    x = 1\n    x = "s"\n}\n',
}


def check(folder, seed, rebuilt):
    def run(driver, name, source):
        path = folder / f"flow_{name}.vel"
        path.write_text(source)
        out = []
        for command in (["check", path, "--json"], ["asm", path, "-o", path.with_suffix(".s")]):
            done = subprocess.run([driver, *command], capture_output=True, text=True)
            asm = path.with_suffix(".s").read_bytes() if command[0] == "asm" and done.returncode == 0 else b""
            out.append((done.returncode, done.stdout.replace(str(path), "F"), done.stderr.replace(str(path), "F"), asm))
        return out

    cases = {"good": GOOD, **BAD}
    for name, source in cases.items():
        expected = run(seed, name, source)
        if expected != run(rebuilt, name, source):
            raise ValueError(f"statement flow changed output for {name}")
        if (expected[0][0] != 0) != (name in BAD):
            raise ValueError(f"unexpected statement result for {name}")
    print(f"Flow matched {len(cases)} programs, {len(BAD)} rejected")
