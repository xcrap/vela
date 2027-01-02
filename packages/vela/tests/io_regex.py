"""Compare the regex module with the Rust regex crate and Python's re.

Four builds of the engine answer each case: the module with its native
kernels, the same with every table built during the search, a copy that only
runs the Vela code, and a copy with tiny tables and blocks. The full answer
covers counts, bounds from several offsets and matching lines. Nested
patterns also run with limits on CPU time and memory."""
from concurrent.futures import ThreadPoolExecutor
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
# Each class can run as a part of its own, next to the others.
PART = "-".join(a.split(".")[0] for a in sys.argv[1:] if not a.startswith("-")) or "all"
WORK = ROOT / ".build/io-regex" / PART
CARGO = ROOT / ".build/io-regex/cargo"
CASES = int(os.environ.get("REGEX_CASES", "4000"))
SEED = int(os.environ.get("REGEX_SEED", "1"))


def setUpModule():
    global TOOL, RUST
    shutil.rmtree(WORK / "src", ignore_errors=True)
    (WORK / "src").mkdir(parents=True)
    module = (ROOT / "packages/vela/src/runtime/regex.vel").read_text()
    (WORK / "src/reference.vel").write_text(module)
    for name, value in (("lazyTable", 700), ("brief", 5), ("blockBytes", 64), ("stretchBytes", 300),
                        ("goodFilter", 2), ("smallTable", 300), ("lineReach", 30), ("patience", 12), ("checkEvery", 1), ("levels", 2)):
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
                          capture_output=True, text=True, env=dict(os.environ, VELA_RUNTIME_LOCATIONS="1"))
    if proc.returncode:
        raise AssertionError(proc.stdout + proc.stderr)
    RUST = None
    if shutil.which("cargo"):
        proc = subprocess.run(["cargo", "build", "--offline", "--release", "--quiet"], cwd=HERE, capture_output=True,
                              text=True, env=dict(os.environ, CARGO_TARGET_DIR=str(CARGO)))
        if proc.returncode == 0:
            RUST = CARGO / "release/regex-oracle"
        else:
            print("Rust oracle unavailable:", proc.stderr.strip().splitlines()[-1:], file=sys.stderr)


def encode(cases):
    out = bytearray()
    for pattern, text, starts in cases:
        for part in (pattern.encode(), text, b"".join(struct.pack("<I", s) for s in starts)):
            out += struct.pack("<I", len(part)) + part
    return bytes(out)


def ask(tool, cases, name):
    """Answers in order. Six processes share the cases."""
    def one(first):
        path = WORK / f"{name}-{first}.bin"
        path.write_bytes(encode(cases[first::6]))
        proc = subprocess.run([tool, path], capture_output=True, timeout=250)
        path.unlink()
        if proc.returncode:
            raise AssertionError(f"{tool} exited with {proc.returncode}: {proc.stderr.decode()}")
        lines, kept = proc.stdout.decode().splitlines(), []
        for line in lines:
            # An engine that disagrees adds a line that begins with !.
            if line.startswith("!"):
                kept[-1] += "\n" + line
            else:
                kept.append(line)
        return kept
    answers = [None] * len(cases)
    with ThreadPoolExecutor(6) as pool:
        for first, part in enumerate(pool.map(one, range(min(6, len(cases))))):
            answers[first::6] = part
    return answers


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
        self.r, self.letters, self.skipped = random.Random(seed), letters, set()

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

    @staticmethod
    def maybe_empty(atom):
        try:
            return bool(re.search(r"[$^]|\\[bBAz]", atom) or re.fullmatch(atom.encode(), b""))
        except re.error:
            return True

    def chain(self, depth):
        out = []
        for _ in range(self.r.choice([0, 1, 1, 2, 2, 3, 4])):
            atom = self.atom(depth)
            if self.r.random() < .35 and atom[0] not in "^$" and atom not in (r"\b", r"\B", r"\A", r"\z"):
                # re has its own rules for repeating something empty.
                if atom[0] == "(" and self.maybe_empty(atom):
                    self.nullable = True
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
        self.nullable = False
        pattern = self.r.choice(["", "", "", "(?m)", "(?i)", "(?s)"]) + self.choice(3)
        if self.nullable:
            self.skipped.add(pattern)
        text = self.text(self.r.randint(0, size))
        starts = [0] + [self.r.randint(0, len(text) + 1) for _ in range(2)]
        return pattern, text, [s for s in starts if s <= len(text)]


class Checks(unittest.TestCase):
    def compare(self, cases, name):
        mine = ask(TOOL, cases, name)
        wrong = [(case, line) for case, line in zip(cases, mine) if "\n!" in line]
        if wrong:
            self.fail(f"engines disagree on {wrong[0][0]}\n{wrong[0][1]}\n({len(wrong)} in all)")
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
            # re repeats the last byte of a character, not the whole of it, and
            # never matches \\B in an empty text.
            if answer == "invalid" or case[0] in g.skipped or re.search(r"é\)*[*+?{]|\[[^\]]*é", case[0]) or r"\B" in case[0]:
                continue
            try:
                # re can take exponential time, so give up on those cases. The
                # alarm can still go off while it is being switched off.
                try:
                    signal.setitimer(signal.ITIMER_REAL, .05)
                    expected = python_answer(*case)
                finally:
                    signal.setitimer(signal.ITIMER_REAL, 0)
            except (re.error, RecursionError, TimeoutError):
                continue
            python += 1
            self.assertEqual(answer, expected, case)
        self.assertGreater(valid, count * .7)
        self.assertGreater(python, count * .3)


class Search(Checks):
    def test_small_alphabet(self):
        self.fuzz("small", 1, ["a", "b"])

    def test_words(self):
        self.fuzz("words", 2, ["a", "b", "c", "foo", "bar", "é", "_", "-", " "], 120)

    def test_long_texts(self):
        """Blocks, lanes, filters and samples all need more than 2 KiB."""
        r = random.Random(f"{SEED}-3")
        words = ["alpha", "beta", "error", "svc-12", "ms=801", "", "x" * 300, "é", "trace=0badcafe", "q" * 5000]
        weights = [9, 9, 3, 5, 5, 3, 1, 1, 5, .05]
        patterns = [r"svc-(0[0-9]|1[0-5]).*ms=[89][0-9]{2}", "error|cafe", "^alpha.*beta$", r"[a-f]{4}$", "^$", "x{299}",
                    r"\bbeta\b.*\d{3}", "(?i)ERROR .*ALPHA", "zzz", "[^a-z]{7}", "(?m)^é", r"\w+ \w+ svc", "q{1000}", "a|e",
                    r"=[^ ]*a[^ ]{6}( |$)", r"alpha\n", r"(?s)error.{1,40}é", "x+$", r"a.*b.*c.*d.*e.*f"]
        cases = []
        for size in (2040, 5000, 20000, 66000, 150000):
            text = "".join("".join(w + " " for w in r.choices(words, weights, k=r.randint(0, 12)))[:-1] + "\n"
                           for _ in range(size // 30)).encode()[:size]
            for pattern in patterns:
                cut = text[:size - r.randint(0, 70)]
                cases.append((pattern, cut, [0, r.randint(0, len(cut))]))
        self.compare(cases, "long")


def nested(rng):
    """A pattern of 10 to 200 levels, up to 1,000 bytes, from the pieces that
    make a compiler do work twice: repeats with a large or an empty body,
    alternatives, lazy forms, classes and assertions."""
    atoms = ["a", "b", "ab", "", "^", "$", r"\b", r"\B", "[ab]", "[^a]", ".", r"\w", r"\d", "a?", "a*", "(|a)", "a{3}",
             "(?:^){1000}", "a{0,60}", "[a-z]{20}", ".*", "x", r"\s+", "(a|b|ab)"]
    marks = ["+", "*", "?", "+?", "*?", "??", "{2}", "{8}", "{9}", "{1}", "{0}", "{0,3}", "{2,}", "{3}?", "{1,2}?"]
    if rng.random() < .3:
        marks += ["{1000}", "{0,1000}", "{500,}"]
    few, some = rng.sample(atoms, rng.choice((1, 2, 4, 10))), rng.sample(marks, rng.choice((1, 1, 2, 5)))
    weights = [rng.random() + .01 for _ in range(5)]
    parts = rng.choice((1, 1, 1, 2, 3))
    pattern = rng.choice(("", "", "(?m)", "(?s)", "(?i)"))
    for _ in range(parts):
        part = rng.choice(few)
        for _ in range(rng.randint(10, 200)):
            pair = [part, rng.choice(few)]
            rng.shuffle(pair)
            kind = rng.choices(range(5), weights)[0]
            new = (f"({part}){rng.choice(some)}", f"({pair[0]}|{pair[1]})", f"(?:{pair[0]}{pair[1]})",
                   f"({pair[0]}|{pair[1]}){rng.choice(some)}", f"({part}|{part})" if rng.random() < .3 else f"({part})")[kind]
            if len(new) > 980 // parts:
                break
            part = new
        pattern += part + rng.choice(("", "a", "b$", "|"))
    return pattern


class Bounds(unittest.TestCase):
    """compile, find, count and lines stay within 2 s of CPU time and 128 MB
    for any pattern, and never end the program."""
    def run_all(self, patterns):
        text = WORK / "bounds.txt"
        text.write_bytes((b"xaaaab\naabbaac\n\ncabca b 12\nKk" + b"ab" * 20 + b"\n") * 6)

        def run(pattern):
            proc = subprocess.Popen(["/bin/sh", "-c", 'ulimit -t 2; exec "$@"', "sh", TOOL, "bounds", pattern, text, "all"],
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            with proc.stdout:
                out = proc.stdout.read().decode(errors="replace").strip()
            _, status, usage = os.wait4(proc.pid, 0)
            proc.returncode = os.waitstatus_to_exitcode(status)
            return proc.returncode, out, usage.ru_maxrss * (1 if sys.platform == "darwin" else 1024)
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(run, patterns))
        answered = 0
        for pattern, (code, out, memory) in zip(patterns, results):
            self.assertEqual(code, 0, (pattern, out))
            self.assertLess(memory, 128 << 20, pattern)
            if out.startswith("refused: "):
                self.assertGreater(len(out), 20, pattern)
                continue
            # Matches by find and by count, then lines by lines and by countLines.
            answer = out.split()
            self.assertEqual(len(answer), 4, (pattern, out))
            self.assertEqual(answer[::2], answer[1::2], pattern)
            answered += 1
        return answered

    def test_nested(self):
        rng = random.Random(SEED)
        patterns = [nested(rng) for _ in range(int(os.environ.get("REGEX_NESTED", "500")))]
        self.assertGreater(self.run_all(patterns), len(patterns) // 4)

    def test_repeated_work(self):
        """Large states, and states that are short only because they wait for
        an assertion. Both once took seconds to compile."""
        self.assertEqual(self.run_all([
            "(?:a?){1000}" * 4, "(?:[a-c]?[b-d]?[c-e]?[^a]?){1000}", "(?:[a-c]?[b-d]?[c-e]?[^a]?){1000}$",
            r"(?:\b?[a-c]?[b-d]?[c-e]?[^a]?){800}x", "(?:" + "?".join(f"[{c}-z]" for c in "abcdefghijklmnopqrstuvwx") + "?){160}$",
            r"(?:\b?a?){800}x", "(?:(?:a?b?c?d?){30}){20}x"]), 7)


class Edges(Checks):
    def test_pathological(self):
        """Work stays proportional to the input. Backtracking would not finish."""
        n = 30
        cases = [("(a*)*b", b"a" * 50000, [0]), ("(a|a)*b", b"a" * 50000, [0]), ("(a|aa)+$", b"a" * 50000 + b"b", [0]),
                 ("(x+x+)+y", b"x" * 50000, [0]), ("a?" * n + "a" * n, b"a" * n, [0]),
                 ("(a?){30}a{30}", b"a" * 30, [0]), ("[ab]*a[ab]{14}c", b"abbab" * 8000, [0]),
                 ("(.*)(.*)(.*)(.*)(.*)x", b"y" * 20000, [0]), ("[ab]{1,200}c", b"ab" * 4000, [0]),
                 ("a.*b.*c.*d", b"abc" * 9000, [0])]
        self.compare(cases, "pathological")

    def test_logs(self):
        """Texts long enough for a sample, whose lines share most of their
        words. Starts of matches also turn up in the middle of lines."""
        r = random.Random(f"{SEED}-5")
        words = ["mu", "nu", "msg=mu", "ms=8", "ms=81", "12:3", "12:31:", "12:4", "T12:31:", "2026-12-10T12:39:", "svc=svc-07"]
        def log(lines, minutes):
            return b"".join(b"2026-12-10T12:%02d:%02dZ level=%s svc=svc-%02d ms=%d msg=%s\n" % (
                minutes(i), i % 60, r.choice((b"INFO", b"WARN", b"ERROR")), r.randint(0, 31), r.randint(1, 999),
                " ".join(r.choices(words, k=r.choice((1, 1, 1, 3)))).encode()) for i in range(lines))
        texts = [log(600, lambda i: i // 60 % 60), log(700, lambda i: 30 + i % 2), log(500, lambda i: r.randint(0, 59)),
                 log(900, lambda i: 10 * (i // 150)) + b"2026-12-10T12:31:00Z msg=mu"]
        cases = [(pattern, text, [0, len(text) // 2]) for text in texts for pattern in (
            r"(?m)^2026-12-10T12:3[0-9]:.*msg=mu$", r"(?m)^2026-12-10T12:3.*ms=8[0-9]{2} ", r"12:3[0-9]:.*msg=mu",
            r"(?m)^.*msg=mu$", r"(?m)msg=mu$", r"(?m)^(2026-12-10T12:3|msg).*(mu|nu)$", r"(?m)(^2026.*|svc-07 )ms=8",
            r"svc-(0[0-9]|1[0-5]).*ms=[89][0-9]{2}", r"(?m)^[0-9]+-12-10T12:4", r"^2026-12-10T12:0.*msg=mu", r"(?m)T12:3[01]:\B.*$")]
        self.compare(cases, "logs")

    def test_reading_far_ahead(self):
        """Searches that read on past each match in vain. count remembers
        where earlier ones have been. find starts afresh each time."""
        r = random.Random(f"{SEED}-4")
        def text(size, letters, weights):
            return "".join(r.choices(letters, weights, k=size)).encode()
        cases = []
        for pattern in ("a[^z]*z|a", "(?s)a.*z|[ab]", r"a[^z\n]*z|a", r"[ab](c|[^z]*zz)?", r"\ba[^z]*z\b|a\B|b",
                        "a(?:b[^z]*z)?|b", "a([ab]{2})*z|a", "[ab]([ab]{7})*z|[ab]", "a([ab]{40})*z|a|b"):
            cases += [(pattern, text(5500, "abz", (9, 9, z)), [0, 2000]) for z in (0, .01, 1)]
            cases += [(pattern, text(9000, "ab \nz", (9, 9, 1, .1, .005)), [0])]
        self.compare(cases, "far")
        # Longer than what the count remembers of one search.
        # In the second pattern searches from odd and even offsets are in
        # different rows.
        # With two checkpoints tiny still reads much of the text again, so it
        # gets only the short ones.
        for pattern, size, tail, expected in (
                ("a[^z]*z|a", 9000, b"", 9000), ("a[^z]*z|a", 9000, b"z" + b"ba" * 900, 1 + 900),
                ("a(aa)*z|a", 9001, b"z" + b"ba" * 900, 1 + 900), ("a(aa)*z|a", 9000, b"z", 2),
                ("a(a{40})*z|a", 9000, b"", 9000), ("a(a{40})*z|a", 41 * 200 + 7, b"z" + b"ba" * 900, 7 + 900),
                ("a[^z]*z|a", 70000, b"", 70000), ("a[^z]*z|a", 400000, b"", 400000),
                ("a[^z]*z|a", 400000, b"z" + b"ba" * 50000, 1 + 50000), ("a(aa)*z|a", 400000, b"", 400000),
                ("a(aa)*z|a", 200001, b"z" + b"ba" * 50000, 1 + 50000), ("a(aa)*z|a", 200000, b"z", 2),
                ("a(a{40})*z|a", 100000, b"", 100000), ("a(a{40})*z|a", 41 * 2000 + 7, b"z" + b"ba" * 9000, 7 + 9000)):
            (WORK / "far.txt").write_bytes(b"a" * size + tail)
            for engine in ("regex", "reference", "tiny"):
                if engine == "tiny" and size > 9001:
                    continue
                proc = subprocess.run([TOOL, "count-" + engine, pattern, WORK / "far.txt"], capture_output=True,
                                      text=True, timeout=100)
                self.assertEqual(proc.stdout, f"{expected}\n", (engine, pattern, size))

    def test_nested_groups(self):
        """Nested groups that once took exponential time or too much memory
        in compile, next to a plain pattern with the same matches."""
        text = WORK / "nested.txt"
        text.write_text("xaaaab\naabbaac\n\ncabca b\n" * 9)
        for pattern, plain in (
                ("(" * 20 + "a" + "|b)" * 20, "[ab]"), ("(" * 120 + "a" + "|b)" * 120, "[ab]"),
                ("(" * 14 + "a" + "+)" * 14 + "+", "a+"), ("(" * 100 + "a" + "+)" * 100 + "+", "a+"),
                ("(" * 30 + "a" + "|b)+" * 30, "[ab]+"), ("(" * 40 + "a" + "b?)+" * 40, "a[ab]*"),
                ("(?m)(((^){1000}){1000}){1000}a", "(?m)^a"), ("(" * 10 + "){8}" * 10 + "a", "a"),
                ("(?:(?:" * 60 + "a" + "){1}|c)" * 60, "[ac]")):
            for engine in ("regex", "reference", "tiny"):
                counts = [subprocess.run([TOOL, "count-" + engine, p, text], capture_output=True, text=True, timeout=20)
                          for p in (pattern, plain)]
                self.assertEqual([c.returncode for c in counts], [0, 0], (engine, pattern[:60]))
                self.assertEqual(counts[0].stdout, counts[1].stdout, (engine, pattern[:60]))

    def test_syntax(self):
        for pattern, reason in {
            "(": "missing ) at byte 0", "a)": "unmatched ) at byte 1", "[a": "missing ] at byte 0", "[]": "missing ]",
            "*a": "nothing to repeat at byte 0", "a**": "repeat follows another repeat", "a{2": "expected a count",
            "a{3,2}": "runs backwards", "a{1001}": "over 1000", "{": "write \\{ for a brace", "[z-a]": "runs backwards",
            "\\": "ends after a backslash", r"\q": "unknown escape at byte 0", r"\1": "backreferences", "(?=a)": "unsupported group",
            "(?<n>a)": "unsupported group", r"\xg0": "two hex digits", "[é]": "brackets hold single bytes",
            "[[:nope:]]": "unknown class name", r"[a-\d]": "invalid range", "(?i": "missing )", "(?)": "empty flags",
            "((a{1000}){1000}){1000}": "too large", "(" * 200 + ")" * 200: "nested too deeply", "a" * 20000: "longer than",
            "".join(f"[{chr(97 + i % 26)}{chr(65 + i // 26 % 26)}{chr(33 + i // 676 % 14)}]" for i in range(1100)): "too many different",
        }.items():
            with self.subTest(pattern[:30]):
                proc = subprocess.run([TOOL, "error", pattern], capture_output=True, text=True)
                self.assertEqual((proc.returncode, proc.stderr), (0, ""))
                self.assertIn(reason, proc.stdout)
        valid = ["(){1000}", "((((){1000}){1000}){1000}){1000}", "^*", "a{0}", "[]a]", "[^]a]", "[a-]", "}", "]",
                 r"\x{41}\x41", r"[\x00-\xff]", "|", "a||b", "(|a)+", "", "(?i:A)b", "(?i-s)a", r"[\]\\]", "(?-s).", "[[:alpha:]_]"]
        self.compare([(p, b"aAbB]}\\_\n\x00\xff", [0, 3]) for p in valid], "valid")
        same = ask(TOOL, [(p, b"aaaa b", [0, 2]) for p in ("a{,3}", "a{0,3}")], "same")
        self.assertEqual(same[0], same[1])


    def compare_engines(self, actual, reference, case):
        # The reference file is an exact copy of regex.vel. Every reported
        # line, column, index and length must still agree.
        if isinstance(reference, tuple) and reference[0] == 70 and reference[2].startswith("reference.vel:"):
            self.assertRegex(reference[2], r"^reference\.vel:[1-9]\d*:[1-9]\d* index \d+, length \d+\n$")
            reference = (70, reference[1], "regex.vel:" + reference[2].removeprefix("reference.vel:"))
        self.assertEqual(actual, reference, case)

    def test_damaged_lanes(self):
        """A damaged row or column in any lane of the marking kernel must
        reach the Vela body, which reports it. It must never hang."""
        def run(job):
            engine, seed = job
            try:
                proc = subprocess.run([TOOL, "lanes-" + engine, str(seed)], capture_output=True, text=True, timeout=60)
            except subprocess.TimeoutExpired:
                return "no answer within 60 s"
            return proc.returncode, proc.stdout, proc.stderr
        seeds = range(SEED * 1200, SEED * 1200 + 180)
        with ThreadPoolExecutor(6) as pool:
            mine = list(pool.map(run, [("regex", n) for n in seeds]))
            reference = list(pool.map(run, [("reference", n) for n in seeds]))
        for seed, a, b in zip(seeds, mine, reference):
            self.compare_engines(a, b, f"seed {seed}, kind {seed % 12}")
        for kind in range(12):
            # The Vela body skips a line whose row has any bit above 23, so
            # only the other kinds trap. Kind 8 has no damage.
            codes = {a[0] for a in reference[kind::12]}
            self.assertEqual(codes, {0 if kind in (1, 2, 8, 9, 10) else 70}, f"kind {kind}")

    def test_hostile_steps(self):
        """One wrong offset, row or table entry for walkTo. Both builds must
        print the same or trap the same."""
        def run(job):
            proc = subprocess.run([TOOL, "steps-" + job[0], str(job[1])], capture_output=True, text=True, timeout=60)
            return proc.returncode, proc.stdout, proc.stderr
        seeds = range(SEED * 2100, SEED * 2100 + 210)
        with ThreadPoolExecutor(6) as pool:
            mine = list(pool.map(run, [("regex", n) for n in seeds]))
            reference = list(pool.map(run, [("reference", n) for n in seeds]))
        for seed, a, b in zip(seeds, mine, reference):
            self.compare_engines(a, b, f"seed {seed}, kind {seed % 7}")
        for kind in range(7):
            self.assertIn(70 if kind != 1 else 0, {a[0] for a in reference[kind::7]}, f"kind {kind}")

    def test_damaged_tables(self):
        """Any program can pass its own tables to the helpers. Both builds
        must print the same or trap the same."""
        def run(engine, job):
            proc = subprocess.run([TOOL, "damaged-" + engine, *map(str, job)], capture_output=True, text=True)
            return proc.returncode, proc.stdout, proc.stderr
        base = SEED * 10000
        jobs = [(n, n + 98) for n in range(base, base + 1000, 100)] + [(n, n) for n in range(base + 1, base + 241, 2)]
        with ThreadPoolExecutor(4) as pool:
            mine = list(pool.map(lambda job: run("regex", job), jobs))
            reference = list(pool.map(lambda job: run("reference", job), jobs))
        for job, a, b in zip(jobs, mine, reference):
            self.compare_engines(a, b, job)
        self.assertEqual({a[0] for a in mine[:10]}, {0})
        self.assertGreater(sum(a[0] == 70 for a in mine), 20)


    @unittest.skipUnless(sys.platform == "darwin" and os.uname().machine == "arm64", "needs Apple silicon")
    def test_kernels_next_to_unmapped_pages(self):
        kernels = (ROOT / "tools/darwin/native/regex.s").read_text()
        names = re.findall(r"^// hook \S+ \.Nregex_(\w+)$", kernels, re.M)
        self.assertEqual(len(names), 9)
        for name in names:
            # No body may run here, so each one traps.
            kernels += f"\n.globl _kernel_{name}\n_kernel_{name}:\n    b .Nregex_{name}\n.Nregex_{name}_body:\n    brk #1\n"
        (WORK / "kernels.s").write_text(kernels)
        subprocess.run(["clang", "-O1", "-o", WORK / "guard", HERE / "guard.c", WORK / "kernels.s"], check=True)
        proc = subprocess.run([WORK / "guard"], capture_output=True, text=True)
        self.assertEqual((proc.returncode, proc.stdout), (0, "ok\n"))


    def test_guide(self):
        """Run the programs of docs/regex.md as they are printed there."""
        programs = re.findall(r"```vela\n(import .*?)```", (ROOT / "docs/regex.md").read_text(), re.S)
        self.assertEqual(len(programs), 2)
        users = WORK / "users.txt"
        users.write_text("id=1 user=ana\nid=2\nid=3 user=rui\n")
        self.assertEqual(self.guide(programs[0], "find"), "5 to 13\n24 to 32\n2\n")
        if "fn nextBlock(" not in (ROOT / "packages/vela/src/runtime/fs_stream.vel").read_text():
            self.skipTest("fs.nextBlock is not here yet")
        self.assertEqual(self.guide(programs[1], "stream", "user=r", users), "id=3 user=rui\n")
        # Blocks of 1 MiB cut this text in the middle of lines.
        text = b"".join(b"line %d %s\n" % (i, b"x" * (i % 90)) for i in range(60000)) + b"line 777"
        users.write_bytes(text)
        expected = b"\n".join(line for line in text.split(b"\n") if re.search(rb"7{3}|x{88}$", line)) + b"\n"
        self.assertEqual(self.guide(None, "stream", "7{3}|x{88}$", users).encode(), expected)
        with users.open("rb") as pipe:
            piped = subprocess.run([WORK / "stream", "7{3}|x{88}$", "/dev/stdin"], stdin=pipe, capture_output=True)
        self.assertEqual(piped.stdout, expected)

    def guide(self, source, name, *args):
        if source:
            (WORK / f"{name}.vel").write_text(source)
            subprocess.run([ROOT / "vela", "build", WORK / f"{name}.vel", "-o", WORK / name], cwd=ROOT,
                           capture_output=True, check=True)
        return subprocess.run([WORK / name, *args], cwd=WORK, capture_output=True, text=True, check=True).stdout


if __name__ == "__main__":
    unittest.main()
