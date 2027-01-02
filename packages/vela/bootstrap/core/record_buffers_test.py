"""Public driver checks for numeric loans and private record snapshots."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import ROOT


class RecordBuffers(unittest.TestCase):
    def invoke(self, source, command="run", status=0):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "main.vel"
            path.write_text(source)
            proc = subprocess.run([ROOT / "vela", command, path], cwd=ROOT, timeout=90,
                                  capture_output=True, text=True)
        self.assertEqual(proc.returncode, status, (source, proc.stdout, proc.stderr))
        return proc.stdout if not status else proc.stderr

    def test_numeric_snapshots(self):
        source = """
struct Row { items: u64[], mass: f64[], data: u8[] }
fn read(r: Row) -> u64[] { return r.items }
fn saved(a: u64[]) -> Row { return Row(a, floats(0), bytes(0)) }
fn main() {
    a = array(3)
    a[1] = 17
    b = floats(1)
    b[0] = 1.5
    c = bytes(2)
    c[0] = 65
    row = Row(a, b, c)
    other = row
    small = saved(view(a, 1, 1))
    a[1] = 42
    b[0] = 0.0
    c[0] = 0
    row.items = a
    a[1] = 9
    x = read(other)
    print(x[1])
    x[1] = 88
    y = other.items
    print(y[1])
    z = row.items
    print(z[1])
    print(other.items.len)
    m = row.mass
    print(m[0] == 1.5)
    d = row.data
    print(d[0])
    short = small.items
    print(short.len)
    print(short[0])
}
"""
        self.assertEqual(self.invoke(source), "17\n17\n42\n3\ntrue\n65\n1\n17\n")

    def test_vector_snapshots_and_failure(self):
        source = """
struct Log { ids: vector, names: stringVector, tags: byteVector, bytesIn: u8[] }
fn empty() -> Result<Log> { return failure("missing") }
fn main() {
    ids = vector()
    names = stringVector()
    tags = byteVector()
    push(mut ids, 12)
    push(mut names, "oak")
    push(mut tags, 33)
    log = Log(ids, names, tags, heap(3))
    clear(mut ids)
    clear(mut names)
    clear(mut tags)
    x = log.ids
    y = log.names
    z = log.tags
    print(x[0])
    print(y[0])
    print(z[0])
    push(mut z, 42)
    print(log.tags.len)
    bad = empty()
    print(bad.error)
    defaults = bad.value
    a = defaults.tags
    push(mut a, 11)
    print(a[0])
    print(defaults.ids.len + defaults.names.len + defaults.tags.len + defaults.bytesIn.len)
}
"""
        self.assertEqual(self.invoke(source), "12\noak\n33\n1\nmissing\n11\n0\n")

    def test_record_parameter_and_value_copies(self):
        source = """
struct Draft { subject: string, changes: u64 }
fn retitle(mut d: Draft, words: string) {
    d.subject = words
    d.changes = d.changes + 1
}
fn edit(mut d: Draft, f: fn(mut Draft, string)) { f(mut d, "after") }
fn snapshotOf(d: Draft) -> Result<Draft> { return success(d) }
fn main() {
    d = Draft("before", 0)
    old = d
    saved = snapshotOf(d)
    edit(mut d, retitle)
    fresh = saved.value
    retitle(mut fresh, "again")
    print(old.subject)
    print(saved.value.subject)
    print(d.subject)
    print(d.changes)
    print(fresh.subject)
}
"""
        self.assertEqual(self.invoke(source), "before\nbefore\nafter\n1\nagain\n")

    def test_field_loans_and_iteration(self):
        source = """
struct Box { names: stringVector, ids: vector, flags: u8[], tags: byteVector }
fn add(mut v: stringVector, word: string) { push(mut v, word) }
fn mark(mut data: u8[]) { data[0] = 9 }
fn first(data: u8[]) -> u64 { return data[0] }
fn change(mut b: Box) {
    add(mut b.names, "oak")
    b.names[0] = "elm"
    mark(mut b.flags)
    push(mut b.tags, 5)
    for mut id in b.ids { id = id + 2 }
}
fn show(b: Box) {
    for name in b.names { print(name) }
    print(b.ids[0])
    print(first(view(b.flags, 0, 1)))
    print(b.tags.len)
}
fn make() -> Box {
    b = Box(stringVector(), vector(), heap(1), byteVector())
    push(mut b.names, "one")
    push(mut b.ids, 1)
    return b
}
fn main() {
    b = make()
    old = b
    change(mut b)
    show(old)
    show(b)
    print(pop(mut b.tags))
    print(b.names[0].len)
    print(make().names.len)
}
"""
        self.assertEqual(self.invoke(source), "one\n1\n0\n0\nelm\noak\n3\n9\n1\n5\n3\n1\n")

    def test_pushes_only_copy_at_construction(self):
        source = """
struct Box { ids: vector }
fn add(mut b: Box, n: u64) { push(mut b.ids, n) }
fn main() {
    b = Box(vector())
    for i in 0..40000 { add(mut b, i) }
    print(b.ids.len)
    print(b.ids[39999])
}
"""
        self.assertEqual(self.invoke(source), "40000\n39999\n")
        self.assertEqual(self.invoke(source, "asm").count("bl vc_vector_clone"), 1)

    def test_numeric_fields_and_record_results(self):
        source = """
struct Row { data: u8[], ids: u32[], samples: f64[] }
fn copy(r: Row) -> Result<Row> { return success(r) }
fn change(mut r: Row) {
    src = [5, 6]
    print(copyBytes(mut r.data, 0, src, 0, src.len))
    r.ids[0] = u32(4)
    r.samples[0] = 2.5
    for mut id in r.ids { id = id + u32(1) }
}
fn main() {
    row = Row(heap(2), u32s(1), floats(1))
    saved = copy(row)
    change(mut row)
    x = saved?
    change(mut x)
    old = saved.value
    print(old.data[0])
    print(old.ids[0])
    print(old.samples[0])
    print(row.data[1])
    print(x.ids[0])
    print(row.samples[0])
}
"""
        self.assertEqual(self.invoke(source), "true\ntrue\n0\n0\n0\n6\n5\n2.5\n")

    def test_reject_aliases_and_read_only_records(self):
        prefix = """
struct Box { ids: vector }
fn give(mut b: Box) -> u64 {
    b.ids = vector()
    return 0
}
fn append(mut b: Box, n: u64) { push(mut b.ids, n) }
fn pair(mut b: Box, other: Box) {}
fn share(v: vector, mut b: Box) {}
fn write(mut v: vector, n: u64) {}
"""
        for stmt in ("pair(mut b, b)", "share(b.ids, mut b)",
                     "write(mut b.ids, give(mut b))", "push(mut b.ids, give(mut b))",
                     "b.ids[0] = give(mut b)", "append(b, 1)",
                     "for n in b.ids { push(mut b.ids, n) }",
                     "for n in b.ids { b.ids = vector() }",
                     "for n in b.ids { append(mut b, n) }",
                     "for mut n in b.ids { print(b.ids.len) }"):
            with self.subTest(stmt=stmt):
                self.invoke(prefix + "fn main() { b = Box(vector())\n" + stmt + " }", "check", 1)
        for stmt in ("push(mut b.ids, 1)", "b.ids[0] = 1", "append(mut b, 2)", "b.ids = vector()"):
            with self.subTest(stmt=stmt):
                self.invoke(prefix + "fn bad(b: Box) { " + stmt + " }", "check", 1)
        self.invoke(prefix + "fn main() { b = Box(vector())\nprint(b.ids[0]) }", status=70)

    def test_width(self):
        for size in (8, 31, 32):
            with self.subTest(width=size + 1):
                fields = ", ".join(f"x{i}: u64" for i in range(size))
                args = ", ".join(str(i) for i in range(size))
                source = f"""
struct Inner {{ {fields} }}
struct Outer {{ id: u64, child: Inner }}
fn main() {{
    a = Outer(4, Inner({args}))
    b = a
    a.child.x{size-1} = 99
    print(b.child.x{size-1})
    print(a.child.x{size-1})
}}
"""
                if size == 32:
                    self.assertIn("32 words", self.invoke(source, "check", 1))
                else:
                    self.assertEqual(self.invoke(source), f"{size-1}\n99\n")

    def test_forwarded_and_nested_views(self):
        source = """
fn sum(data: u64[]) -> u64 {
    total = 0
    for v in data { total = total + v }
    return total
}
fn first(data: u64[]) -> u64 { return data[0] }
fn middle(data: u64[]) -> u64 { return first(view(data, 1, 1)) + sum(data) }
fn half(data: f64[]) -> bool {
    n = 0.0
    for x in data { n = n + x }
    return data.len == 2 && n == 1.5 && data[1] == 0.5
}
fn main() {
    a = array(5)
    a[1] = 8
    a[2] = 13
    a[3] = 21
    print(middle(view(a, 1, 3)))
    print(first(view(view(a, 1, 3), 2, 1)))
    print(sum(view(a, a.len, 0)))
    b = floats(4)
    b[1] = 1.0
    b[2] = 0.5
    print(half(view(b, 1, 2)))
}
"""
        self.assertEqual(self.invoke(source), "55\n21\n0\ntrue\n")

    def test_scoped_callback_receives_numeric_views(self):
        source = """
fn apply(a: u64[], b: f64[], c: u32[], d: f32[],
         f: scoped fn(u64[], f64[], u32[], f32[]) -> u64) -> u64 {
    return f(a, b, c, d)
}
fn main() {
    a = array(2)
    a[1] = 42
    b = floats(2)
    b[1] = 1.5
    c = u32s(2)
    c[1] = u32(3)
    d = f32s(2)
    d[1] = f32(0.5)
    print(apply(view(a, 1, 1), view(b, 1, 1), view(c, 1, 1), view(d, 1, 1),
                fn[](words, values, small, samples) {
        print(words.len)
        print(values[0] == 1.5)
        for n in small { print(u64(n)) }
        for x in samples { print(x == f32(0.5)) }
        return words[0]
    }))
}
"""
        self.assertEqual(self.invoke(source), "1\ntrue\n3\ntrue\n42\n")

    def test_bounds(self):
        for view in ("view(a, 1, 2)", "view(a, ~0, 1)", "view(a, 1, ~0)",
                     "view(a, 2, 0)", "view(view(a, 0, 1), 1, 1)"):
            with self.subTest(view=view):
                self.invoke("fn first(a: u64[]) -> u64 { return a[0] }\n"
                            "fn main() { a = array(2)\nprint(first(" + view + ")) }", status=70)

    def test_loan_and_type_errors(self):
        prefix = """
struct Row { data: u64[] }
fn read(a: u64[]) {}
fn write(mut a: u64[]) {}
fn left(a: u64[], mut b: u64[]) {}
fn right(mut a: u64[], b: u64[]) {}
"""
        for stmt in ("left(view(a, 0, 1), mut a)", "right(mut a, view(view(a, 0, 1), 0, 1))",
                     "write(mut view(a, 0, 1))", "v = view(a, 0, 1)",
                     "b = floats(1)\nread(view(b, 0, 1))", "r = Row(floats(1))",
                     "r = Row(a)\nr.data = heap(2)"):
            with self.subTest(stmt=stmt):
                self.invoke(prefix + "fn main() { a = array(2)\n" + stmt + " }", "check", 1)


if __name__ == "__main__":
    unittest.main()
