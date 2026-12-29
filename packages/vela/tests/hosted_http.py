"""Verify ordinary hosted HTTP builds and the Linux kernel link boundary."""
import os
from pathlib import Path
import platform
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
VELA = ROOT / "vela"
HTTP = ROOT / "packages/vela-http"
SOURCE = r"""
import http
import json
import scan

fn floatText(n: u64) -> u64 { return n + 4 }
fn start(f: fn(u64) -> u64) -> u64 { return f(20) }
fn copyKeys(source: dict, mut result: dict) {
    for i in 0..source.len {
        key = keyAt(source, i)
        result[key] = i
    }
}
fn jsonProbe(doc: string) {
    fields = dict()
    fields["old"] = 17
    result = json.index(doc, mut fields)
    if !result.ok { fail(result.error) }
    key = keyAt(fields, 0)
    if fields.len != 1 || key != "rows" || doc[fields[key]] != '[' { fail("index") }
    bad = json.index(doc + " true", mut fields)
    if bad.ok || fields.len != 0 || key != "rows" { fail("clear") }
    fields[key] = 4
    if json.project(doc, 0, mut fields) != doc.len || doc[fields[key]] != '[' { fail("project") }
    if json.project("{}", 0, mut fields) != 2 || fields[key] != 0 { fail("stale projection") }
    tape = array(23)
    tape[22] = 77
    if json.events(doc, mut tape) != 11 || tape[0] != ((2 << 8) | '{') { fail("events") }
    if json.events(doc + " true", mut tape) != 0 || tape[22] != 77 { fail("event limit") }
    for i in 0..22 { if tape[i] != 0 { fail("event rollback") } }
    columns = dict()
    columns["x"] = 17
    rows = array(2)
    if json.rows(doc, key, mut columns, mut rows) != 3 || doc[rows[1]] != '7' { fail("rows") }
    if json.numericRows(doc, key, 1, mut columns, mut rows) != 3 { fail("numeric rows") }
    if columns["x"] != 0 || rows[0] != ~0 || rows[1] != 7 { fail("counters") }
    if json.rows(doc + " true", key, mut columns, mut rows) != 0 { fail("trailing input") }
    if rows[0] != 0 || rows[1] != 0 { fail("row rollback") }
    print(key)
}
fn mapProbe(kind: string) {
    counts = dict(2)
    if kind == "index" { print(keyAt(counts, 0)) }
    if kind == "size" {
        tooMany = wordMap(~0)
        print(tooMany.len)
    }
    words = wordMap(8)
    counts[""] = 0
    words[~0] = 3
    for i in 0..1051 {
        key = "Ilha " + text(i)
        id = internKey(mut counts, key)
        if id != i + 1 || counts[key] != 0 { fail("new map key") }
        counts[key] = counts[key] + i
        words[i] = words[i] + i
    }
    labels = move counts
    if labels.len != 1052 || labels["missing"] != 0 || hasKey(labels, "missing") ||
        !hasKey(labels, "") || labels.len != 1052 { fail("lookup") }
    if words.len != 1052 || words[~0] != 3 || !hasKey(words, 0) || hasKey(words, 2000) {
        fail("word keys")
    }
    copied = dict()
    copyKeys(labels, mut copied)
    for i in 1..labels.len {
        key = keyAt(labels, i)
        if key != "Ilha " + text(i - 1) || copied[key] != i { fail("map order") }
        if valueAt(labels, i) != words[i - 1] { fail("map values") }
        labels[key] = labels[key] + ~0
        if labels[key] != i - 2 { fail("wrapping increment") }
    }
    print(copied.len)
}
fn main() {
    if arg(1) == "json" {
        jsonProbe(arg(2))
        return
    }
    if arg(1) == "maps" || arg(1) == "index" || arg(1) == "size" {
        mapProbe(arg(1))
        return
    }
    if arg(1) == "fail" { readFile(arg(2))? }
    if arg(1) == "fault" {
        data = bytes(2)
        print(data[start(floatText)])
    }
    if arg(1) == "float" {
        bits = readBlob(arg(2))?
        for i in 0..bits.len / 8 {
            value = fromBits(scan.little64(bits, i * 8))
            print(value)
            print(text(value))
        }
        return
    }
    print(start(floatText))
    print(http.supportsVersion("HTTP/3"))
    print(json.getString("{\"k\":" + json.quote(arg(1)) + "}", "k")?)
    print(escapeHtml("<São&'\">"))
    print(-9223372036854775808)
    print(text(-72))
    print(~0)
    print(scan.words(" a\tb\nc "))
    raw = scan.asBytes("aaaaaab\n\nx")?
    mutable = thaw(raw)
    print(scan.equal(raw, mutable))
    print(scan.find(raw, 1, "aaab"))
    lines = scan.lineLengths(mutable)
    for n in lines { print(n) }
    value = scan.asBytes("00018446744073709551615")?
    good = scan.unsigned(value, 0, value.len)
    if !good.ok || good.value != ~0 { fail("unsigned maximum") }
    larger = scan.asBytes("18446744073709551616")?
    bad = scan.unsigned(larger, 0, larger.len)
    if bad.ok || bad.value != 0 { fail("unsigned overflow") }
    data = bytes(512)
    if scan.putVarint(mut data, 503, ~0) != 0 || data[503] != 0 { fail("short buffer") }
    if scan.putVarint(mut data, 502, ~0) != 512 { fail("varint size") }
    parsed = scan.varint(data, 502, 512)
    if parsed.end != 512 || parsed.value != ~0 { fail("varint value") }
    data[511] = 2
    invalid = scan.varint(data, 502, 512)
    if invalid.end != 0 { fail("varint overflow") }
    sort(mut data)
    print(data[502])
    values = vector()
    for i in 0..64 { push(mut values, i) }
    push(mut values, 0)
    sort(mut values)
    print(values[1])
    total = 0
    for i in 0..65 { total = total + pop(mut values) }
    print(total)
    v = byteVector()
    for i in 0..6 { push(mut v, "abc") }
    print(v.len)
}
"""


NATIVE_X86 = platform.machine() == "x86_64" and os.environ.get("VELA_REFERENCE_ARM64") != "1"


def hosted_runner():
    return ["qemu-aarch64"] if platform.machine() == "x86_64" and not NATIVE_X86 else []


def audit_hosted(test, binary):
    audit(test, binary, 62 if NATIVE_X86 else 183)


def audit(test, binary, machine=183):
    """Require the selected ELF machine, static definitions and no loader or relocations."""
    data = binary.read_bytes()
    test.assertEqual(data[:6], b"\x7fELF\x02\x01")
    test.assertEqual(struct.unpack_from("<HH", data, 16), (3, machine))
    ph, sh = struct.unpack_from("<QQ", data, 32)
    ps, pn, ss, sn = struct.unpack_from("<HHHH", data, 54)
    for i in range(pn):
        kind, flags, offset, _, _, size = struct.unpack_from("<IIQQQQ", data, ph + i * ps)
        test.assertNotEqual(kind, 3, "unexpected PT_INTERP")
        test.assertNotEqual(flags & 3, 3, "writable executable segment")
        if kind == 2:
            for at in range(offset, offset + size, 16):
                tag = struct.unpack_from("<Q", data, at)[0]
                test.assertNotIn(tag, (1, 22), "unexpected DT_NEEDED or DT_TEXTREL")
    for i in range(sn):
        _, kind, _, _, offset, size, _, _, _, step = struct.unpack_from("<IIQQQQIIQQ", data, sh + i * ss)
        if kind in (4, 9, 19):
            test.assertEqual(size, 0, "relocations require a dynamic loader")
        if kind in (2, 11):
            for j in range(offset + step, offset + size, step):
                test.assertNotEqual(struct.unpack_from("<H", data, j + 6)[0], 0, "undefined symbol")
    test.assertIn(b"vx_linux_entry\0", data)
    for name in (b"__libc_start_main", b"snprintf", b"vx_io_error", b"rust_eh_personality"):
        test.assertNotIn(name + b"\0", data)


@unittest.skipUnless(sys.platform == "linux", "Linux hosted kernel boundary")
class HostedHTTP(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.work = Path(directory.name)
        cls.source = cls.work / "probe.vel"
        cls.source.write_text(SOURCE)
        # A source checkout may need a seed first. Test application builds
        # with all system C and Rust compiler drivers blocked on PATH.
        subprocess.run([VELA, "--version"], check=True, capture_output=True,
                       env=dict(os.environ, VELA_DRIVER="reference"))
        cls.env = dict(os.environ, PATH=str(cls.work) + os.pathsep + os.environ["PATH"])
        for tool in ("cc", "gcc", "clang", "zig", "rustc", "cargo", "aarch64-linux-gnu-gcc"):
            path = cls.work / tool
            path.write_text('#!/bin/sh\necho "unexpected compiler $0" >&2\nexit 1\n')
            path.chmod(0o700)
        cls.runner = hosted_runner()
        cls.probe = cls.build(cls.source)

    @classmethod
    def build(cls, source, *extra):
        binary = cls.work / source.stem
        result = subprocess.run([VELA, "build", source, *extra, "-o", binary], env=cls.env,
                                capture_output=True, text=True, timeout=120)
        if result.returncode:
            raise AssertionError(f"{source.name}: {result.stderr}")
        return binary

    def execute(self, *args, status=0):
        if self.runner and not shutil.which(self.runner[0]):
            self.skipTest("requires qemu-aarch64 on a cross host")
        result = subprocess.run([*self.runner, self.probe, *args], cwd=self.work,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, status, result.stderr)
        return result.stdout if not status else result.stderr

    def test_detached_compiler(self):
        # No checkout, runtime sources or compiler drivers beside this copy.
        # Verify the application link also works with only binutils on PATH.
        directory = self.work / "detached"
        directory.mkdir()
        compiler = directory / "vela"
        shutil.copy2(ROOT / ".build/vela-linux", compiler)
        prefix = "" if platform.machine() == "aarch64" else "aarch64-linux-gnu-"
        for name in (prefix + "as", prefix + "ld"):
            tool = shutil.which(name)
            self.assertIsNotNone(tool, name)
            (directory / name).symlink_to(Path(tool).resolve())
        shutil.copyfile(HTTP / "examples/early.vel", directory / "early.vel")
        env = dict(os.environ, PATH=str(directory), HOME=str(directory), VELA_REFERENCE_ARM64="1")
        result = subprocess.run([compiler, "build", "early.vel", "-o", "early"],
                                cwd=directory, env=env, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        audit(self, directory / "early")

    def test_examples(self):
        for source in sorted((HTTP / "examples").glob("*.vel")):
            with self.subTest(source=source.name):
                audit_hosted(self, self.build(source))
        unused = self.work / "unused.vel"
        unused.write_text('import http\nfn main() { print("ok") }')
        audit(self, self.build(unused, "--target", "aarch64-linux-gnu"))

    def test_operations(self):
        audit_hosted(self, self.probe)
        self.assertEqual(self.execute("São Miguel"), (
            "24\ntrue\nSão Miguel\n&lt;São&amp;&#39;&quot;&gt;\n"
            "-9223372036854775808\n-72\n18446744073709551615\n3\ntrue\n3\n7\n0\n1\n2\n0\n2016\n18\n"))
        self.assertIn("absent: No such file", self.execute("fail", "absent", status=1))
        self.assertIn("index 24, length 2", self.execute("fault", status=70))

    def test_float(self):
        values = [0, 1, (1 << 52) - 1, 1 << 52, 1 << 63, 0x7fefffffffffffff,
                  0x7ff0000000000000, 0xfff0000000000000, 0x7ff800000000003a]
        for x in (0.1, 1.e-4, 1.e-5, 1.e16, 1.e17, 1.25, 1000000000000000.25):
            values.append(struct.unpack("<Q", struct.pack("<d", x))[0])
        rng = random.Random(134)
        values.extend(rng.getrandbits(64) for _ in range(1024))
        path = self.work / "bits"
        path.write_bytes(b"".join(struct.pack("<Q", value) for value in values))
        expected = []
        for value in values:
            f = struct.unpack("<d", struct.pack("<Q", value))[0]
            text = "-nan" if f != f and value >> 63 else format(f, ".17g")
            expected.extend([text, text])
        self.assertEqual(self.execute("float", path).splitlines(), expected)

    def test_map_ownership(self):
        self.assertEqual(self.execute("maps"), "1052\n")
        self.assertIn("dictionary index out of bounds", self.execute("index", status=70))
        self.assertIn("allocation failed", self.execute("size", status=70))

    def test_json(self):
        source = r'{"rows":false,"r\u006fws":[{"x":18446744073709551615},{"x":7}]}'
        self.assertEqual(self.execute("json", source), "rows\n")


if __name__ == "__main__":
    unittest.main()
