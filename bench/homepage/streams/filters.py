"""Measure the record filter of the homepage on Apple Silicon.

Every program prints the id of each record whose status is at least 500.
`array` is the pinned input of the public comparison, 100,000 records with
the same fields in the same order. The other documents hold these records in
different layouts, because Vela is fastest when all records look alike.
`mixed` is the irregular fixture of the public correctness check.

Rust and Blood run twice, as the public comparison builds them and with full
link-time optimization. Vela has to win against both builds. Blood also gets
the name of the chip that was fastest in the search of variants.py.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import build
import corpora
import run
from run import lock

HOMEPAGE = build.HERE.parent
QUERY = ".[] | select(.status >= 500) | .id"
COMMANDS = {
    "vela": ["vela-filter", "filter", "{file}", "500"],
    "rust": ["rust-filter", "filter", "{file}", "500"],
    "rust-lto": ["rust-filter-lto", "filter", "{file}", "500"],
    "blood": ["blood-filter", "-r", QUERY, "{file}"],
    "blood-lto": ["blood-filter-lto", "-r", QUERY, "{file}"],
}
RUST = {"rust": [], "rust-lto": ["-C", "lto=fat", "-C", "codegen-units=1"]}
BLOOD = {"blood": ["--release", "--opt", "3"], "blood-lto": ["--release", "--opt", "3", "--lto", "full"]}
# bjq, the one package it needs and the list of packages, all from the archive
# that ../build_blood.sh pins.
BLOOD_SOURCES = ("bjq", "regex", "workspace.blood")
BLOOD_PIN = "8aa4e564849764cba360be95e59bda7fe5c60f50bced27c486669629bf11440c"
# The first hash is the one in bench/homepage/full.py.
PINS = {
    "filter-array.json": "5953804a64bacc258fb5e09f4c6d46663cb25acbdb90eca970b05aaf0f0a4edc",
    "filter-spaced.json": "40f14a890cac741e7a8a1a8630ca31745bd27d724c5bf4e49260759bb04a6869",
    "filter-pretty.json": "cea0c2ff4cbc9913328d06ad4d35e478bc033b22e72607e32f84e6ca169538e8",
    "filter-nested.json": "38797181c2b6557d355245bdb71a495e186f59cb49d6188b9e89e7f7dba423c5",
    "filter-optional.json": "c87d2857775de178f1dba4845cfa36a11fed6ea62a4e11bfd26648918d7c3dd6",
    "filter-shuffled.json": "e057848d1dffbbb8293b3493c5b4fc735181ac0102c97eb8807f3c0ecdcb655d",
    "filter-mixed.json": "2489f10afee264c7f63b0d2c7ed74e6ebaeccb14d32d7e50299318a1b10e9d85",
}


# One record that breaks the rules of JSON, between correct ones. The last two
# documents break them at the end.
BAD_RECORDS = {
    "the number `1-2e+`": b'{"id":1,"status":500,"x":1-2e+}',
    "the number `01`": b'{"id":1,"status":500,"x":01}',
    "the number `1.`": b'{"id":1,"status":500,"x":1.}',
    "a control byte in a string": b'{"id":1,"status":500,"x":"a\tb"}',
    "the escape `\\q`": b'{"id":1,"status":500,"x":"\\q"}',
    "the escape `\\u12x4`": b'{"id":1,"status":500,"x":"\\u12x4"}',
    "invalid UTF-8": b'{"id":1,"status":500,"x":"\xff"}',
    "a missing colon": b'{"id" 1,"status":500}',
}


def malformed(members=b'"status":500', head=b"[", tail=b"]"):
    """Return {description: document}. No parser may accept any of them."""
    def record(text):
        return text.replace(b'"status":500', members)

    good = b",".join([record(b'{"id":1,"status":500,"x":1}')] * 40)
    return {**{name: head + good + b"," + record(bad) + b"," + good + tail for name, bad in BAD_RECORDS.items()},
            "a document that stops early": head + good[:-9], "a comma after the last record": head + good + b"," + tail}


def accepted(out):
    """Return the malformed documents that each program accepts."""
    found = {}
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "document"
        for program, (exe, *args) in COMMANDS.items():
            command = [out / exe, *(str(path) if arg == "{file}" else arg for arg in args)]
            path.write_bytes(b'[{"id":7,"status":500}]')
            run.execute(command, b"7\n", False)
            found[program] = []
            for name, document in malformed().items():
                path.write_bytes(document)
                if not subprocess.run(command, capture_output=True, timeout=20).returncode:
                    found[program].append(name)
    return found


def homepage():
    """Load the homepage runner. Its name collides with the one beside this file."""
    sys.path.append(str(HOMEPAGE))
    spec = importlib.util.spec_from_file_location("homepage_run", HOMEPAGE / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def layouts(rows):
    """Write the same records in several ways, in an order fixed by a seed."""
    def compact(rows):
        return json.dumps(rows, separators=(",", ":"))

    def draw(n):
        nonlocal state
        state = (state * 6364136223846793005 + 1442695040888963407) % (1 << 64)
        return (state >> 33) % n

    state = 20181210
    nested = [{**row, "meta": {"ok": draw(2) == 0, "tags": [["a", "bc", {"n": k}][draw(3)] for k in range(draw(5))]}} for row in rows]
    optional = [{k: v for k, v in row.items() if k in ("id", "status") or draw(10)} for row in rows]
    reordered = []
    for row in rows:
        keys, state = corpora.shuffled(row, state)
        reordered.append({k: row[k] for k in keys})
    return {"spaced": json.dumps(rows), "pretty": json.dumps(rows, indent=2), "nested": compact(nested),
            "optional": compact(optional), "shuffled": compact(reordered)}


def documents(out):
    """Create or check every input. Return its file names."""
    public = homepage()
    names = list(PINS)
    if not all((out / name).exists() for name in names):
        public.full.events(out / names[0])
        for name, text in layouts(json.loads((out / names[0]).read_text())).items():
            (out / f"filter-{name}.json").write_text(text)
        public.fixture_filter(out / names[-1], 60000)
    for name in names:
        if build.digest(out / name) != PINS[name]:
            raise ValueError(f"incorrect {name}, remove it and generate it again")
    return names


def tree(root, names):
    """Return one hash for all files below some paths, with their names."""
    files = [p for name in names for p in sorted((root / name).rglob("*") if (root / name).is_dir() else [root / name]) if p.is_file()]
    return hashlib.sha256("".join(f"{p.relative_to(root)} {build.digest(p)}\n" for p in files).encode()).hexdigest()


def build_vela(out):
    """Build the Vela filter again and keep the record of the other programs."""
    builds = json.loads((out / "filter-build.json").read_text())
    build.run(["./vela", "build", HOMEPAGE / "cli.vel", "-o", out / "vela-filter"], build.ROOT, VELA_DRIVER="self-hosted")
    builds["vela"] = {"compiler": run.version("./vela", "--version"), "settings": "", "source_sha256": build.digest(HOMEPAGE / "cli.vel"),
                      "binary_sha256": build.digest(out / "vela-filter")}
    (out / "filter-build.json").write_text(json.dumps(builds, indent=1) + "\n")


def build_all(out, blood):
    """Build every program from source and record how in filter-build.json.

    blood is a directory made by ../build_blood.sh. The programs come from its
    src folder and use its separate store.
    """
    flags = homepage().RUST_FLAGS
    builds = {}

    def note(program, compiler, settings, source):
        exe = COMMANDS[program][0]
        builds[program] = {"compiler": compiler, "settings": settings, "source_sha256": source, "binary_sha256": build.digest(out / exe)}

    build.run(["./vela", "build", HOMEPAGE / "cli.vel", "-o", out / "vela-filter"], build.ROOT, VELA_DRIVER="self-hosted")
    note("vela", run.version("./vela", "--version"), "", build.digest(HOMEPAGE / "cli.vel"))
    for program, extra in RUST.items():
        build.run(["rustc", *flags, *extra, HOMEPAGE / "cli.rs", "-o", out / COMMANDS[program][0]], out)
        note(program, run.version("rustc", "-V"), " ".join([*flags, *extra]), build.digest(HOMEPAGE / "cli.rs"))
    source = tree(blood / "src", BLOOD_SOURCES)
    if source != BLOOD_PIN:
        raise ValueError("these are not the pinned sources of bjq")
    home, cpu = blood / "home", build.FLAGS["blood_cpu"]
    for program, extra in BLOOD.items():
        build.run(["blood", "build", "bjq.main", *extra, "-o", out / COMMANDS[program][0]], blood / "src",
                  HOME=str(home), BLOOD_DB=str(home / "store"), XDG_CACHE_HOME=str(home / "cache"), BLOOD_CPU=cpu, BLOOD_JOBS="3")
        note(program, run.version("blood", "--version"), " ".join([f"BLOOD_CPU={cpu}", *extra]), source)
    (out / "filter-build.json").write_text(json.dumps(builds, indent=1) + "\n")


def recorded(out):
    """Return the record of the build, and refuse any program that it does not describe."""
    builds = json.loads((out / "filter-build.json").read_text())
    for program, (exe, *_) in COMMANDS.items():
        if builds[program]["binary_sha256"] != build.digest(out / exe):
            raise ValueError(f"{exe} is not the program in filter-build.json")
    return builds


def cells(out, names):
    """Return {file: {program: (command, expected output)}}, answered by Python."""
    result = {}
    for name in names:
        rows = json.loads((out / name).read_text())
        want = "".join(f"{row['id']}\n" for row in rows if row["status"] >= 500).encode()
        result[name] = {program: ([out / exe, *(str(out / name) if arg == "{file}" else arg for arg in args)], want)
                        for program, (exe, *args) in COMMANDS.items()}
    return result


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path, help="a finished build.py directory")
    ap.add_argument("--blood", type=Path, metavar="DIR", help="build the programs, with bjq from this build_blood.sh directory")
    ap.add_argument("--json", type=Path, help="measure and write a report")
    ap.add_argument("--repeat", type=int, default=24)
    args = ap.parse_args()
    if not build.APPLE:
        ap.error("this comparison reads the process counters of Apple Silicon")
    if args.json and (args.json.exists() or args.repeat < 2):
        ap.error("use a fresh report path and at least two turns")
    if args.json:
        lock.refuse_held_back()
    directory = args.out.resolve()
    if args.blood:
        build_all(directory, args.blood.resolve())
    builds = recorded(directory)
    files = documents(directory)
    work = cells(directory, files)
    for file, programs in work.items():
        for command, want in programs.values():
            run.execute(command, want, False)
        print(file, "checked", *programs, flush=True)
    for program, names in accepted(directory).items():
        print(program, "accepts", len(names), "of", len(malformed()), "malformed documents", flush=True)
    if args.json:
        report = run.describe(directory, COMMANDS, args.repeat, files)
        report["builds"] = builds
        report["malformed"] = {"documents": list(malformed()), "accepted": accepted(directory)}
        report["rows"] = {file: {"passes": 1, "bytes": (directory / file).stat().st_size} for file in files}
        run.sweep(report, work, args.repeat, args.json)
