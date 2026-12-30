"""Exercise the derive command and compile its output with the selected driver."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


MODEL = """
// struct User { ignored: f64 }
struct Price { amount: f64 }
struct Contact { first: string, last: string }
struct User {
    name: string
    score: u64
    active: bool
    delta: i64
}
fn answer() -> u64 { return 42 }
"""


class Derive(NativeCase):
    def setUp(self):
        super().setUp()
        (self.base / "model.vel").write_text(MODEL)

    def derive(self, record="User", output="user_json.vel", source="model.vel", status=0, options=()):
        return self.run_cmd(VELA, "derive", "json", source, "--record", record,
                            "-o", output, *options, status=status)

    def test_round_trip(self):
        self.derive()
        generated = (self.base / "user_json.vel").read_text()
        self.assertNotIn(str(self.base), generated)
        exe = self.build("""
import model
import user_json

fn reencode(user: model.User) -> string {
    return user_json.encode(user)
}
fn main() {
    user = user_json.decode(arg(1))?
    print(reencode(user))
}
""")
        item = dict(name='a"\\\n\t🌊', score=2**64 - 1, active=True, delta=-(2**63))
        for doc in (json.dumps(item), json.dumps(item, ensure_ascii=False),
                    r' {"delta":9223372036854775807, "name":"", "extra":[{}],'
                    r' "score":24, "active":false, "sc\u006fre":0} ',
                    r'{"name":"\u0001","score":0,"active":true,"delta":-0}'):
            with self.subTest(doc=doc):
                result = json.loads(self.run_cmd(exe, doc).stdout)
                self.assertEqual(list(result), list(item))
                self.assertEqual(result, {key: json.loads(doc)[key] for key in item})

        invalid = ["[]", "{}", json.dumps(item) + "null", json.dumps(item)[:-1] + ',"x":}',
                   json.dumps(dict(item, name="\0")), json.dumps(dict(item, name="\ud800"))]
        for key, values in [
            ("name", [0, False, None, {}]), ("active", ["false", 1, None]),
            ("score", [2**64, -1, 1.0, 1e99, False, "42", []]),
            ("delta", [-(2**63) - 1, 2**63, 1.0, 1e99, True, "-1", None]),
        ]:
            invalid.append(json.dumps({k: v for k, v in item.items() if k != key}))
            invalid.extend(json.dumps({**item, key: value}) for value in values)
        for doc in invalid:
            with self.subTest(doc=doc):
                error = self.run_cmd(exe, doc, status=1)
                self.assertTrue(error.stderr.strip())
                self.assertEqual(error.stdout, "")

    def test_renamed_keys_and_omitted_first_string(self):
        wire = '  display "name"\\\n\t🌊  '
        self.derive(options=["--rename", "name=" + wire, "--rename", "score=rank=points",
                             "--rename", "delta=\x01", "--omit-empty", "name"])
        exe = self.build("""
import user_json

fn main() {
    user = user_json.decode(arg(1))?
    print(user_json.encode(user))
}
""")
        required = {"rank=points": 0, "active": False, "\x01": -7}
        for name in (None, "", 'A\n"B"🌊'):
            doc = required if name is None else {wire: name, **required}
            expected = doc if name else required
            for ascii_only in (True, False):
                encoded = self.run_cmd(exe, json.dumps(doc, ensure_ascii=ascii_only)).stdout
                self.assertEqual(list(json.loads(encoded).items()), list(expected.items()))
                self.assertEqual(self.run_cmd(exe, encoded).stdout, encoded)
        for value in (None, 0, False, [], {}):
            self.run_cmd(exe, json.dumps({wire: value, **required}), status=1)
        missing = dict(required, score=1)
        del missing["rank=points"]
        self.assertIn("rank=points", self.run_cmd(exe, json.dumps(missing), status=1).stderr)

    def test_all_optional_strings_and_swapped_names(self):
        self.derive("Contact", options=["--rename", "first=last", "--rename", "last=first",
                                        "--omit-empty", "first", "--omit-empty", "last"])
        exe = self.build("""
import user_json

fn main() {
    contact = user_json.decode(arg(1))?
    print(contact.first + "/" + contact.last)
    print(user_json.encode(contact))
}
""")
        for a in ("", "Amy"):
            for b in ("", "Kay"):
                doc = {"first": b, "last": a}
                expected = {key: val for key, val in reversed(doc.items()) if val}
                for data in (doc, expected):
                    result = self.run_cmd(exe, json.dumps(data)).stdout.splitlines()
                    self.assertEqual(result, [a + "/" + b, json.dumps(expected, separators=(",", ":"))])

    def test_required_string_with_optional_sibling(self):
        wire = '姓 "last"\\'
        self.derive("Contact", options=["--rename", "last=" + wire, "--omit-empty", "first"])
        exe = self.build("""
import user_json

fn main() {
    contact = user_json.decode(arg(1))?
    print(user_json.encode(contact))
}
""")
        item = {wire: ""}
        self.assertEqual(json.loads(self.run_cmd(exe, json.dumps(item)).stdout), item)
        self.run_cmd(exe, '{"last": "not the renamed key"}', status=1)

    def test_omitted_last_and_source_like_key(self):
        wire = '  id"); fail("unexpected") //  '
        self.derive("Contact", options=["--rename", "first=" + wire, "--omit-empty", "last"])
        exe = self.build("""
import user_json

fn main() {
    contact = user_json.decode(arg(1))?
    print(user_json.encode(contact))
}
""")
        for value in ("", "Amy"):
            item = {wire: "shown", "last": value}
            output = self.run_cmd(exe, json.dumps(item)).stdout
            self.assertEqual(json.loads(output), item if value else {wire: "shown"})
            self.assertEqual(self.run_cmd(exe, output).stdout, output)

    def test_bad_field_options_do_not_publish(self):
        cases = [
            (["--rename", "name"], "FIELD=KEY"),
            (["--rename", "=key"], "FIELD=KEY"),
            (["--rename", "name="], "FIELD=KEY"),
            (["--rename", "missing=key"], "missing"),
            (["--rename", "name=score"], "score"),
            (["--rename", "name=key", "--rename", "score=key"], "key"),
            (["--rename", "name=a", "--rename", "name=b"], "name"),
            (["--omit-empty", "missing"], "missing"),
            (["--omit-empty", "active"], "string"),
            (["--omit-empty", "name", "--omit-empty", "name"], "name"),
        ]
        for options, message in cases:
            with self.subTest(options=options):
                self.assertIn(message, self.derive(options=options, status=1).stderr)
                self.assertFalse((self.base / "user_json.vel").exists())

    def test_reject_unsupported_or_unchecked_declarations(self):
        wrong_type = self.derive("Price", status=1)
        self.assertIn("Price.amount", wrong_type.stderr)
        self.assertIn("f64", wrong_type.stderr)
        for name in ("Missing", "answer", "model.User"):
            self.derive(name, status=1)
        (self.base / "bad.vel").write_text(MODEL + 'fn bad() -> bool { return 123 }')
        self.derive(source="bad.vel", status=1)
        self.assertFalse((self.base / "user_json.vel").exists())

    def test_output_must_be_a_new_sibling_module(self):
        (self.base / "existing.vel").write_text("// hand-written\n")
        (self.base / "link.vel").symlink_to("existing.vel")
        (self.base / "broken.vel").symlink_to("absent.vel")
        (self.base / "nested").mkdir()
        for name in ("model.vel", "existing.vel", "link.vel", "broken.vel", "nested/writer.vel",
                     "json.vel", "builder.vel", "writer.txt", "a-b.vel", "bad\nname.vel"):
            with self.subTest(name=name):
                self.derive(output=name, status=1)
        self.assertEqual((self.base / "model.vel").read_text(), MODEL)
        self.assertEqual((self.base / "existing.vel").read_text(), "// hand-written\n")
        self.assertFalse((self.base / "absent.vel").exists())
        self.assertFalse((self.base / "nested/writer.vel").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
