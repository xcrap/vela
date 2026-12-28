"""Call-site register snapshots, exceptional exits and recursion."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class SmallCalls(NativeCase):
    def test_return_and_reassignment(self):
        source = """
            struct Item {
                value: u64
                next: u64
            }
            fn get(a: u8[], i: u64) -> Item {
                if i == a.len { fail("missing byte") }
                if a[i] == 0 { return Item(3, i + 1) }
                return Item(a[i], i + 1)
            }
            fn put(mut a: u8[], i: u64) -> u64 {
                a[i] = i
                return i + 1
            }
            fn main() {
                a = bytes(4)
                i = 0
                while i < 4 { i = put(mut a, i) }
                first = get(a, 0)
                second = get(a, first.next)
                print(first.value + second.value)
                print(second.next)
            }
        """
        exe = self.build(source)
        asm = self.run_cmd(VELA, "asm", "example.vel").stdout.split("_main:", 1)[1]
        self.assertNotIn("bl _get\n", asm)
        self.assertNotIn("bl _put\n", asm)
        self.assertEqual(self.run_cmd(exe).stdout, "4\n2\n")
        for index, status, message in [(4, 1, "missing byte"), (5, 70, "byte index out of bounds")]:
            exe = self.build(source.replace("get(a, 0)", f"get(a, {index})"))
            self.assertIn(message, self.run_cmd(exe, status=status).stderr)

    def test_recursive_record(self):
        exe = self.build("""
            struct Pair {
                value: u64
                count: u64
            }
            fn roll(n: u64, x: u64) -> Pair {
                if n == 0 { return Pair(x, 0) }
                if x == 0 { return Pair(42, 0) }
                p = roll(n - 1, x + n)
                return Pair(p.value ^ n, p.count + 1)
            }
            fn main() {
                for n in 0..33 {
                    value = roll(n, 5)
                    print(value.value)
                    print(value.count)
                }
            }
        """)
        expected = []
        for n in range(33):
            x = 5 + n * (n + 1) // 2
            for i in range(1, n + 1):
                x ^= i
            expected.extend([x, n])
        self.assertEqual(list(map(int, self.run_cmd(exe).stdout.split())), expected)


if __name__ == "__main__":
    unittest.main(verbosity=2)
