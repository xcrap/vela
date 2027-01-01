"""Compare projected rows with Python, with the kernels and without them.

The same program is built twice. The second build comes from a copy of the
tree without packages/vela-json/src/arm64, so it runs the portable bodies.
"""
import json
import os
from pathlib import Path
import platform
import random
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from native_case import NativeCase

KERNELS = platform.system() == "Darwin" and platform.machine() == "arm64"
LIMIT = 1 << 64
# The requested fields. Up to eight are compared in place, more are hashed.
NAMES = ["id", "status", "n\u00e9", "x", "note", "t", "", "a longer key name", "missing"]
# Names that the kernel for changing layouts looks up, up to 32 bytes, and
# close relatives of them. The first and last eight bytes may be the same.
LONG = ["id", "status", "n\u00e9", "request_time_total", "created_at", "sixteen bytes ok", "first_id/with_a_long_end", "a field name of thirty-two bytes"]
NEAR = ["Id", "statu", "status_", "n\u00e8", "request_TIME_total", "created_by", "sixteen bytes OK", "first_id/WITH_a_long_end",
        "a field name of THIRTY-two bytes", "ok", "message", "", "a key that nobody asked for, over thirty-two bytes long"]
# Each input is a mode, the number of integer columns, the number of fields
# and the document.
PROGRAM = r"""
import json
import scan

fn run(doc: string, wrapped: bool, count: u64, width: u64, names: stringVector) -> string {
    fields = dict()
    for i in 0..width { fields[names[i]] = 0 }
    out = array(width * (doc.len / 2 + 2))
    rows = 0
    if wrapped { rows = json.portableNumericRows(doc, "rows", count, mut fields, mut out) }
    else { rows = json.portableNumericArray(doc, count, mut fields, mut out) }
    used = 0
    if rows != 0 { used = width * (rows - 1) }
    parts = stringVector()
    push(mut parts, text(rows))
    for i in 0..used { push(mut parts, text(out[i])) }
    // Nothing may remain after the last row, or after a failure.
    for i in used..out.len { if out[i] != 0 { fail("scratch value left in the output") } }
    for i in 0..width { if fields[names[i]] != 0 { fail("projection not reset") } }
    return joinText(parts, " ")
}

fn main() {
    s = readFile(arg(1))?
    data = scan.asBytes(s)?
    lines = stringVector()
    names = stringVector()
    for j in 3..12 { push(mut names, arg(j)) }
    i = 0
    while i < s.len {
        end = scan.find(data, i, "\u0001")
        doc = slice(s, i + 3, end)?
        push(mut lines, run(doc, s[i] == 'w', s[i + 1] - '0', s[i + 2] - '0', names))
        i = end + 1
    }
    print(joinText(lines, "\n"))
}
""".replace('"\\u0001"', 'arg(2)')


def reject(name):
    raise ValueError(name)


class Number(str):
    """The spelling of a number, which decides whether it is a counter."""


def check_text(value):
    """Vela rejects text with a NUL or a lone surrogate."""
    if isinstance(value, Number):
        return
    if isinstance(value, str):
        if "\0" in value or any(0xd800 <= ord(c) < 0xe000 for c in value):
            raise ValueError("unsupported text")
    elif isinstance(value, list):
        for item in value:
            check_text(item[0] if isinstance(item, tuple) else item)
            if isinstance(item, tuple):
                check_text(item[1])


class Objects(list):
    pass


def oracle(doc, wrapped, count, width, names):
    """Return each row, with whether the key exists for an offset column."""
    try:
        value = json.loads(doc, object_pairs_hook=Objects, parse_int=Number, parse_float=Number,
                           parse_constant=reject)
        check_text(value)
    except (ValueError, RecursionError):
        return None
    if wrapped:
        if not isinstance(value, Objects):
            return None
        found = [v for k, v in value if k == "rows"]
        if not found:
            return None
        value = found[-1]
    if not isinstance(value, list) or isinstance(value, Objects) or not all(isinstance(r, Objects) for r in value):
        return None
    rows = []
    for record in value:
        last = dict(record)
        row = []
        for i, name in enumerate(names[:width]):
            item = last.get(name)
            if i < count:
                if not isinstance(item, Number) or not item.isdigit() or int(item) >= LIMIT:
                    return None
                row.append(int(item))
            else:
                row.append(name in last)
        rows.append(row)
    return rows


class Rows(NativeCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        base = Path(work.name)
        source = base / "rows.vel"
        source.write_text(PROGRAM)
        roots = {"portable": ROOT}
        if KERNELS:
            # The driver follows links to find its root, so copy its files.
            twin = base / "twin"
            (twin / "packages").mkdir(parents=True)
            shutil.copy2(ROOT / "vela", twin)
            for name, skip in (("tools", "__pycache__"), ("packages/vela", "tests"), ("packages/vela-json", "arm64")):
                shutil.copytree(ROOT / name, twin / name, ignore=shutil.ignore_patterns(skip))
            roots = {"kernels": ROOT, "portable": twin}
        cls.exes = {}
        for name, root in roots.items():
            exe = base / name
            subprocess.run([root / "vela", "build", source, "-o", exe], cwd=base, check=True, capture_output=True,
                           env=dict(os.environ, VELA_DRIVER="self-hosted"))
            if KERNELS:
                symbols = subprocess.check_output(["/usr/bin/nm", exe], text=True)
                if (".Njson_row_member" in symbols) != (name == "kernels"):
                    raise AssertionError("unexpected kernels in the " + name + " build")
            cls.exes[name] = exe

    def compare(self, cases, names=NAMES):
        path = self.base / "cases"
        path.write_bytes(b"".join(f"{'w' if w else 'a'}{count}{width}".encode() + doc + b"\x01"
                                   for doc, w, count, width in cases))
        outputs = {name: self.run_cmd(exe, path, "\x01", *names).stdout.splitlines() for name, exe in self.exes.items()}
        accepted = 0
        for name, lines in outputs.items():
            self.assertEqual(len(lines), len(cases), name)
        for i, (doc, wrapped, count, width) in enumerate(cases):
            want = oracle(doc.decode(), wrapped, count, width, names)
            for name, lines in outputs.items():
                got = list(map(int, lines[i].split()))
                if want is None:
                    self.assertEqual(got, [0], (name, count, doc))
                    continue
                self.assertEqual(got[0], len(want) + 1, (name, count, doc))
                for r, row in enumerate(want):
                    for c, item in enumerate(row):
                        value = got[1 + width * r + c]
                        if c < count:
                            self.assertEqual(value, item, (name, count, doc))
                        else:
                            # An offset points at a value after a colon.
                            self.assertEqual(value != 0, item, (name, count, doc))
                            if item:
                                self.assertEqual(doc[:value].rstrip(b" \t\r\n")[-1:], b":", (name, doc))
            self.assertEqual(len({lines[i] for lines in outputs.values()}), 1, doc)
            accepted += want is not None
        return accepted

    def test_rows_against_python(self):
        cases = []
        # Integer limits in the plan's path and in the ordinary parser.
        numbers = ["0", "1", "9", "10", "9007199254740991", "9007199254740992", "9007199254740993",
                   "9223372036854775807", "9223372036854775808", "18446744073709551615", "18446744073709551616",
                   "99999999999999999999", "100000000000000000000", "1" * 18, "9" * 18, "1" * 19, "9" * 19,
                   "1" + "0" * 19, "00", "01", "-0", "-1", "1.0", "1e0", "1E5", "0.0", "0e0", "1.", "1e", "", "+1", "-"]
        numbers += ["7" * n for n in range(1, 41)]
        for number in numbers:
            for place in (0, 1, 3):
                for name in ("id", "x", "n\u00e9"):
                    rows = ['{"id":5,"status":200,"%s":%s}' % (name, number if r == place else "6") for r in range(5)]
                    for count in range(4):
                        cases.append((("[" + ",".join(rows) + "]" + " " * 200).encode(), False, count, 3))
        # A byte of every value after an integer.
        for byte in range(1, 256):
            tail = bytes((byte,))
            try:
                tail.decode()
            except UnicodeDecodeError:
                continue
            if byte != 1:
                for digits in (b"7", b"12345678", b"1234567890123456"):
                    row = b'{"id":1,"status":%s}'
                    cases.append((b"[" + b",".join([row % b"3", row % (digits + tail), row % b"4"]) + b"]" + b" " * 200, False, 2, 3))
        accepted = self.compare(cases)
        self.assertGreater(accepted, 400)

    def test_changing_layouts_against_python(self):
        rng = random.Random(20270101)
        keys = ["id", "status", "n\u00e9", "x", "note", "a longer key name", "\\u0069d", "t", ""]

        def value():
            kind = rng.randrange(10)
            if kind < 4:
                return str(rng.randrange(10 ** rng.randrange(1, 21)))
            return ('"%s"' % rng.choice(["", "a", "\\n", "\u00e9" * 20, "x" * rng.randrange(70), "\\ud83c\\udf0a", 'q\\"}', ", \\u0000"]
                                        if rng.randrange(30) == 0 else ["", "a", "word", "\u00e9", "x" * rng.randrange(40), "a,b", "{}", '\\"']),
                    "true", "false", "null", "-1.5", "[1,{}]")[kind - 4]

        def record(layout, gap, colon):
            return "{" + gap + ("," + gap).join('"%s"%s%s' % (k, colon, v()) for k, v in layout) + "}"

        cases = []
        for _ in range(4000):
            rows = []
            for _ in range(rng.randrange(1, 5)):
                chosen = rng.sample(keys, rng.randrange(1, 7))
                if rng.randrange(4):
                    chosen = ["id", "status"] + [k for k in chosen if k not in ("id", "status", "\\u0069d")]
                    rng.shuffle(chosen)
                if rng.randrange(8) == 0:
                    chosen.append(rng.choice(chosen))
                layout = [(k, (lambda: str(rng.randrange(10 ** rng.randrange(1, 12)))) if k in ("id", "status", "n\u00e9") else value)
                          for k in chosen]
                gap, colon = rng.choice([("", ":"), ("", ":"), (" ", ": "), ("\n    ", ": "), ("\r\n\t", " :")])
                for _ in range(rng.randrange(1, 30)):
                    changed = layout if rng.randrange(12) else rng.sample(layout, rng.randrange(1, len(layout) + 1))
                    rows.append(record(changed, gap, colon))
            between = rng.choice([",", ",", ",\n", " , "])
            doc = "[" + between.join(rows) + "]"
            wrapped = rng.randrange(3) == 0
            if wrapped:
                doc = '{"rows":' + rng.choice(['', '[],"rows":', '[{"id":"x"}],"rows":', '7,"other":[1],"rows":']) + doc + "}"
            doc = doc.encode()
            if rng.randrange(6) == 0:
                at = rng.randrange(len(doc))
                doc = doc[:at] + bytes((rng.choice(b'",:{}[]0-.eE\\ x'),)) + doc[at + rng.randrange(2):]
                try:
                    doc.decode()
                except UnicodeDecodeError:
                    continue
            cases.append((doc, wrapped, rng.randrange(4), rng.choice((3, 3, 8, 9))))
        accepted = self.compare(cases)
        self.assertGreater(accepted, 800)

    def test_every_record_its_own_layout_against_python(self):
        """Each document comes from its own seed, so no layout is special."""
        strays = ["0", " 1 ", "\\n", " \\n", '"x"', ' "" ', "true", "[", "]", "{", "}", "[]", "{}", ",", ":", "-", "\\u0041", ":1"]
        cases = []
        accepted = 0
        for seed in range(900):
            rng = random.Random(seed)
            gaps = rng.choice([[""], [""], ["", " "], ["", " ", "\n  ", "\r\n\t", " " * 40]])
            weights = rng.choice([(1, 0, 0), (6, 1, 0), (3, 2, 2)])
            width = rng.choice((1, 2, 3, 8))
            count = rng.randrange(min(width, 4) + 1)
            missing = rng.choice((0, 0.1, 0.5))

            def gap():
                return rng.choice(gaps)

            def value(depth=0):
                kind = rng.choices((0, 1, 2), weights)[0]
                if kind == 0:
                    return rng.choice([str(rng.randrange(10 ** rng.randrange(1, 8))), '"%s"' % ("w" * rng.randrange(40)), "true", "false", "null"])
                if kind == 1 or depth > 4:
                    return rng.choice(["-1.5e3", "0", "-0", "37.77493", "1E+2", "123456789012.25", str(rng.randrange(10 ** rng.randrange(8, 24))),
                                       '"say \\"hi\\" \\n"', '"  \\t"', '"\\u00e9\\ud83c\\udf0a"', '"\\\\"', '"{\\"id\\":1,"', '"\u00e9,:]"'])
                items = range(rng.randrange(4))
                if rng.randrange(2):
                    return "[" + gap() + ("," + gap()).join(value(depth + 1) + gap() for _ in items) + "]"
                return "{" + gap() + ("," + gap()).join('"%s"%s:%s%s%s' % (rng.choice(LONG + NEAR), gap(), gap(), value(depth + 1), gap()) for _ in items) + "}"

            rows = []
            for _ in range(rng.choice((2, 5, 40, 300))):
                members = [(k, str(rng.randrange(10 ** rng.randrange(1, rng.choice((7, 20)))))) for k in LONG[:count]]
                members += [(k, value()) for k in LONG[count:] + NEAR if rng.random() > missing and rng.randrange(2)]
                if rng.randrange(20) == 0 and members:
                    members.append((rng.choice(members)[0], "7"))
                rng.shuffle(members)
                rows.append("{" + gap() + ("," + gap()).join('"%s"%s:%s%s%s' % (k, gap(), gap(), v, gap()) for k, v in members) + "}")
            doc = "[" + gap() + (gap() + "," + gap()).join(rows) + gap() + "]" + " " * rng.choice((0, 0, 1, 63, 200))
            wrapped = rng.randrange(3) == 0
            if wrapped:
                doc = '{"rows":' + doc + "}"
            versions = [doc]
            for _ in range(5):
                at = rng.randrange(len(doc))
                while at < len(doc) and doc[at] not in ",:{}[]":
                    at += 1
                at += rng.randrange(2)
                versions.append(doc[:at] + rng.choice(strays) + doc[at + (rng.randrange(4) == 0):])
            cases += [(version.encode(), wrapped, count, width) for version in versions]
            if sum(len(case[0]) for case in cases) > 4 << 20:
                accepted += self.compare(cases, LONG + ["missing"])
                cases = []
        accepted += self.compare(cases, LONG + ["missing"])
        self.assertGreater(accepted, 800)


if __name__ == "__main__":
    unittest.main()
