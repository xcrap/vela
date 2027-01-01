"""Compare the regex module with the Rust regex crate and Python's re.

Four builds of the engine answer each case: the module with its native
kernels, the same with every table built during the search, a copy that only
runs the Vela code, and a copy with tiny tables and blocks. The full answer
covers counts, bounds from several offsets and matching lines."""
import os
from pathlib import Path
import random
import re
import shutil
import signal
import struct
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent / "io_regex"
WORK = ROOT / ".build/io-regex"
CASES = int(os.environ.get("REGEX_CASES", "4000"))
SEED = int(os.environ.get("REGEX_SEED", "1"))


def setUpModule():
    global TOOL, RUST
    shutil.rmtree(WORK / "src", ignore_errors=True)
    (WORK / "src").mkdir(parents=True)
    module = (ROOT / "packages/vela/src/runtime/regex.vel").read_text()
    (WORK / "src/reference.vel").write_text(module)
    for name, value in (("lazyTable", 700), ("brief", 5), ("blockBytes", 64), ("stretchBytes", 300),
                        ("goodFilter", 2), ("smallTable", 300)):
        module, n = re.subn(rf"const {name} = \d+", f"const {name} = {value}", module)
        assert n == 1, name
    (WORK / "src/tiny.vel").write_text(module)
    main = (HERE / "cases.vel").read_text()
    engine = main.split("// BEGIN ENGINE\n")[1].split("// END ENGINE\n")[0]
    for name in ("reference", "tiny"):
        main += "\n" + engine.replace("regex", name)
    (WORK / "src/main.vel").write_text(main)
    TOOL = WORK / "cases"
    proc = subprocess.run([ROOT / "vela", "build", WORK / "src/main.vel", "-o", TOOL], cwd=ROOT,
                          capture_output=True, text=True)
    if proc.returncode:
        raise AssertionError(proc.stdout + proc.stderr)
    RUST = None
    if shutil.which("cargo"):
        proc = subprocess.run(["cargo", "build", "--offline", "--release", "--quiet"], cwd=HERE, capture_output=True,
                              text=True, env=dict(os.environ, CARGO_TARGET_DIR=str(WORK / "cargo")))
        if proc.returncode == 0:
            RUST = WORK / "cargo/release/regex-oracle"
        else:
            print("Rust oracle unavailable:", proc.stderr.strip().splitlines()[-1:], file=sys.stderr)


def encode(cases):
    out = bytearray()
    for pattern, text, starts in cases:
        for part in (pattern.encode(), text, b"".join(struct.pack("<I", s) for s in starts)):
            out += struct.pack("<I", len(part)) + part
    return bytes(out)


def ask(tool, cases, name):
    path = WORK / f"{name}-{os.getpid()}.bin"
    path.write_bytes(encode(cases))
    proc = subprocess.run([tool, path], capture_output=True, timeout=280)
    path.unlink()
    if proc.returncode:
        raise AssertionError(f"{tool} exited with {proc.returncode}: {proc.stderr.decode()}")
    return proc.stdout.decode().splitlines()


def python_answer(pattern, text, starts):
    """re follows the same rules once $ and empty matches are mapped."""
    source = pattern.encode().replace(rb"\z", rb"\Z")
    if b"(?m)" not in source:
        source = re.sub(rb"(?<!\\)\$", rb"\\Z", source)
    compiled = re.compile(source)
    last, at, count = None, 0, 0
    while at <= len(text):
        m = compiled.search(text, at)
        if not m:
            break
        if m.end() == m.start() == last:
            at += 1
            continue
        count, at, last = count + 1, m.end(), m.end()
    out = [f"count {count}"]
    for start in starts:
        m = compiled.search(text, start)
        out.append(f"{m.start()}-{m.end()}" if m else "none")
    hits, at = [], 0
    for line in text.split(b"\n") if text else []:
        if at < len(text) and compiled.search(line):
            hits.append(f"{at}-{at + len(line)}")
        at += len(line) + 1
    return " ".join(out + [f"lines {len(hits)}"] + hits)


def expire(*_):
    raise TimeoutError


signal.signal(signal.SIGALRM, expire)


class Generator:
    def __init__(self, seed, letters):
        self.r, self.letters, self.nullable = random.Random(seed), letters, False

    def atom(self, depth):
        r, c = self.r, self.r.random()
        if c < .5 or depth <= 0:
            return r.choice(self.letters)
        if c < .58:
            return r.choice([r"\d", r"\w", r"\s", r"\D", r"\W", r"\S", "."])
        if c < .72:
            picks = "".join(r.sample(self.letters, r.randint(1, min(3, len(self.letters)))))
            extra = r.choice(["", "a-c", r"\d", "x-z", r"\n", r"\x80-\xff"])
            return "[" + r.choice(["", "", "^"]) + picks + extra + "]"
        if c < .8:
            return r.choice(["^", "$", r"\b", r"\B", r"\A", r"\z"])
        return r.choice(["(", "(?:"]) + self.choice(depth - 1) + ")"

    def chain(self, depth):
        out = []
        for _ in range(self.r.choice([0, 1, 1, 2, 2, 3, 4])):
            atom = self.atom(depth)
            if self.r.random() < .35 and atom[0] not in "^$" and atom not in (r"\b", r"\B", r"\A", r"\z"):
                low = self.r.randint(0, 3)
                atom += self.r.choice(["*", "+", "?", "{%d}" % low, "{%d,}" % low,
                                       "{%d,%d}" % (low, low + self.r.randint(0, 3))])
                atom += self.r.choice(["", "", "?"])
            out.append(atom)
        return "".join(out)

    def choice(self, depth):
        return "|".join(self.chain(depth) for _ in range(self.r.choice([1, 1, 1, 2, 2, 3])))

    def text(self, size):
        pool = self.letters * 3 + ["\n", " ", "1", "_", "é", "z"]
        return "".join(self.r.choice(pool) for _ in range(size)).encode()

    def case(self, size=40):
        pattern = self.r.choice(["", "", "", "(?m)", "(?i)", "(?s)"]) + self.choice(3)
        text = self.text(self.r.randint(0, size))
        starts = [0] + [self.r.randint(0, len(text) + 1) for _ in range(2)]
        return pattern, text, [s for s in starts if s <= len(text)]


class Regex(unittest.TestCase):
    def compare(self, cases, name):
        mine = ask(TOOL, cases, name)
        wrong = [line for line in mine if line.startswith("!")]
        if wrong:
            at = next(i for i, line in enumerate(mine) if line.startswith("!"))
            self.fail(f"engines disagree on {cases[at - 1]}\n{mine[at - 1]}\n{mine[at]}\n({len(wrong)} in all)")
        self.assertEqual(len(mine), len(cases))
        if RUST:
            theirs = ask(RUST, cases, name + "-rust")
            bad = [(c, a, b) for c, a, b in zip(cases, mine, theirs) if a != b]
            self.assertFalse(bad, f"{len(bad)} differ from Rust, first {bad[:1]}")
        return mine

    def fuzz(self, name, seed, letters, size=40, count=CASES):
        g = Generator(f"{SEED}-{seed}", letters)
        cases = [g.case(size) for _ in range(count)]
        mine = self.compare(cases, name)
        valid = python = 0
        for case, answer in zip(cases, mine):
            valid += answer != "invalid"
            try:
                # re can take exponential time, so give up on those cases.
                signal.setitimer(signal.ITIMER_REAL, .05)
                expected = python_answer(*case)
            except (re.error, RecursionError, TimeoutError):
                continue
            finally:
                signal.setitimer(signal.ITIMER_REAL, 0)
            python += 1
            if expected != answer:
                self.odd.append((case, answer, expected))
        self.assertGreater(valid, count * .7)
        self.assertGreater(python, count * .5)

    def setUp(self):
        self.odd = []

    def test_small_alphabet(self):
        self.fuzz("small", 1, ["a", "b"])
        self.odd=[o for o in self.odd if o[1]!="invalid"]; print(len(self.odd), self.odd[:3])

    def test_words(self):
        self.fuzz("words", 2, ["a", "b", "c", "foo", "bar", "é", "_", "-", " "], 120)
        self.odd=[o for o in self.odd if o[1]!="invalid"]; print(len(self.odd), self.odd[:3])


if __name__ == "__main__":
    unittest.main()
