"""Compare the vector UTF-8 routines with Python, a C model and the scalar code."""
import codecs
import os
from pathlib import Path
import platform
import random
import re
import subprocess
import tempfile
import unittest

import assembly
import utf8_probe

EDGES = bytes.fromhex("00 01 7f 80 8f 90 9f a0 bf c0 c1 c2 df e0 e1 ec ed ee ef f0 f1 f3 f4 f5 f8 ff")
APP = """import scan

fn verdict(r: Result) -> string {
    if r.ok { return "ok " + text(r.value.len) }
    return r.error
}

fn yes(ok: bool) -> string {
    if ok { return "true" }
    return "false"
}

fn borrowed(inner: u8[]) {
    print(verdict(scan.asText(inner)))
    print(yes(scan.utf8(inner, 0, inner.len)))
    print(verdict(scan.asText(view(inner, 0, inner.len / 2))))
}

fn main() {
    if arg(1) == "arg" {
        print(arg(2))
        return
    }
    data = readBlob(arg(1))?
    whole = readFile(arg(1))
    print(verdict(whole))
    print(verdict(scan.asText(data)))
    print(yes(scan.utf8(data, 0, data.len)))
    copy = thaw(data)
    print(verdict(scan.asText(copy)))
    // Borrowed ranges, relative to the data and to another view.
    for i in 2..6 {
        start = unsigned(arg(i))
        borrowed(view(data, start, data.len - start))
        print(yes(scan.utf8(data, start, data.len)))
        print(yes(scan.utf8(copy, 0, data.len - start)))
    }
    print(yes(scan.utf8(data, 0, data.len + 1)))
    if whole.ok {
        for i in 2..6 {
            r = slice(whole.value, unsigned(arg(i)), whole.value.len)
            if r.ok && !scan.utf8(scan.asBytes(r.value)?, 0, r.value.len) { fail("slice") }
            print(verdict(r))
        }
        if whole.value != scan.asText(copy)? { fail("different copies") }
    }
}

fn unsigned(s: string) -> u64 {
    n = 0
    for b in s { n = n * 10 + (b - '0') }
    return n
}
"""


def valid(data):
    try:
        data.decode("utf-8", "strict")
        return True
    except UnicodeDecodeError:
        return False


def incomplete(data):
    """Whether more bytes could turn this into valid text."""
    try:
        return codecs.utf_8_decode(data, "strict", False)[1] < len(data)
    except UnicodeDecodeError:
        return False


def verdicts():
    """Decode every sequence up to three bytes, and four at the boundaries.
    Then every sequence of four whose first two bytes can start a character."""
    two, three, four = 1 << 8, (1 << 8) + (1 << 16), (1 << 8) + (1 << 16) + (1 << 24)
    whole = four + 8192 * len(EDGES) ** 2
    pairs = [bytes((a, b)) for a in range(0xf0, 256) for b in range(256) if incomplete(bytes((a, b)))]
    if len(pairs) != 256:
        raise ValueError("unexpected starts of four bytes")
    bits = bytearray((whole + (len(pairs) << 16) + 7) // 8)
    for i, pair in enumerate(pairs):
        for rest in range(1 << 16):
            if valid(pair + rest.to_bytes(2, "big")):
                at = whole + (i << 16 | rest)
                bits[at >> 3] |= 1 << (at & 7)

    def possible(data):
        # An invalid prefix makes the decoder fail before it sees the rest.
        try:
            codecs.utf_8_decode(data, "strict", False)
            return True
        except UnicodeDecodeError:
            return False

    def store(index, data):
        if valid(data):
            bits[index >> 3] |= 1 << (index & 7)

    for a in range(256):
        store(a, bytes((a,)))
        if not possible(bytes((a,))):
            continue
        for b in range(256):
            pair, at = bytes((a, b)), a << 8 | b
            store(two + at, pair)
            if not possible(pair):
                continue
            for c in range(256):
                store(three + (at << 8 | c), pair + bytes((c,)))
            if a < 0xe0:
                continue
            for i, c in enumerate(EDGES):
                triple = pair + bytes((c,))
                if possible(triple):
                    for j, d in enumerate(EDGES):
                        store(four + ((at - 0xe000) * len(EDGES) + i) * len(EDGES) + j, triple + bytes((d,)))
    return bits


def corpus():
    rng = random.Random(20261230)
    for _ in range(12000):
        words = rng.choice(("abc de", "não é aí", "京都市 ", "🚢👍🏽", "aé京🚢\0", "a" * 40 + "é"))
        data = bytearray("".join(rng.choices(words, k=rng.randrange(rng.choice((40, 700))))).encode())
        for _ in range(rng.randrange(3)):
            if data:
                at = rng.randrange(len(data))
                change = rng.randrange(3)
                if change == 0:
                    data[at] = rng.randrange(256)
                elif change == 1:
                    del data[at]
                else:
                    data[at:at] = bytes((rng.choice(EDGES),))
        yield bytes(data)


@unittest.skipUnless(platform.system() == "Darwin" and platform.machine() == "arm64",
                     "requires native Apple Silicon")
class Utf8(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(temp.cleanup)
        cls.work = Path(temp.name)

    def test_routines(self):
        probe = utf8_probe.program(self.work, "utf8_probe.c")
        table, records = self.work / "verdicts", self.work / "corpus"
        table.write_bytes(verdicts())
        records.write_bytes(b"".join(len(data).to_bytes(2, "little") + bytes((valid(data),)) + data
                                     for data in corpus()))
        run = subprocess.run([probe, table, records], capture_output=True, text=True, timeout=1200)
        print(run.stdout, end="", flush=True)
        self.assertEqual(run.returncode, 0, run.stderr[-6000:])
        used = {}
        for line in run.stdout.splitlines():
            if line.startswith("registers "):
                _, name, general, vector = line.split()
                used[name] = (int(general, 16), int(vector, 16))
        # A caller of either scalar routine may keep using every register
        # that the routine leaves alone. The new code must leave it alone too.
        for name in ("text", "as_text"):
            self.assertEqual(used["new_" + name][0] & ~used["old_" + name][0], 0, name)
        # packages/vela-json/src/arm64/stream.s keeps values in the others.
        self.assertEqual(used["new_scan"][0] & ~sum(1 << r for r in range(9, 15)), 0)
        saved = sum(1 << r for r in range(19, 30))
        for name in ("new_text", "new_as_text", "new_scan", "new_core"):
            self.assertEqual(used[name][0] & saved, 0, name)
            # Exactly v0 to v6 and v16 to v24. Fewer would mean that a route
            # fell back to its scalar loop. C callers own v8 to v15.
            self.assertEqual(used[name][1], 0x01ff007f, name)

    def test_source(self):
        code = "\n".join(line.split("//")[0] for line in assembly.UTF8.read_text().splitlines())
        # Darwin reserves x18 and can clear it at any time.
        self.assertIsNone(re.search(r"\b[xw]18\b", code))
        self.assertIsNone(re.search(r"\b[vqdshb](8|9|1[0-5])\b", code))
        # Only hosted programs use the vector code. A changed runtime must
        # stop the build instead of silently losing or misplacing the entry.
        self.assertNotIn(".Uvalidate", "\n".join(assembly.runtime("compiler")))
        self.assertNotIn(".Uvalidate", "\n".join(assembly.runtime("linker")))
        for edits, name in ((assembly.KERNEL_UTF8, "kernel.s"), (assembly.VALUES_UTF8, "values.s")):
            source = (assembly.CORE / name).read_text()
            assembly.replace(source, edits)
            for before, _ in edits:
                for line in before.splitlines():
                    with self.assertRaises(ValueError):
                        assembly.replace(source.replace(line, line + " "), edits)

    def test_program(self):
        source, app = self.work / "app.vel", self.work / "app"
        source.write_text(APP)
        env = dict(os.environ, VELA_DRIVER="self-hosted")
        subprocess.run([utf8_probe.ROOT / "vela", "build", source, "-o", app],
                       cwd=utf8_probe.ROOT, env=env, check=True, timeout=120)
        names = subprocess.check_output(["/usr/bin/nm", app], text=True)
        for name in (".Uvalidate", ".Utext", ".Uas_text", ".Uscan", ".Uscan_body"):
            self.assertRegex(names, r" t " + re.escape(name) + r"\n")

        path = self.work / "input"
        rng = random.Random(41)
        inputs = [b"x" * 19, "é".encode() * 40, "京都".encode() * 60, "🚢".encode() * 200, b"y" * 5000,
                  b"z" * 300 + b"\xe4\xba", b"\xc3" * 100, b"w" * 200 + b"\0" + b"w" * 90,
                  b"v" * 63 + "é".encode() + b"v" * 200, b"\x80" + b"u" * 100, b"t" * 100 + b"\xed\xa0\x80"]
        inputs += [data for data in corpus() if len(data) > 60][:240]
        # Just past the point where the arena uses a separate mapping, and
        # the largest file that readFile takes, whole and spoiled at the end.
        inputs += ["maré 京🚢 ".encode() * 90000]
        big = "Não há ação sem reação. 京都 🚢 ".encode()
        limit = 16 * 1024 * 1024
        big = big * (limit // len(big))
        big += b"." * (limit - len(big))
        inputs += [big, big[:-1] + b"\xc3", big[:-1] + b"\0", b"." * (limit - 2) + "é".encode()]
        message = "expected NUL-free UTF-8 text"

        def text(data):
            return f"ok {len(data)}" if valid(data) and 0 not in data else message

        def raw(data):
            return "true" if valid(data) else "false"

        for data in inputs:
            path.write_bytes(data)
            starts = [rng.randrange(min(len(data), 50)) for _ in range(4)]
            expected = [text(data), text(data), raw(data), text(data)]
            for start in starts:
                rest = data[start:]
                expected += [text(rest), raw(rest), text(rest[:len(rest) // 2]), raw(rest),
                             raw(data[:len(data) - start])]
            expected.append("false")
            if text(data) != message:
                for start in starts:
                    split = data[start] >> 6 == 2
                    expected.append("slice splits a UTF-8 character" if split else f"ok {len(data) - start}")
            run = subprocess.run([app, path, *map(str, starts)], capture_output=True, text=True, timeout=30)
            self.assertEqual((run.returncode, run.stdout.splitlines()), (0, expected), (data[:300], run.stderr))

        for data in inputs[:200]:
            if 0 in data:
                continue
            run = subprocess.run([app.as_posix().encode(), b"arg", data], capture_output=True, timeout=30)
            if valid(data):
                self.assertEqual((run.returncode, run.stdout), (0, data + b"\n"))
            else:
                self.assertEqual((run.returncode, run.stdout, run.stderr),
                                 (1, b"", b"expected NUL-free UTF-8 input\n"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
