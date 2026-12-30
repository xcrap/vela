"""Value semantics and allocation counts for standalone record updates."""
import unittest

import test as bootstrap


class Records(bootstrap.Core):
    def run_source(self, body, expected):
        path = self.work / "records.vel"
        path.write_text("struct Pair { x: u64, y: u64 }\n" + body)
        app = self.compile(self.core, path, "records")
        self.assertEqual(self.invoke(app), expected)
        return app.with_suffix(".s").read_text()

    def test_local_updates(self):
        asm = self.run_source("""
fn sum(n: u64) -> u64 {
    p = Pair(~0, 1)
    for i in 0..n {
        p.x = p.x + p.y
        if i == 0 { continue }
        p.y = p.y + 2
    }
    return p.x + p.y
}
fn main() {
    print(sum(0))
    print(sum(1))
    print(sum(4))
}
""", b"0\n1\n16\n")
        # Only the constructor needs storage, even with multiple loop writes.
        self.assertEqual(asm.count("bl vc_array\n"), 1)

    def test_snapshots_and_rebinding_across_iterations(self):
        self.run_source("""
fn identity(p: Pair) -> Pair { return p }
fn test(flag: bool) {
    source = Pair(10, 20)
    p = Pair(1, 2)
    old = Pair(0, 0)
    for i in 0..3 {
        p.x = p.x + 1
        if i == 0 { old = identity(p) }
        if i == 1 && flag { p = source }
    }
    print(old.x)
    print(p.x)
    print(source.x)
}
fn main() {
    test(false)
    test(true)
}
""", b"2\n4\n10\n2\n11\n10\n")

    def test_constructor_as_argument_does_not_make_call_result_private(self):
        self.run_source("""
fn first(a: Pair, b: Pair) -> Pair { return a }
fn main() {
    original = Pair(5, 6)
    alias = first(original, Pair(0, 0))
    alias.x = 7
    snapshot = original
    original.x = 9
    print(alias.x)
    print(snapshot.x)
    print(original.x)
}
""", b"7\n5\n9\n")

    def test_shared_children_and_results(self):
        asm = self.run_source("""
struct Box { point: Pair, label: string }
fn wrap(p: Pair) -> Result<Pair> { return success(p) }
fn main() {
    p = Pair(3, 5)
    box = Box(p, "first")
    before = box.point
    box.point.x = 9
    box.label = "second"
    print(before.x)
    print(box.point.x)
    print(box.label)
    result = wrap(p)
    alias = result.value
    p.x = 7
    alias.x = 8
    print(result.value.x)
    print(p.x)
    print(alias.x)
}
""", b"3\n9\nsecond\n3\n7\n8\n")
        # Pair and Box constructors, one inner copy and the shared p update.
        # The private payload copy for alias stays in its own stack slot.
        self.assertEqual(asm.count("bl vc_array\n"), 4)
        self.assertNotIn("bl vc_box_pair_result\n", asm)
        self.assertNotIn("bl vc_success\n", asm)


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(Records(name) for name in vars(Records) if name.startswith("test_"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
