"""Compare constants, enums and match between the seed and rebuilt drivers."""
import json
import subprocess

LOAN = "enum Loan { None, Shared, Mutable }\n"
HEAD = LOAN + 'const maxDepth = 64\nconst hex = "0123"\nfn one(n: u64) -> u64 { return n }\n'
LIMITS = """
enum Loan { None
    Shared, Mutable }
struct Slot { name: string, loan: Loan }
const maxDepth = 4 * 16
const hex = "0123456789abcdef"
const usual = Loan.Shared
fn read(n: u64) -> Result<Loan> {
    if n >= Loan.len { return failure("unknown loan " + text(n)) }
    return success(Loan(n))
}
"""

# Accepted programs must agree on their map and assembly as well.
GOOD = {
    "constants": """
const wide = 0xffff_ffff_ffff_ffff + 2
const low = -7
const third = 1.0 / 3.0
const shift = (1 << 12) - wide
const ready = shift > 9
const name = "São 🌊"
fn signed(n: i64) -> i64 { return n + shift }
fn main() {
    page = bytes(shift)
    page[wide] = name.len
    total = 0
    for byte in name { total = total + byte }
    if ready { print(name + text(total + page[wide] + name[1])) }
    print(signed(low))
    print(third)
}
""",
    "enums": LIMITS + """
fn next(loan: Loan) -> Loan { return Loan((u64(loan) + 1) % Loan.len) }
fn visit(f: scoped fn(Loan) -> Loan, loan: Loan) -> Loan { return f(loan) }
fn main() {
    kept = read(2)?
    slot = Slot("a" + text(maxDepth), visit(fn[kept](loan) {
        if loan == usual { return kept }
        return next(loan)
    }, Loan.Shared))
    slot.loan = next(slot.loan)
    print(slot.loan != Loan.None)
    failed = read(7)
    print(failed.error)
}
""",
    "matches": LOAN + """
fn conflicts(prior: Loan, wantsMut: bool) -> bool {
    match prior {
        None { return false }
        Shared { return wantsMut }
        Mutable { return true }
    }
}
fn build(match: Loan, n: u64) -> u8[] {
    outer = heap(n)
    label = "row " + text(n)
    match match {
        None { return move outer }
        else {
            scratch = heap(n + 1)
            scratch[n] = label.len
            match (match) {
                Shared { return move scratch }
                None, Mutable { label = label + "!" }
            }
        }
    }
    outer[0] = label.len
    return move outer
}
fn main() {
    for i in 0..Loan.len {
        data = build(Loan(i), 3)
        print(data.len)
        print(conflicts(Loan(i), i == 1))
    }
}
""",
    "modules": {"limits": LIMITS, "main": """
import limits
const deeper = limits.maxDepth * 2
const picked = limits.Loan.Mutable
fn label(loan: limits.Loan) -> Result {
    match loan {
        Mutable { return success("mutable") }
        None, Shared { return success(text(deeper)) }
    }
}
fn main() {
    digits = limits.hex
    page = bytes(limits.maxDepth)
    page[0] = digits[limits.hex.len - 1]
    match limits.read(page[0] - 101)? {
        Shared { print(label(limits.usual)?) }
        else { print(label(picked)?) }
    }
}
"""},
    "words": """
struct const { enum: u64, match: bool }
fn match(enum: u64) -> u64 { return enum + 1 }
fn main() {
    match(1)
    const = const(match(2), true)
    match = const.enum
    match = match + const.enum
    enum = [match]
    enum[0] = 3
    print(match + enum[0])
}
""",
    "library": "const maxDepth = 64\nenum Loan { None, Shared }\n",
}


def arms(text):
    return HEAD + "fn f(loan: Loan, n: u64) {\n    match loan {\n" + text + "\n    }\n}\n"


def body(text):
    return HEAD + "fn f(loan: Loan, n: u64) {\n    " + text + "\n}\n"


def imported(text):
    return {"limits": LIMITS, "main": "import limits\n" + body(text)}


# Programs for every diagnostic code that these declarations can report.
BAD = {
    "missing_case": [arms("None {}"), arms("None {}\nMutable {}"), arms("")],
    "unknown_case": [arms("None {}\nSharde {}\nMutable {}"), body("x = Loan.Sharde"),
                     imported("x = limits.Loan.Sharde")],
    "duplicate_case": [arms("None, None {}\nelse {}"), "enum Loan { None, None }\n"],
    "match_type": [body("match n {\nelse {}\n}"), body("match (n == 1) {\nelse {}\n}")],
    "match_case": [arms("Loan.None {}\nelse {}")],
    "unreachable": [arms("None, Shared, Mutable {}\nelse {}"),
                    LOAN + "fn f(loan: Loan) {\nmatch loan {\nelse { return }\n}\nprint(1)\n}\n"],
    "missing_return": [LOAN + "fn f(loan: Loan) -> u64 {\nmatch loan {\nNone { return 1 }\nelse {}\n}\n}\n"],
    "enum_cases": ["enum Empty {}\n", "enum Wide { " + ", ".join(f"c{i}" for i in range(257)) + " }\n"],
    "enum_value": [body("x = Loan"), imported("x = limits.Loan")],
    "constant_value": [HEAD + "const x = one(1)\n", HEAD + "const x = 1 + y\nconst y = 1\n",
                       HEAD + "const x = 1 == 1 && 2 == 2\n"],
    "declaration_scope": [body("const x = 1")],
    "shadow": [HEAD + "fn f(maxDepth: u64) {}\n", body("for hex in 0..3 {}"), body("Loan = 3")],
    "read_only": [body("maxDepth = 3"), body("hex[0] = 1")],
    "capture_type": [HEAD + "fn run(f: scoped fn(u64) -> u64) -> u64 { return f(1) }\n"
                     "fn f() -> u64 { return run(fn[maxDepth](x) { return x }) }\n"],
    "duplicate": [HEAD + "fn Loan() {}\n", HEAD + "struct maxDepth { a: u64 }\n", HEAD + "const Loan = 1\n",
                  {"limits": LIMITS, "main": "import limits\nconst limits = 1\n"}],
    "reserved": ["const text = 1\n", "enum print { A }\n"],
    "reserved_field": ["const len = 1\n", "enum Loan { len }\n"],
    "invalid_constant": [body("x = Loan(7)"), "const x = 1 / 0\n"],
    "type_mismatch": [body("x = loan == 1"), body("x = loan + 1"), imported("x = loan == limits.Loan.None"),
                      "const x = 1 + 1.5\n"],
    "print_type": [body("print(loan)")],
    "extern_type": [LOAN + "extern fn take(loan: Loan)\n", LOAN + "extern fn pick() -> Loan\n"],
    "unknown_name": [imported("x = limits.maxDepht")],
    "syntax_error": [arms("None {} Shared {}"), arms("else {}\nNone {}"), "const x = 1 const y = 2\n"],
    "buffer_limit": ["const most = 16_385\nfn f() { page = bytes(most) }\n"],
}


def projects():
    """Label and files of every program, for tools/compare_compilers.py."""
    programs = list(GOOD.items())
    programs += [(f"{code} {i}", files) for code, group in BAD.items() for i, files in enumerate(group)]
    for label, files in programs:
        files = files if isinstance(files, dict) else {"main": files}
        yield label, {name + ".vel": text for name, text in files.items()}


def write(folder, files):
    folder.mkdir()
    for name, text in (files if isinstance(files, dict) else {"main": files}).items():
        (folder / (name + ".vel")).write_text(text, encoding="utf-8")
    return folder / "main.vel"


def run(driver, *args):
    done = subprocess.run([driver, *args], capture_output=True)
    return done.returncode, done.stdout, done.stderr


def check(folder, seed, rebuilt):
    folder = folder / "names"
    folder.mkdir()
    for name, files in GOOD.items():
        source = write(folder / name, files)
        for args in (("check", source, "--json"), ("map", source, "--json"), ("asm", source)):
            old, new = run(seed, *args), run(rebuilt, *args)
            if old != new:
                raise ValueError(f"{args[0]} output differs for {name}")
            if old[0] != 0:
                raise ValueError(f"valid {name} program was rejected: {old[1] + old[2]!r}")
    rejected = 0
    for code, programs in BAD.items():
        for index, files in enumerate(programs):
            source = write(folder / f"{code}_{index}", files)
            old, new = run(seed, "check", source, "--json"), run(rebuilt, "check", source, "--json")
            if old != new:
                raise ValueError(f"{code} diagnostic {index} differs: {old!r} != {new!r}")
            if old[0] != 1 or json.loads(old[1])["code"] != code:
                raise ValueError(f"expected {code} from program {index}, got {old!r}")
            rejected += 1
    print(f"Constants, enums and match agreed on {len(GOOD)} programs and {rejected} rejections "
          f"with {len(BAD)} codes")
