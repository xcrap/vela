"""Differential grammar tests. Both hosts parse the same unreduced source."""
from itertools import product
from pathlib import Path
import random
import subprocess
import sys

import call_cases
import declaration_cases
import statement_cases
import type_cases
import tree_cases
import lex_cases
import literal_cases
import name_cases
import modules

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "src"
ROOT = HERE.parents[2]
OPS = "|| && == != < > <= >= | ^ & << >> + - * / %".split()


def sources():
    for left, right in product(OPS, repeat=2):
        for style in ("a {} b {} c", "-a {} (b {} c?)", "(a\n{} b) {}\n ~c"):
            yield "fn f() { return " + style.format(left, right) + " }"
    for literal in ('"a\0b"', "'\0'", 'a\0b'):
        yield "fn f() { return " + literal + " }"
    for n in (0, 1, 60, 61, 62, 63, 64, 65, 512):
        for text in ("!" * n + "true", "1 + " * n + "2", "(" * n + "x" + ")" * n,
                     "f(" * n + "x" + ")" * n, "(" + "1+" * n + "x) + y?",
                     "a[" * n + "i" + "]" * n):
            yield "fn f() { return " + text + " }"
    for text in ("a\n-b", "a\n+ b", "-a? + b", "(!a)?", "(-a?)?", "(x\n?)",
                 "call(mut p, lib.name(a[3],), [a + x, y])", "fn[x](y) { return x*y }",
                 "a??", "f((", "!!", "1 + )", "(a + (b]", "x ? +", "a + @", "f(1,",
                 '"ç" + "\\q"', "'\\xg1'", "0x", "1.0e+", "x + // EOF"):
        yield 'fn f() { label = "São"\n return ' + text + " }"
    # Mixtures include valid and malformed cases. Diagnostics must agree
    # even when the left side has already built a large tree.
    rng = random.Random(1406)
    parts = OPS + ["(", ")", "a", "b", "0", "7", "?", "~", "!", "fn", "mut",
                   "f(", ")", ",", "[", "]", ".", "a?", "a[1]", "'x'", "\n"]
    for _ in range(1200):
        s = " ".join(rng.choices(parts, k=rng.randrange(1, 35)))
        yield "fn f() { return " + s + " }"
    for cases in (call_cases, lex_cases, literal_cases, declaration_cases, statement_cases,
                  name_cases, tree_cases, type_cases):
        yield from cases.sources()
    for module in modules.SOURCES:
        yield module.read_text()
    for folder in ("examples", "bench/upstream/full/vela", "packages/vela-web/example"):
        for path in sorted((ROOT / folder).rglob("*.vel")):
            yield path.read_text()


def host(folder, objects, stage=False):
    target = folder / ("stage-tree" if stage else "seed-tree")
    args = ["rustc", "--edition=2021", SRC / "parse_probe.rs", "-o", target]
    if stage:
        args += ["--cfg", "vela_bootstrap"]
    for obj in objects:
        args += ["-C", f"link-arg={obj}"]
    subprocess.run(args, check=True)
    return target


def check(folder, objects):
    linux = sys.platform == "linux"
    seed = folder / "seed.o"
    flags = ["-x", "assembler-with-cpp", "-D_vela_scan_word=vela_scan_word",
             "-D_vela_scan_trivia=vela_scan_trivia"] if linux else []
    subprocess.run(["cc", *flags, "-c", SRC / "scan.s", "-o", seed], check=True)
    programs = list(sources())
    # Length prefixes allow embedded NUL diagnostics to reach the lexer.
    data = bytearray()
    for program in programs:
        payload = program.encode()
        data.extend(len(payload).to_bytes(4, "little"))
        data.extend(payload)

    def trees(exe):
        rows = subprocess.check_output([exe], input=data).splitlines()
        if len(rows) != len(programs):
            raise ValueError(f"{exe} returned an incomplete parse")
        return rows

    a = trees(host(folder, [seed]))
    b = trees(host(folder, objects, stage=True))
    for index, (before, after) in enumerate(zip(a, b)):
        if before != after:
            raise ValueError(f"parser disagreement in case {index}: {programs[index][:150]!r} "
                             f"seed {before[:300]!r} stage {after[:300]!r}")
    errors = sum(row.startswith(b"Err(") for row in a)
    if not (0 < errors < len(a)):
        raise ValueError("expected both trees and diagnostics")
    print(f"Parser matched {len(a)-errors:,} trees and {errors:,} diagnostics")
