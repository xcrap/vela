"""Check literal diagnostics in the expression-tree builder."""
import subprocess


CASES = {
    "literals": 'fn main() {\n    x = 1 + 2 * 0x10\n    s = "a" + "b"\n    c = \'z\'\n    t = -7 - (3)\n}\n',
    "bad_number": "fn main() {\n    x = 99999999999999999999999\n}\n",
    "bad_string": 'fn main() {\n    x = "unterminated\n}\n',
    "bad_byte": "fn main() {\n    x = 'ab'\n}\n",
    "member_after_literal": "fn main() {\n    x = 1\n    y = x.len\n    z = [1, \"a\", 'c']\n}\n",
    "newline_break": "fn main() {\n    x = 1\n    -2\n}\n",
    "not_equal_operand": "fn f() { return f(1 < != 2) }\n",
    "empty_operand": "fn main() {\n    x = 1 +\n}\n",
    "nested_literals": "fn f(a: u64, b: u64) {}\nfn main() {\n    f(1, (2 + 3) * 4)\n    v = [1, 2]\n}\n",
}


def run(driver, path):
    done = subprocess.run([str(driver), "check", str(path), "--json"], capture_output=True, timeout=120)
    return done.returncode, done.stdout, done.stderr


def check(folder, seed, rebuilt):
    for name, source in CASES.items():
        path = folder / f"atom_{name}.vel"
        path.write_text(source)
        expected = run(seed, path)
        if expected != run(rebuilt, path):
            raise ValueError(f"atom output differs for {name}")
        if (expected[0] == 0) != (name in {"literals", "nested_literals"}):
            raise ValueError(f"wrong literal outcome for {name}")
    print(f"Literal parsing matched {len(CASES)} programs")
