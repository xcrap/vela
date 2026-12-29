"""Owned binary fields, checked snapshots and read-only buffer loans."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA
from lifetimes import guarded_executable


class Blobs(NativeCase):
    def test_binary_fields_and_loans(self):
        exe = self.build("""
import hex
struct Frame { code: u64, body: Blob, mirror: Blob }
fn last(data: u8[]) -> u64 { return data[data.len - 1] }
fn save(data: u8[], n: u64) -> Result<Frame> {
    prefix = snapshot(data, 0, n)?
    return success(Frame(7, prefix, freeze(data)))
}
fn main() {
    data = [0, 255, 0, 128]
    frame = save(data, 3)?
    original = frame
    data[2] = 33
    frame = Frame(8, frame.mirror, frame.body)
    print(hex.encode(original.body))
    print(last(frame.body))
    print(frame.mirror == original.body)
    print(frame.body != freeze(data))
    field = original.body
    for byte in field { print(byte) }
    writable = thaw(field)
    writable[0] = 7
    print(hex.encode(writable))
    print(hex.encode(field))
    print(field.len)
    empty = snapshotHolder(field, 3)
    print(hex.encode(empty))
}
fn snapshotHolder(data: u8[], n: u64) -> Blob {
    r = snapshot(data, n, 0)
    return r.value
}
""")
        self.assertEqual(self.run_cmd(exe).stdout, "00ff00\n128\ntrue\ntrue\n0\n255\n0\n07ff00\n00ff00\n3\n\n")
        graph = json.loads(self.run_cmd(VELA, "map", "example.vel", "--json").stdout)
        main = next(item for item in graph["symbols"] if item["name"] == "main")
        self.assertTrue({"freeze", "thaw"}.issubset(main["builtins"]))

    def test_checked_failure_and_assignment(self):
        exe = self.build("""
import hex
fn read(input: u8[], start: u64, n: u64) -> Result<Blob> {
    result = snapshot(input, start, n)?
    return success(result)
}
fn main() {
    data = [255, 0, 254]
    hit = read(data, 1, 2)
    copy = hit
    hit = read(data, 3, 1)
    print(hit.error)
    print(hex.encode(hit.value))
    print(hex.encode(copy.value))
    hit = read(data, 4, 0)
    print(hit.ok)
    hit = read(data, 1, 0xffffffffffffffff)
    print(hit.ok)
    hit = read(data, 0xffffffffffffffff, 1)
    print(hit.ok)
    hit = read(data, 3, 0)
    empty = thaw(hit?)
    print(empty.len)
}
""")
        self.assertEqual(self.run_cmd(exe).stdout, "invalid byte range\n\n00fe\nfalse\nfalse\nfalse\n0\n")

    def test_text_shares_only_a_whole_immutable_blob(self):
        (self.base / "trial.vel").write_text("""
import scan
struct Payload { body: Blob }
fn checked(row: Payload) -> Result {
    return scan.asText(row.body)
}

fn trial(n: u64) {
    for i in 0..n {
        data = [80, 105, 99, 111]
        row = Payload(freeze(data))
        held = checked(row)
        alias = row.body
        second = scan.asText(alias)
        row.body = freeze(data)
        alias = row.body
        viewText = scan.asText(view(alias, 1, 2))
        copied = scan.asText(data)
        data[0] = 0
        if !held.ok || held.value != "Pico" || !second.ok || second.value != held.value ||
            copied.value != held.value || viewText.value != "ic" { fail("lost text owner") }
    }
}
""")
        result = self.run_cmd(guarded_executable(self.base), "100", "0")
        # Two freezes, a view and a mutable source. Both whole Blob
        # conversions must validate and retain without allocating.
        self.assertEqual(json.loads(result.stderr)["malloc"], 400)

    def test_guarded_lifetimes(self):
        self.guarded_trial("""
struct Response { body: Blob, tag: string }
fn buildReply(data: u8[], n: u64) -> Result<Response> {
    payload = snapshot(data, 0, n)?
    return success(Response(payload, "tag" + text(n)))
}
fn trial(n: u64) {
    input = [255, 0, 42]
    for i in 0..n {
        row = buildReply(input, i % 5)
        first = row.value
        row = buildReply(input, 3)
        reply = row.value
        saved = reply.body
        reply.body = first.body
        buf = thaw(saved)
        if buf[2] != 42 { fail("lost payload") }
        first = reply
    }
}
""")

    def test_guarded_file_lifetimes(self):
        self.guarded_trial("""
fn copy(path: string) -> Result {
    body = readBlob("data.bin")?
    writeBlob(path, body)?
    return success("")
}

fn trial(n: u64) {
    input = [255, 0, 42]
    wrote = writeBlob("data.bin", freeze(input))
    if !wrote.ok { fail(wrote.error) }
    for i in 0..n {
        loaded = readBlob("data.bin")
        keep = loaded.value
        loaded = readBlob("missing.bin")
        if loaded.ok || keep != freeze(input) { fail("lost file data") }
        text = readFile("data.bin")
        if text.ok { fail("invalid text") }
        failure = copy(".")
        if failure.ok || failure.error == "" { fail("expected write error") }
    }
}
""")

    def guarded_trial(self, source):
        (self.base / "trial.vel").write_text(source)
        result = self.run_cmd(guarded_executable(self.base), "120", "0")
        self.assertGreater(json.loads(result.stderr)["malloc"], 360)

    def test_diagnostics(self):
        for body, code in [
            ("value[0] = 1", "read_only"), ("writeIt(mut value)", "read_only"),
            ("for mut b in value { b = 1 }", "read_only"),
            ("print(value)", "print_type"), ("print(value == \"\")", "type_mismatch"),
            ("print(text(value))", "type_mismatch"), ("print(value[1])", None),
        ]:
            with self.subTest(body=body):
                program = "fn writeIt(mut x: u8[]) {} fn main() { a = [1]\nvalue = freeze(a)\n" + body + " }"
                if code is None:
                    self.assertIn("byte index out of bounds", self.run_cmd(self.build(program), status=70).stderr)
                else:
                    (self.base / "bad.vel").write_text(program)
                    result = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
                    self.assertEqual(json.loads(result.stdout)["code"], code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
