"""Native integration tests for Json."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class Json(NativeCase):
    def test_scalar_sibling_validation(self):
        exe = self.build("""
import json
fn main() {
    doc = arg(1)
    fields = dict()
    parsed = json.index(doc, mut fields)
    print(parsed.ok)
}
""")
        def valid(body, ok=True):
            actual = self.run_cmd(exe, '{"items":' + body + '}').stdout.strip()
            self.assertEqual(actual, str(ok).lower(), body)
        for size in (0, 3, 5, 6, 9, 12, 14, 16, 25):
            field = '"' + 'x'*size + '": '
            start = '[{' + field + 'true},{' + field
            for value in ('-0.1e+4', 'false', 'null', r'"\ud83c\udf0a"', '[{},1]'):
                valid(start + value + '}]')
            for tail in ('01}]', 'true,}]', '1e}]', 'nulX}]', r'"\ud800"}]', '1', ''):
                valid(start + tail, False)
            valid(start[:-2] + ' 1}]', False)
        valid(r'[{"\u0061": 1},{"\u0061": 2},{"a" :false},{}]')
        valid(r'[{"a": 1},{"\uD800": 1}]', False)
        valid(json.dumps([dict.fromkeys(map(str, range(16)), True)] * 2))
        for n in (126, 127):
            valid('[' * n + '{"a":1}' + ']' * n, n == 126)

    def test_events(self):
        exe = self.build('''
import json
fn main() {
    doc = arg(1)
    n = 20
    if arg(2) == "short" { n = 19 }
    if arg(2) == "empty" { n = 0 }
    tape = array(n)
    count = json.events(doc, mut tape)
    print(count)
    for i in 0..tape.len { print(tape[i]) }
}
''')
        doc = r' [{"\u0061":"🌊\n","a":-1.0e+4},true,false,null,[]] '
        data = [('[', 5), ('{', 2), ('k', 1), ('"', 5), ('k', 1), ('0', 7),
                ('t', 0), ('f', 0), ('n', 0), ('[', 0)]
        result = list(map(int, self.run_cmd(exe, doc).stdout.splitlines()))
        self.assertEqual(result[0], len(data))
        self.assertEqual(result[1::2], [ord(tag) + (size << 8) for tag, size in data])
        self.assertEqual([doc.encode()[i:i+1] for i in result[2::2]],
                         [b'[', b'{', b'"', b'"', b'"', b'-', b't', b'f', b'n', b'['])
        for bad, mode in [(doc, 'short'), (doc, 'empty'), (doc + '0', ''), ('[true,]', ''),
                          (r'{"b":"\uDDFF"}', ''), ('["x",01]', ''), ('[', '')]:
            with self.subTest(bad=bad, mode=mode):
                self.assertEqual(set(self.run_cmd(exe, bad, mode).stdout.splitlines()), {'0'})

    def test_rows(self):
        exe = self.build('''
import json
fn main() {
    columns = dict()
    columns["b"] = 4
    columns["a"] = 5
    offsets = array(4)
    print(json.rows(arg(1), "data", mut columns, mut offsets))
    for value in offsets { print(value) }
    print(columns["b"])
    print(columns["a"])
}
''')
        def check(doc, expected):
            self.assertEqual(list(map(int, self.run_cmd(exe, doc).stdout.splitlines())),
                             [*expected, 0, 0])
        doc = r'{"data":[false],"d\u0061ta":[{"a":1,"\u0061":2,"b":true},{"a":[] }],"ok":{}}'
        check(doc, [3, doc.index("true"), doc.index("2"), 0, doc.index("[]")])
        check('{"data":[{"b":2}],"data":[]}', [1, 0, 0, 0, 0])
        check('{"data":[]}', [1, 0, 0, 0, 0])
        for space in (" ", "\t", "\r\n ", "  "):
            with self.subTest(space=space):
                doc = '{"data":[{"a":1,"b":2},{"a":' + space + '3,"b":' + space + '4}]}'
                check(doc, [3, doc.index("2"), doc.index("1"), doc.index("4"), doc.index("3")])
        for bad in (" ", " \t", "\f3", " 03", " \n,"):
            check('{"data":[{"a":1},{"a":' + bad + '}]}', [0, 0, 0, 0, 0])
        for bad in ['{"data":[{"a":1},{},{}]}', '{"data":[{"a":1},true]}', '{"data":[{"b":1}],}',
                    '{"data":[{"a":1}],"x":[2,]}', '{"data":[{"b":"x"}]} false', '{"data":[{},]}',
                    '{"data":01,"data":[]}', '{"data":[{"x":' + '['*126 + ']'*126 + '}]}',
                    '{}', '{"data":[{"a":1}],"data":2}']:
            with self.subTest(bad=bad):
                check(bad, [0, 0, 0, 0, 0])

    def test_rows_that_never_end(self):
        """A kernel must not look for the next token behind the text."""
        exe = self.build("""
import json
fn main() {
    doc = readFile(arg(1))?
    fields = dict()
    fields["a"] = 0
    offsets = array(64)
    print(json.rows(doc, "items", mut fields, mut offsets))
    print(json.numericRows(doc, "items", 1, mut fields, mut offsets))
}
""")
        # The first records differ in their layout, so the last one is read by
        # the kernel for irregular records. The file ends where its memory does.
        start = b'{"items":[{"a":1},{"b":2,"a":3},{"a":4},'
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "open.json"
            for head in (b"", b"{", b'{"a":', b'{"a":1,', b'{"b":[', b'{"b":[1,', b'{"b":{"c":', b'{"a', b'{"a":"', b'{"a":1'):
                for byte in (1, 2, 9, 31, 32, 34, 44, 49, 58, 91, 92, 123):
                    for size in (4096, 1 << 20, (1 << 20) + 4096):
                        with self.subTest(head=head, byte=byte, size=size):
                            path.write_bytes((start + head).ljust(size, bytes([byte])))
                            self.assertEqual(self.run_cmd(exe, path).stdout, "0\n0\n")

    def test_repeated_layout(self):
        exe = self.build("""
import json
fn main() {
    doc = arg(1)
    columns = dict()
    columns["a"] = 0
    columns["abcdefgh123456"] = 0
    offsets = array(32)
    count = json.rows(doc, "items", mut columns, mut offsets)
    print(count)
    for i in offsets { print(i) }
}
""")
        keys = [f"field{k}" for k in range(34)]
        rows = [dict.fromkeys(keys, [1, {}]) | {"a": 11, "abcdefgh123456": 12},
                {"a": 13, "abcdefgh123456": 14}, {"a": 15, "abcdefgh123456": 16},
                {"a": 17, "abcdefgh023456": 18}, {"abcdefgh123456": 19}, {}]
        doc = json.dumps({"items": rows}, separators=(",", ":"))
        extra = r',{"a":20,"\u0061":21},{"a":22,"abcdefgh123456":23}]}'
        doc = doc[:-2] + extra
        result = list(map(int, self.run_cmd(exe, doc).stdout.split()))
        # Match the complete value token, not a number inside a field name.
        values = [11, 12, 13, 14, 15, 16, 17, None, None, 19, None, None, 21, None, 22, 23]
        expected = [0 if n is None else doc.index(':' + str(n)) + 1 for n in values]
        self.assertEqual(result, [9] + expected + [0] * 16)
        for bad in ['{"a":1,"ignored":[true,]}', '{"a":1,"ignored":01}',
                    '{"a":1,"ign', '{"a":1,"ignored":false,}', '{"a":1,"ignored" 1}']:
            broken = '{"items":[{"a":0,"ignored":0},' + bad + ']}'
            self.assertEqual(self.run_cmd(exe, broken).stdout.split(), ['0'] * 33)

    def test_changed_row_separators(self):
        exe = self.build("""
import json
fn main() {
    doc = arg(1)
    columns = dict()
    columns["b"] = 0
    data = array(3)
    print(json.rows(doc, "items", mut columns, mut data))
    for offset in data { print(offset) }
}
""")
        prefix = '{"items":[{"a":1, "b":2}, {"a":7'
        for sep in (', ', ' ,', '\t,\r\n', ','):
            doc = prefix + sep + '"b":9},{}]}'
            self.assertEqual(self.run_cmd(exe, doc).stdout.split(),
                             ["4", str(doc.index("2")), str(doc.index("9")), "0"])
        for bad in (' ', ',, ', '; ', ', \x01'):
            doc = prefix + bad + '"b":9}]}'
            self.assertEqual(self.run_cmd(exe, doc).stdout.split(), ["0"] * 4)

    def test_numeric_columns(self):
        exe = self.build("""
import json
fn main() {
    fields = dict()
    fields["x"] = 0
    data = array(2)
    print(json.rows(arg(1), "data", mut fields, mut data))
    print(data[0])
    print(data[1])
}
""")
        prefix = '{"data":[{"x":'
        for value in ["7" * size for size in range(1, 22)] + ["0", "0.5", "-3E-2", "1e10"]:
            doc = prefix + value + ',"z":0},{"x":' + value + '}]}'
            got = self.run_cmd(exe, doc).stdout.split()
            self.assertEqual(got, ["3", str(len(prefix)), str(doc.rfind(value))])
        for bad in ["01", "00", "1x", "5.", "1234567e", "+2", "", "2x", "3 5", "3π"]:
            with self.subTest(value=bad):
                doc = prefix + bad + ',"z":1},{"x":3}]}'
                self.assertEqual(self.run_cmd(exe, doc).stdout.split(), ["0"] * 3)

    def test_numeric_rows(self):
        exe = self.build("""
import json
fn main() {
    fields = dict()
    fields["n"] = 9
    fields["price"] = 8
    data = array(4)
    print(json.numericRows(arg(1), "data", 1, mut fields, mut data))
    for value in data { print(value) }
    print(fields["n"])
    print(fields["price"])
    print(json.numericRows(arg(1), "data", 3, mut fields, mut data))
}
""")
        def check(doc, result):
            got = list(map(int, self.run_cmd(exe, doc).stdout.split()))
            self.assertEqual(got, result + [0, 0, 0], doc)
        check('{"data":[]}', [1, 0, 0, 0, 0])
        for number in [0, 123, 2**63 - 1, 2**63, 2**64 - 1]:
            doc = (r'{"data":[{"n":false}],"data":[{"n":"old","\u006e":' + str(number) +
                   ',"price":0.1e-2,"unused":[1,2]}, {"n":7}]}')
            check(doc, [3, number, doc.index("0.1"), 7, 0])
        # An array without room for its rows is valid JSON and can be replaced.
        check('{"data":[{"n":1},{"n":2},{"n":3}],"data":[{"n":5}]}', [2, 5, 0, 0, 0])
        check('{"data":[{"n":5}],"data":[{"n":1},{"n":2},{"n":3}]}', [0] * 5)
        # Only a bracket starts an array.
        check('{"data":5{"n":1}]}', [0] * 5)
        check('{"data":"{}]","data":[{"n":5}]}', [2, 5, 0, 0, 0])
        for bad in ['{}', '{"n":0,"unused":[1,]}', '{"n":1,"n":null}', '{"n":1},{"n":2}'] + [
                '{"n":' + x + '}' for x in ('-0', '-1', '1e0', '1.0', 'true', '"7"', '01',
                                           str(2**64), '9' * 50)]:
            check('{"data":[{"n":42,"price":1.5},' + bad + ']}', [0] * 5)

    def test_index_output_borrows(self):
        path = self.base / "borrow.vel"
        for code, error in [
            ('fn f(a: u64[]) { print(jsonEvents("{}", mut a)) }', 'read_only'),
            ('fn f(mut a: u64[]) { print(jsonEvents("{}", a)) }', 'borrow_mode'),
            ('fn f(mut a: u8[]) { print(jsonEvents("{}", mut a)) }', 'type_mismatch'),
            ('fn f() { a = array(2)\n b = move a\n print(jsonEvents("{}", mut a)) }', 'use_after_move'),
            ('fn f(a: dict, mut b: u64[]) { print(jsonNumericRows("{}", "", 1, mut a, mut b)) }', 'read_only'),
            ('fn f(mut a: dict, b: u64[]) { print(jsonNumericRows("{}", "", 1, mut a, mut b)) }', 'read_only'),
            ('fn f(a: dict, mut b: u64[]) { print(jsonRows("{}", "", mut a, mut b)) }', 'read_only'),
            ('fn f(mut a: dict, b: u64[]) { print(jsonRows("{}", "", mut a, mut b)) }', 'read_only'),
        ]:
            with self.subTest(code=code):
                path.write_text(code)
                result = self.run_cmd(VELA, "check", path, "--json", status=1)
                self.assertEqual(error, json.loads(result.stdout)["code"])

    def test_project_escaped_keys_and_separators(self):
        exe = self.build('''
import json
fn main() {
    doc = arg(1)
    key = arg(2)
    fields = dict()
    fields[key] = 0
    end = json.project(doc, 0, mut fields)
    if end == 0 { fail("invalid object") }
    print(json.stringAt(doc, fields[key])?)
}
''')
        for n in (0, 7, 14, 15, 16, 17, 31, 32, 63):
            prefix = "A" * n
            for gap in ("", " ", "  ", "\n\r\t "):
                doc = gap + '{"' + prefix + 'b":"old",' + gap + '"' + prefix + r'\u0062"'
                doc += gap + ':' + gap + '"new"' + gap + '}'
                self.assertEqual(self.run_cmd(exe, doc, prefix + "b").stdout, "new\n")
        for gap in ("\v", "\f", "\u00a0"):
            self.run_cmd(exe, '{"b" ' + gap + ':"value"}', "b", status=1)

    def test_json_escaped_keys(self):
        exe = self.build('''
import json
fn main() { print(json.getString(arg(1), arg(2))?) }
''')
        doc = r'{"a":"first","\\u0061":"literal","\u0061":"last","\/":"slash","":"empty"}'
        for key, value in json.loads(doc).items():
            self.assertEqual(self.run_cmd(exe, doc, key).stdout, value + "\n")
        self.run_cmd(exe, r'{"\u0061":"a"}', r'\u0061', status=1)

    def test_json(self):
        exe = self.build('''
import json
fn main() {
    doc = json.parse(arg(1))?
    if arg(2) == "" { return }
    raw = json.raw(doc, "items")?
    value = json.at(raw, 0)?
    print(json.quote(json.getString(value, "name")?))
    print(json.get(value, "n")?)
}
''')
        doc = r'{"items":[{"name":"old","na\u006de":"a\b\n\uD83C\uDF0A","n":-12.0e+4}],"x":[true,null,false]}'
        out = self.run_cmd(exe, doc, "read").stdout.splitlines()
        self.assertEqual(json.loads(out[0]), "a\b\n🌊")
        self.assertEqual(out[1], "-12.0e+4")
        for value in [False, {}, [], None, "", "line\n\t\r🌊", 0.000123, 123, {"a": [1, 2, ["a"]]}]:
            self.run_cmd(exe, json.dumps(value))
        for bad in ["", " ", "01", "-", "1.", "1e", "1e+", "[1,]", "false 1", "{\"x\":}",
                    "[truefalse]", r'"\uDFFF"', r'"\u0000"', r'"\x00"', "["*135 + "]"*135]:
            self.run_cmd(exe, bad, status=1)


    def test_index_order_ownership_and_failed_reload(self):
        exe = self.build('''
import json
fn main() {
    doc = arg(1)
    fields = dict()
    json.index(doc, mut fields)?
    for i in 0..fields.len {
        key = keyAt(fields, i)
        print(json.quote(key))
        print(json.quote(json.stringAt(doc, fields[key])?))
    }
    held = keyAt(fields, 0)
    bad = json.index(arg(2), mut fields)
    print(bad.ok)
    print(fields.len)
    print(json.quote(held))
    json.index(doc, mut fields)?
    print(fields.len)
}
''')
        doc = {"🌊": "first", "": "empty", "a\tb": "tab", **{f"key-{i}": str(i) for i in range(80)}}
        source = json.dumps(doc, ensure_ascii=False)[:-1] + r', "\uD83C\uDF0A":"last"}'
        expected = json.loads(source)
        result = self.run_cmd(exe, source, '{"old":"stale"} tru').stdout.splitlines()
        self.assertEqual(list(map(json.loads, result[:-4])), [v for pair in expected.items() for v in pair])
        self.assertEqual(result[-4:], ["false", "0", '"🌊"', str(len(doc))])

    def test_project_reuses_selected_names_only(self):
        exe = self.build('''
import json
fn main() {
    doc = arg(1)
    fields = dict()
    fields["name"] = 7
    fields["id"] = 7
    next = json.project(doc, 0, mut fields)
    print(json.stringAt(doc, fields["name"])?)
    print(fields.len)
    print(hasKey(fields, "ignored"))
    end = json.project(doc, next, mut fields)
    print(end == doc.len)
    print(fields["name"])
    print(json.stringAt(doc, fields["id"])?)
    print(json.project(arg(2), 0, mut fields))
    print(fields["id"])
    print(fields.len)
    print(json.object(doc, 0, mut fields) == next)
    print(hasKey(fields, "ignored"))
    print(json.object(doc, 0xffffffffffffffff, mut fields))
    print(fields.len)
}
''')
        doc = r' {"name":"old","na\u006de":"último","ignored":{"name":1}} {"id":"two"}'
        bad = '{"id":"partial", "ignored": [{"n": 4.}]}'
        self.assertEqual(self.run_cmd(exe, doc, bad).stdout.splitlines(),
                         ["último", "2", "false", "true", "0", "two", "0", "0", "2",
                          "true", "true", "0", "0"])

    def test_scan_boundaries(self):
        exe = self.build('''
import json
fn main() {
    doc = arg(1)
    result = json.parse(doc)
    print(result.ok)
    print(json.scan(doc, 0xffffffffffffffff, 0))
    print(json.scan(doc, 0, 0xffffffffffffffff))
    missing = json.stringAt(doc, 0)
    invalid = json.stringAt(doc, 0xffffffffffffffff)
    print(missing.ok || invalid.ok)
}
''')
        valid = ['[' * 128 + '0' + ']' * 128, '[]', '{}', 'true', 'false', 'null', '0e+4']
        invalid = ['[' * 129 + ']' * 129, '{"a": 1,}', '{"a":01}', 'trueX', '[-.4]', '{"x"]']
        for size in (0, 1, 7, 14, 15, 16, 17, 30, 31, 32, 33, 63, 64):
            prefix = '"' + 'x' * size
            valid.extend([prefix + '"', prefix + r'\"ok\uD83C\uDF0A"' + ' ' * 32])
            invalid.extend([prefix, prefix + '\x01' + 'x' * 40 + '"', prefix + r'\uD800\u0001"'])
        for cases, answer in ((valid, 'true'), (invalid, 'false')):
            for doc in cases:
                with self.subTest(doc=doc):
                    self.assertEqual(self.run_cmd(exe, doc).stdout.splitlines(), [answer, '0', '0', 'false'])

    def test_index_module_and_borrows(self):
        src = self.base / "fields.vel"
        src.write_text('import json\nfn main() { fields = dict()\n json.index("{}", mut fields)? }')
        result = self.run_cmd(VELA, "map", src, "--json")
        symbols = {item["name"]: item for item in json.loads(result.stdout)["symbols"]}
        index = symbols["json.index"]
        self.assertEqual(index["callers"], ["main"])
        self.assertEqual(index["file"], "@std/json.vel")
        self.assertTrue(index["parameters"][1]["mutable"])
        self.assertIn("jsonFields", index["builtins"])
        for code, error in [
            ('fn f(a: dict) { print(jsonFields("{}", 0, true, true, mut a)) }', "read_only"),
            ('fn f(mut a: dict) { print(jsonFields("{}", 0, true, true, a)) }', "borrow_mode"),
            ('fn f(a: u64) { print(jsonFields("{}", 0, true, true, mut a)) }', "type_mismatch"),
            ('fn f() { a = dict()\n b = move a\n print(jsonFields("{}", 0, true, true, mut a)) }', "use_after_move"),
        ]:
            src.write_text(code)
            result = self.run_cmd(VELA, "check", src, "--json", status=1)
            self.assertEqual(error, json.loads(result.stdout)["code"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
