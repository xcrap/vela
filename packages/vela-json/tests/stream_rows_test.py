"""Compare json.streamRows with a reader in Python, call by call.

Every call has one right answer: the result, the offset in state[0], the number
of rows and the rows themselves. The reader below works them all out on its
own, for any batch size. The same program is built with the kernels and from a
copy of the tree without them.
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
WORD = (1 << 64) - 1
NAMES = ["id", "status", "n\u00e9", "note", "a longer key name", "x", "", "t", "ninth"]
FULL, WHOLE, WRONG = 2, 1, 0
PROGRAM = r"""
import json
import fs
import scan

fn field(s: string, at: u64) -> u64 {
    n = 0
    for i in at..at + 10 { n = n * 10 + s[i] - '0' }
    return n
}

// One line for a batch size, with four numbers for each call.
fn trace(doc: string, start: u64, count: u64, width: u64, names: stringVector, size: u64) -> string {
    fields = dict()
    for i in 0..width { fields[names[i]] = 0 }
    // Old words in the buffer must not matter.
    out = array(size)
    for i in 0..size { out[i] = ~i }
    state = array(4)
    state[0] = start
    parts = stringVector()
    result = 2
    while result == 2 {
        result = json.streamRows(doc, mut state, count, mut fields, mut out)
        if state[1] > size / width { fail("more rows than room") }
        sum = 0
        for i in 0..state[1] * width { sum = (sum ^ out[i]) * 1099511628211 }
        push(mut parts, text(result))
        push(mut parts, text(state[0]))
        push(mut parts, text(state[1]))
        push(mut parts, text(sum))
        for i in 0..width { if fields[names[i]] != 0 { fail("fields not reset") } }
    }
    end = state[0]
    if json.streamRows(doc, mut state, count, mut fields, mut out) != 0 || state[0] != end || state[1] != 0 {
        fail("a finished state went on")
    }
    return joinText(parts, " ")
}

// Rows, and the sums of two columns, of a document of any size.
fn total(doc: string, names: stringVector, size: u64) {
    fields = dict()
    fields[names[0]] = 0
    fields[names[1]] = 0
    out = array(size)
    state = array(4)
    rows = 0
    first = 0
    second = 0
    result = 2
    while result == 2 {
        result = json.streamRows(doc, mut state, 2, mut fields, mut out)
        rows = rows + state[1]
        for i in 0..state[1] {
            first = first + out[2 * i]
            second = second + out[2 * i + 1]
        }
    }
    print(text(result) + " " + text(state[0]) + " " + text(rows) + " " + text(first) + " " + text(second))
}

fn main() {
    // A single document and the combined cut cases can both exceed
    // the Linux whole-file limit. Keep the entire fixture and validate
    // its text before giving the parser the same input on every host.
    path = arg(2)
    data = heap(fs.size(path)?)
    count = fs.open(path, mut data, fn[](file, size, mut buffer) {
        return fs.readAt(file, 0, mut buffer)
    })?
    if count != data.len { fail("short fixture read") }
    s = scan.asText(data)?
    names = stringVector()
    for j in 3..12 { push(mut names, arg(j)) }
    if arg(1) == "total" {
        total(s, names, 4096)
        return
    }
    lines = stringVector()
    i = 0
    while i < s.len {
        size = field(s, i + 60)
        doc = slice(s, i + 70, i + 70 + size)?
        width = field(s, i + 20)
        for rows in field(s, i + 30)..field(s, i + 40) + 1 {
            push(mut lines, trace(doc, field(s, i), field(s, i + 10), width, names, rows * width + field(s, i + 50)))
        }
        i = i + 70 + size
    }
    print(joinText(lines, "\n"))
}
"""


def reject(name):
    raise ValueError(name)


DECODER = json.JSONDecoder(parse_int=str, parse_float=str, parse_constant=reject)


def space(s, i):
    while i < len(s) and s[i] in " \t\n\r":
        i += 1
    return i


def unsupported(s):
    """Vela refuses an escape for a zero byte or for half a pair."""
    try:
        s.encode()
    except UnicodeEncodeError:
        return True
    return "\0" in s


def member(s, i):
    """Read a key and its value. Return the key, where the value starts and ends."""
    if s[i:i + 1] != '"':
        raise ValueError("no key")
    key, i = json.decoder.scanstring(s, i + 1)
    i = space(s, i)
    if s[i:i + 1] != ":":
        raise ValueError("no colon")
    at = space(s, i + 1)
    _, end = DECODER.raw_decode(s, at)
    return key, at, end


def strings_ok(s, i, end):
    """Look at each string of a value that raw_decode accepted."""
    while i < end:
        if s[i] != '"':
            i += 1
            continue
        found, i = json.decoder.scanstring(s, i + 1)
        if unsupported(found):
            return False
    return True


def record(s, i, count, names):
    """Return the end of the record at i and its row, or None for a row that lacks a required integer."""
    row = [0] * len(names)
    good = [False] * count + [True] * (len(names) - count)
    start = i
    i = space(s, i + 1)
    if s[i:i + 1] == "}":
        return i + 1, row if all(good) else None
    while True:
        key, at, end = member(s, i)
        if key in names:
            c = names.index(key)
            row[c] = at
            if c < count:
                number = s[at:end]
                good[c] = number.isascii() and number.isdigit() and int(number) <= WORD
                row[c] = int(number) if good[c] else 0
        i = space(s, end)
        c = s[i:i + 1]
        if c == "}":
            break
        if c != ",":
            raise ValueError("no separator")
        i = space(s, i + 1)
    if not strings_ok(s, start, i):
        raise ValueError("text")
    return i + 1, row if all(good) else None


class Reading:
    """The records of a document up to the first fault, each byte a character."""

    def __init__(self, doc, start, count, width):
        s = doc.decode("latin-1")
        names = [n.encode().decode("latin-1") for n in NAMES[:width]]
        self.width, self.rows, self.places = width, [], []
        self.room = True
        i = space(s, start)
        self.result, self.at = WRONG, i
        if s[i:i + 1] != "[":
            return
        i = space(s, i + 1)
        if s[i:i + 1] != "]":
            while True:
                self.at = i
                if s[i:i + 1] != "{":
                    return
                try:
                    end, row = record(s, i, count, names)
                except (ValueError, IndexError):
                    end, row = 0, None
                if row is None:
                    self.places.append(i)
                    return
                self.places.append(i)
                self.rows.append(row)
                self.at = i = space(s, end)
                if s[i:i + 1] == "]":
                    break
                if s[i:i + 1] != ",":
                    return
                i = space(s, i + 1)
        self.at = i + 1
        if start == 0:
            self.at = space(s, i + 1)
            if self.at != len(s):
                return
        self.result = WHOLE

    def trace(self, batch):
        """Return what each call has to answer with room for that many rows."""
        parts, done = [], 0
        # A batch is full in front of another brace, even if that record is wrong.
        while done + batch < len(self.places):
            parts += [FULL, self.places[done + batch], batch, digest(self.rows[done:done + batch])]
            done += batch
        rows = self.rows[done:] if self.result else []
        return " ".join(map(str, parts + [self.result, self.at, len(rows), digest(rows)]))


def digest(rows):
    total = 0
    for row in rows:
        for word in row:
            total = ((total ^ word) * 1099511628211) & WORD
    return total


class StreamRows(NativeCase):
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
                if (".Njson_record_member" in symbols) != (name == "kernels"):
                    raise AssertionError("unexpected kernels in the " + name + " build")
            cls.exes[name] = exe

    def compare(self, cases):
        """Check cases of (document, start, count, width, first batch, last batch, spare words)."""
        found = {FULL: 0, WHOLE: 0, WRONG: 0}
        path = self.base / "cases"
        path.write_bytes(b"".join(b"".join(b"%010d" % n for n in (*case, len(doc))) + doc for doc, *case in cases))
        outputs = {name: self.run_cmd(exe, "trace", path, *NAMES).stdout.splitlines()
                   for name, exe in self.exes.items()}
        line = 0
        for doc, start, count, width, first, last, spare in cases:
            reading = Reading(doc, start, count, width)
            found[reading.result] += 1
            for batch in range(first, last + 1):
                want = reading.trace(batch)
                for name, lines in outputs.items():
                    if lines[line] != want:
                        self.fail(f"{name}, batches of {batch} and {spare} words, {count} of {width} fields, start {start}\n"
                                  f"got  {lines[line][:600]}\nwant {want[:600]}\n{doc[:3000]!r}")
                line += 1
        for name, lines in outputs.items():
            self.assertEqual(len(lines), line, name)
        return found

    def documents(self, seed, records):
        """Yield arrays whose layouts repeat, vary a little or vary always."""
        rng = random.Random(seed)
        gaps = rng.choice([[""], [""], [" "], ["", " "], ["", " ", "\n  ", "\r\n\t", " " * 40]])
        change = rng.choice([0, 0.03, 0.3, 1])
        nested = rng.choice([0, 0.2])
        width = rng.choice([1, 2, 2, 3, 9])
        count = rng.randrange(min(3, width) + 1)

        def gap():
            return rng.choice(gaps)

        def value():
            if rng.random() < nested:
                return rng.choice(['{"id":1,"status":[{}]}', "[]", '[[],"]",{"a":"}"}]', '"a \\"b\\" \\u00e9"', "-1.5e3", "123456789012345678901"])
            return rng.choice(["true", "null", str(rng.randrange(10 ** rng.randrange(1, 9))), '"%s"' % ("w" * rng.randrange(30)), '"\u00e9"'])

        def layout():
            keys = NAMES[:3] + [k for k in NAMES[3:] + ["other", "ID"] if rng.random() < 0.4]
            rng.shuffle(keys)
            return [(k, gap(), gap(), gap()) for k in keys]

        shape = layout()
        rows = []
        for _ in range(records):
            if rng.random() < change:
                shape = layout()
            rows.append("{" + ",".join(
                '%s"%s"%s:%s%s' % (a, k, b, c, str(rng.randrange(10 ** rng.randrange(1, 20))) if k in NAMES[:3] else value())
                for k, a, b, c in shape) + "}")
        return rows, [gap() + "," + gap() for _ in rows], count, width, rng

    def join(self, rows, separators):
        return "".join(r + s for r, s in zip(rows, separators[1:] + [""]))

    def test_every_batch_size(self):
        cases = []
        for seed in range(160):
            rows, separators, count, width, rng = self.documents(seed, (seed % 8) ** 3 // 2 + seed % 3)
            doc = "[" + self.join(rows, separators) + "]" + " " * rng.choice((0, 0, 1, 200))
            start = 0
            if seed % 4 == 1:
                head = '{"before":[1,{"id":2}],"rows":'
                doc, start = head + doc + rng.choice(["}", ' ,"after":[', ""]), len(head)
            cases.append((doc.encode(), start, count, width, 1, 70, seed % width))
            cases.append((doc.encode(), start, count, width, 1000, 1003, 0))
        found = self.compare(cases)
        self.assertGreater(found[WHOLE], 300)

    def test_layouts_that_change_at_a_border(self):
        shapes = ['{"id":%d,"status":%d}', '{"status":%d,"id":%d}', '{ "id" : %d , "x" : {"id":1}, "status" : %d }',
                  '{"id":%d,"note":"a\\"b","status":%d,"n\u00e9":7}', '{"\\u0069d":%d,"status":%d}']
        cases = []
        for batch in (1, 2, 3, 4, 5, 8, 16, 17, 18, 31, 32, 33, 40, 64):
            for shift in (-1, 0, 1):
                rows = [shapes[max(0, i - shift) // batch % len(shapes)] % (i, i * i) for i in range(5 * batch + 3)]
                doc = ("[" + ",".join(rows) + "]" + " " * 300).encode()
                cases += [(doc, 0, 2, 2, batch, batch, 0), (doc, 0, 0, 4, batch, batch, 3)]
        self.assertEqual(self.compare(cases)[WHOLE], len(cases))

    def test_wrong_records_at_a_border(self):
        # No plan can hold the long key, and the rest of one must not be used.
        good = ['{"id":%d,"status":5%02d,"x":"text"}', '{"x":[1,{"a":null}], "status":%d, "id":%d}',
                '{"id":%d,"a key of more than twenty-four bytes":0,"status":%d}']
        bad = ['{"id":1}', '{"status":1}', "{}", '{"id":1,"status":-1}', '{"id":1,"status":1.0}', '{"id":1,"status":"1"}',
               '{"id":1,"status":18446744073709551616}', '{"id":01,"status":1}', '{"id":1,"status":1,}', '{"id":1,"status":1,"x":"\\q"}',
               '{"id":1,"status":1,"x":"\\ud800"}', '{"id":1,"status":1,"x":"\\u0000"}', '{"id":1 "status":1}', '{"id" 1,"status":1}',
               '{"id":1,"status":1]', '{"id":1,"id":null,"status":1}', "{", "", "null", "[]", "1", "]", '{"id":1,"status":1}}',
               '{"id":1,"status":1}]', '{"id":1,"status":1} 2', '{"id":1,"status":1,"x":"a\tb"}']
        fine = ['{"id":null,"id":1,"status":1}', '{"id":18446744073709551615,"status":0}', '{"id":1,"\\u0073tatus":2,"id":3}']
        cases = []
        for form in good:
            for batch in (1, 2, 7, 16, 40):
                for place in (batch - 1, batch, batch + 1, 2 * batch - 1, 2 * batch, 2 * batch + 1):
                    for text in bad + fine:
                        rows = [form % (i, i % 100) for i in range(2 * batch + 5)]
                        rows[place] = text
                        doc = ("[" + ",".join(rows) + "]" + " " * (200 * (place % 2))).encode()
                        cases.append((doc, 0, 2, 2, batch, batch, 0))
        found = self.compare(cases)
        self.assertEqual(found[WHOLE], len(good) * 5 * 6 * len(fine))

    def test_every_cut(self):
        cases = []
        for form in ('{"id":%d,"status":%d}', '{"status": %d, "n": [{"id": 1}, "a\\"b"], "id": %d}'):
            for batch in (1, 3, 8):
                doc = (" [" + ",\n ".join(form % (i, 7 * i) for i in range(3 * batch)) + " ] ").encode()
                cases += [(doc[:n], 0, 2, 2, batch, batch, 0) for n in range(len(doc) + 1)]
                # The same with a tail that the kernels need to look ahead.
                cases += [(doc[:n] + b" " * 200, 0, 2, 2, batch, batch, 0) for n in range(len(doc) + 1)]
                for byte in b'\x02",:{}[]0e\\':
                    cases += [(doc[:n] + bytes((byte,)) + doc[n + 1:] + b" " * 200, 0, 2, 2, batch, batch, 0) for n in range(len(doc))]
        found = self.compare(cases)
        self.assertGreater(found[WHOLE], 40)
        self.assertGreater(found[WRONG], 4000)

    def test_random_damage(self):
        cases = []
        for seed in range(1000, 1400):
            rows, separators, count, width, rng = self.documents(seed, rng_size := 2 + seed % 60)
            doc = ("[" + self.join(rows, separators) + "]" + " " * rng.choice((0, 200))).encode()
            for _ in range(6):
                at = rng.randrange(len(doc))
                changed = doc[:at] + rng.choice([b'"', b",", b":", b"{", b"}", b"[", b"]", b"0", b"-", b"\\", b" ", b""]) + doc[at + rng.randrange(2):]
                try:
                    changed.decode()
                except UnicodeDecodeError:
                    continue
                first = rng.randrange(1, rng_size + 2)
                cases.append((changed, 0, count, width, first, first + 2, rng.randrange(width)))
        found = self.compare(cases)
        self.assertGreater(found[WHOLE], 100)
        self.assertGreater(found[WRONG], 1000)

    def test_example_of_the_guide(self):
        guide = (ROOT / "packages/vela-json/README.md").read_text()
        program = self.build(guide.split("## Read an array of records in batches")[1].split("```vela\n")[1].split("```")[0])
        rows = ['{"id":%d,"status":%d}' % (i, 500 if i % 7 == 0 else 200) for i in range(10000)]
        path = self.base / "records.json"
        path.write_text("[" + ",".join(rows) + "]")
        self.assertEqual(self.run_cmd(program, path).stdout.split(), [str(i) for i in range(0, 10000, 7)])
        rows[9999] = '{"id":9999}'
        path.write_text("[" + ",".join(rows) + "]")
        p = self.run_cmd(program, path, status=1)
        self.assertEqual(p.stdout, "")
        self.assertIn(f"near byte {path.stat().st_size - len(rows[9999]) - 1}", p.stderr)

    def test_arguments(self):
        doc = b'[{"id":1,"status":2}]'
        # No room for a row, too many required fields, and a start behind the end.
        for case in ((0, 1, 2, 0, 0, 1), (0, 3, 2, 1, 1, 0), (len(doc) + 1, 1, 2, 1, 1, 0)):
            path = self.base / "cases"
            path.write_bytes(b"".join(b"%010d" % n for n in (*case, len(doc))) + doc)
            for exe in self.exes.values():
                self.assertEqual(self.run_cmd(exe, "trace", path, *NAMES).stdout, "0 %d 0 0\n" % case[0])

    def test_a_document_above_80_megabytes(self):
        """The results would need more than the 2^23 words that an array can have."""
        rows = ['{"id":%d,"status":%d}' % (i, i % 600) for i in range(1, 40001)]
        block = (",".join(rows) + ",").encode()
        times = 80_000_000 // len(block) + 1
        path = self.base / "large.json"
        with path.open("wb") as f:
            f.write(b"[")
            for _ in range(times):
                f.write(block)
            f.write(b'{"id":18446744073709551615,"status":9}]')
        size = path.stat().st_size
        self.assertGreater(size, 80_000_000)
        n = times * len(rows) + 1
        ids = (times * sum(range(1, 40001)) + WORD) & WORD
        states = times * sum(i % 600 for i in range(1, 40001)) + 9
        for name, exe in self.exes.items():
            self.assertEqual(self.run_cmd(exe, "total", path, *NAMES).stdout, f"1 {size} {n} {ids} {states}\n", name)
        path.unlink()


if __name__ == "__main__":
    unittest.main()
