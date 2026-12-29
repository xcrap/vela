"""Small projects whose names, positions and errors cross a file boundary."""
import json
from pathlib import Path
import random
import subprocess
import sys

import mutation_cases

ROOT = Path(__file__).resolve().parents[3]

GEO = """// São ⚓
struct Point { x: u64, y: u64 }
fn origin() -> Point { return Point(0, 0) }
fn sum(p: Point) -> u64 { return add(p.x, p.y) }
fn add(a: u64, b: u64) -> u64 { return a + b }
fn label(p: Point) -> string { return "é\\t" + text(sum(p)) }
"""
MAIN = """import geo
import pen
fn main() {
    p = geo . origin()
    p.x = geo.
        sum(geo.Point(1, 2))
    print(geo // the name is joined
        .label(p) + "\\n" + pen.draw(p))
}
"""
PEN = """import geo
fn draw(p: geo.Point) -> string { return geo.label(p) + mark(".") }
fn mark(s: string) -> string { return s + "\\"" }
"""
# One bad file at a time: what to change where, then the first error and its
# place. The position and the printed name must belong to that file, also when
# a name was qualified after parsing.
CHANGES = {
    "unknown call": ("pen.vel", "mark(\".\")", "marks(\".\")", "unknown_function pen.vel:2:57"),
    "unknown module": ("pen.vel", "import geo\n", "", "unknown_module pen.vel:1:9"),
    "unknown member": ("main.vel", "pen.draw(p)", "pen . drew(p)", "unknown_function main.vel:8:28"),
    "split member": ("main.vel", ".label(p)", ".lable(p)", "unknown_function main.vel:7:11"),
    "entry fallback": ("geo.vel", "text(sum(p))", "text(main(p))", "unknown_function geo.vel:6:52"),
    "wrong record": ("pen.vel", "p: geo.Point", "p: Point", "unknown_type pen.vel:2:9"),
    "local record": ("main.vel", "geo.Point(1, 2)", "Point(1, 2)", "unknown_function main.vel:6:13"),
    "arity": ("main.vel", "geo.Point(1, 2)", "geo.Point(1)", "arity main.vel:6:13"),
    "imported arity": ("geo.vel", "add(p.x, p.y)", "add(p.x)", "arity geo.vel:4:34"),
    "type": ("geo.vel", "a + b", "a + \"\\t\"", "type_mismatch geo.vel:5:44"),
    "field": ("geo.vel", "p.y)", "p.z)", "unknown_field geo.vel:4:43"),
    "syntax": ("geo.vel", "a + b", "a + ", "syntax_error geo.vel:5:45"),
    "character": ("geo.vel", "a + b", "a + ⚓", "invalid_character geo.vel:5:44"),
    "zero": ("pen.vel", "s + ", "s\0 + ", "invalid_character pen.vel:3:40"),
    "escape": ("pen.vel", "\\\"", "é\\q", "invalid_escape pen.vel:3:45"),
    "end of file": ("geo.vel", "}\n", "\n", "syntax_error geo.vel:3:1"),
    "last brace": ("geo.vel", "text(sum(p)) }", "text(sum(p))", "syntax_error geo.vel:7:1"),
    "duplicate": ("geo.vel", "fn add", "fn sum", "duplicate geo.vel:5:4"),
    "reserved": ("pen.vel", "fn mark", "fn print", "reserved pen.vel:3:4"),
    "missing": ("pen.vel", "import geo", "import geom", "missing_module pen.vel:1:8"),
    "twice": ("main.vel", "import pen", "import geo", "duplicate_import main.vel:2:8"),
    "cycle": ("geo.vel", "// São ⚓", "import pen", "import_cycle pen.vel:1:8"),
    "own name": ("geo.vel", "// São ⚓", "import geo", "import_cycle geo.vel:1:8"),
    "empty": ("geo.vel", GEO, "", "unknown_type pen.vel:2:9"),
    "late import": ("pen.vel", "\nfn mark", "\nimport geo\nfn mark", "import_order pen.vel:3:1"),
    # Only the first error in source order counts, in calls and names alike.
    "nested modules": ("pen.vel", "geo.label(p)", "ink.dry(pot.lid(1))", "unknown_module pen.vel:2:42"),
    "operand modules": ("pen.vel", "geo.label(p) + mark(\".\")", "geo.label(ink.a(1)) + pot.b(2)",
                        "unknown_module pen.vel:2:52"),
    "module then reserved": ("geo.vel", "add(p.x, p.y) }\nfn add", "ink.add(1) }\nfn print",
                             "unknown_module geo.vel:4:34"),
    "reserved then module": ("geo.vel", "fn sum(p: Point) -> u64 { return add(", "fn text(p: Point) -> u64 { return ink.add(",
                             "reserved geo.vel:4:4"),
    "module then type": ("geo.vel", "add(p.x, p.y) }\nfn add(a: u64", "ink.add(1) }\nfn add(a: ink.Pot",
                         "unknown_module geo.vel:4:34"),
    "type then module": ("geo.vel", "sum(p: Point) -> u64 { return add(", "sum(p: ink.Pot) -> u64 { return pot.add(",
                         "unknown_module geo.vel:4:8"),
}


def projects():
    good = {"main.vel": MAIN, "geo.vel": GEO, "pen.vel": PEN}
    yield "accepted", good
    for name, (file, old, new, _) in CHANGES.items():
        if old not in good[file]:
            raise ValueError(f"project case {name} no longer changes {file}")
        yield name, {**good, file: good[file].replace(old, new)}
    rng = random.Random(41)
    for file in good:
        for index, changed in enumerate(mutation_cases.mutants(rng, good[file], 80)):
            yield f"{file} {index}", {**good, file: changed}
    # The same names in every module. Each call must stay inside its own.
    body = ("fn run(n: u64) -> u64 { if n == 0 { return 0 }\n return run(n - 1) + twice(n) }\n"
            "fn twice(n: u64) -> u64 { return n * %d }\n")
    yield "same names", {
        "main.vel": "import a\nimport b\n" + body % 2 + "fn main() { print(run(3) + a.run(2) + b . run(1)) }\n",
        "a.vel": "import b\n" + body % 3 + "fn both() -> u64 { return b.twice(1) + twice(1) }\n",
        "b.vel": body % 5,
    }
    # Closures, nested blocks and long lists of qualified calls in a module.
    calls = " + ".join(f"one({i}) + b . one({i})" for i in range(25))
    yield "many names", {
        "main.vel": "import a\nfn main() { print(a.total()) }\n",
        "a.vel": "import b\nfn one(n: u64) -> u64 { return n }\nfn total() -> u64 {\n x = 0\n"
                 + "".join(f" if x < {i} {{ x = {calls} }} else {{ while x > {i} {{ x = b.one(x) - one(1) }} }}\n"
                           for i in range(40)) + " return x\n}\n",
        "b.vel": "fn one(n: u64) -> u64 { return n + 1 }\n",
    }
    yield "invalid UTF-8", {"main.vel": b"fn main() { print(\"\xff\") }\n"}
    yield "invalid UTF-8 import", {"main.vel": "import a\nfn main() {}\n", "a.vel": b"// \xc3("}
    yield "byte order mark", {"main.vel": "\ufefffn main() {}\n"}
    yield "bundled", {"main.vel": "import json\nimport net\nfn main() { print(json.missing(1)) }\n"}


def first_error(driver, folder, files):
    for file, text in files.items():
        (folder / file).write_text(text)
    done = subprocess.run([driver, "check", "main.vel", "--json"], cwd=folder, capture_output=True, text=True)
    reply = json.loads(done.stdout)
    return "" if reply["ok"] else "{code} {file}:{line}:{column}".format(**{**reply, "file": Path(reply["file"]).name})


def check(folder, seed, rebuilt=None):
    """Both compilers share the loader, so comparing them alone would miss its bugs."""
    work = folder / "projects"
    work.mkdir()
    expected = {"accepted": "", **{name: change[-1] for name, change in CHANGES.items()}}
    cases = list(projects())
    for driver in filter(None, (seed, rebuilt)):
        for name, files in cases:
            found = first_error(Path(driver).resolve(), work, files) if name in expected else None
            if found != expected.get(name):
                raise ValueError(f"{driver} found {found!r} in the project {name!r}, expected {expected[name]!r}")
    if rebuilt is None:
        print(f"Projects matched {len(expected)} expected outcomes")
        return
    sys.path.append(str(ROOT / "tools"))
    import compare_compilers
    valid, rejected, problems = compare_compilers.check(seed, rebuilt, cases, jobs=4)
    if problems or not valid or not rejected:
        raise ValueError(f"the compilers differ in {len(problems)} projects: {problems[:1]}")
    print(f"Projects matched {len(expected)} expected outcomes, {valid} programs and {rejected} rejections")
