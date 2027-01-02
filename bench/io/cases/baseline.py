"""Process startup and the five homepage command-line tasks.

The Vela programs are the ones in bench/homepage. home_regex only accepts two
expressions joined by .* and is not Vela's regex module, which regex.py times
on the same pattern. The Rust programs are tuned for each task, and one of them
counts a folder with several workers. Blood runs its own command-line tools with
one worker. bgrep does the same task, but bawk2 and bjq interpret a program in
their own language, so they count as tools. stream.py has a Blood program that
only sums a column. Blood's tools come from bench/homepage/build_blood.sh. Point
BLOOD_HOMEPAGE_BIN at their folder."""
import json
from pathlib import Path
import re
import sys

from harness import Case, ROOT, homepage

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "bench/homepage"))
import full  # noqa: E402

REGEX = "svc-(0[0-9]|1[0-5]).*ms=[89][0-9]{2}"
LIMIT = 500


def build(ctx):
    programs = HERE / "programs"
    for name in ("cli", "regex"):
        ctx.vela(ROOT / f"bench/homepage/{name}.vel", f"home_{name}")
    ctx.vela(programs / "baseline_hello.vel", "hello_vela")
    ctx.clang(programs / "baseline_hello.c", "hello_c")
    ctx.rivals("hello", "tree", "column")
    ctx.cargo(programs / "regex_rust", "regex-lines", "regex_rust")
    ctx.cargo(programs / "grep_rust", "grep_rust", "grep_rust")
    ctx.rust(ROOT / "bench/homepage/cli.rs", "home_rust")
    ctx.blood(programs / "baseline_blood", "hello.main", "hello_blood")
    home = ctx.data / f"homepage-{ctx.scale}"
    if not (home / "done").exists():
        home.mkdir(exist_ok=True)
        if ctx.scale == "full":
            full.generate(home, True)
        else:
            import run as homepage
            homepage.fixture_filter(home / "array.json", 3000)
            homepage.fixture_column(home / "rows.tsv", 5000)
            full.log(home / "log50m.txt", 2000)
            homepage.fixture_tree(home / "tree", 60, "NEEDLE_A", 4, "leaf")
            homepage.fixture_tree(home / "source", 40, "pub fn", 3, "item")
        (home / "done").touch()


def sorted_lines(want):
    """Tools may walk in any order, print ./ first or list files with no match."""
    def normal(data):
        return sorted(line[2:] if line.startswith(b"./") else line for line in data.split(b"\n")
                      if line and not line.endswith(b":0"))
    want = normal(want)

    def expect(data):
        if normal(data) != want:
            raise ValueError("lines differ")
        return len(want)
    return expect


def found(folder, needle, counting):
    out = []
    for path in sorted(p for p in Path(folder).rglob("*") if p.is_file()):
        hits = [(n, line) for n, line in enumerate(path.read_bytes().split(b"\n"), 1) if needle in line]
        if counting and hits:
            out.append(b"%s:%d" % (str(path).encode(), len(hits)))
        elif not counting:
            out += [b"%s:%d:%s" % (str(path).encode(), n, line) for n, line in hits]
    return b"\n".join(out) + b"\n"


def size(path):
    return path.stat().st_size if path.is_file() else sum(p.stat().st_size for p in path.rglob("*") if p.is_file())


def cases(ctx):
    bin, home = ctx.bin, ctx.data / f"homepage-{ctx.scale}"
    workers = 6  # Took Rust less CPU time and less wall time than 10 or 14.
    log, rows, events, tree = (home / n for n in ("log50m.txt", "rows.tsv", "array.json", "tree"))
    # The real compiler tree, when present, makes a better search corpus.
    tools = homepage("bin")
    compiler = tools and tools.parent / "compiler"
    source = home / "source"
    if compiler and compiler.is_dir() and ctx.scale == "full":
        source = compiler
    env = {"LC_ALL": "C", "BGREP_NO_CACHE": "1"}
    rg = [ctx.tool("rg"), "--no-config", "--no-ignore", "--hidden", "--color=never"]

    def case(name, path, commands, blood, expect):
        if tools:
            commands["blood" if blood[0] == "bgrep" else "blood " + blood[0]] = [tools / blood[0], *blood[1:]]
        return Case(name, commands, expect, size(path), ("vela", "blood", "rust", f"rust {workers} workers"), env, inputs=[path],
                    stdout_only=True)

    yield Case("startup", {k: [bin / f"hello_{k}"] for k in ("vela", "blood", "c")} | {"rust": [bin / "hello"]},
               b"hello\n", native=("vela", "rust", "blood", "c"))
    pattern = re.compile(REGEX.encode())
    lines = [line for line in log.read_bytes().split(b"\n") if pattern.search(line)]
    yield case("regex log", log, {
        "vela": [bin / "home_regex", log, REGEX], "rust": [bin / "regex_rust", log, REGEX],
        "ripgrep": [*rg, "-j1", "-a", "-N", "--no-unicode", REGEX, log], "BSD grep": ["/usr/bin/grep", "-E", REGEX, log]},
        ("bgrep", "-j1", "-a", REGEX, log), b"\n".join(lines) + b"\n")
    yield case("search source", source, {
        "vela": [bin / "home_cli", "words", source, "pub fn"], "rust": [bin / "grep_rust", "-n", "pub fn", source],
        "ripgrep": [*rg, "-j1", "-n", "-a", "-F", "pub fn", source]},
        ("bgrep", "-j1", "-uu", "-a", "-n", "pub fn", source), sorted_lines(found(source, b"pub fn", False)))
    yield case("count folder", tree, {
        "vela": [bin / "home_cli", "count", tree, "NEEDLE_A"], "rust": [bin / "grep_rust", "-c", "NEEDLE_A", tree],
        f"rust {workers} workers": [bin / "tree", "count", tree, "NEEDLE_A", workers],
        "ripgrep": [*rg, "-j1", "-a", "-c", "-F", "NEEDLE_A", tree]},
        ("bgrep", "-j1", "-uu", "-a", "-c", "NEEDLE_A", tree), sorted_lines(found(tree, b"NEEDLE_A", True)))
    total = sum(int(line.split(b"\t")[2]) for line in rows.read_bytes().splitlines())
    yield case("sum column", rows, {
        "vela": [bin / "home_cli", "sum", rows], "rust": [bin / "column", rows]},
        ("bawk2", "-F", "\\t", '{s+=$3} END{printf "%.0f\\n", s}', rows), b"%d\n" % total)
    ids = "".join(f"{o['id']}\n" for o in json.loads(events.read_text()) if o["status"] >= LIMIT)
    yield case("filter json", events, {
        "vela": [bin / "home_cli", "filter", events, LIMIT], "rust": [bin / "home_rust", "filter", events, LIMIT]},
        ("bjq", "-r", f".[] | select(.status >= {LIMIT}) | .id", events), ids.encode())
