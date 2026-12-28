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


def check(folder, seed, rebuilt):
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
    print(f"Call checks matched {len(CASES)} call sites, including arity, mut mode and loan conflicts")
