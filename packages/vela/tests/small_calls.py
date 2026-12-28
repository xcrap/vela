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

    def test_arithmetic_locals_and_masked_fold(self):
        exe = self.build("""
            fn combine(old: u64, x: u64, salt: u64) -> u64 {
                mixed = x * 0x100000001b3
                shifted = mixed ^ salt
                return (old ^ shifted) * 0xbf58476d1ce4e5b9
            }
            fn main() {
                acc = 17
                salt = 0x9234500000000000
                mixed = 91
                for i in 0..257 {
                    if (i & 3) > 0 { acc = combine(acc, i, salt) }
                    print(acc)
                }
                print(mixed)
                print(salt)
            }
        """)
        code = self.run_cmd(VELA, "asm", "example.vel").stdout.split("_main:", 1)[1].split("Lret", 1)[0]
        self.assertNotIn("bl _combine", code)
        self.assertGreaterEqual(code.count("csel "), 2)
        mask = 2**64 - 1
        acc, salt = 17, 0x9234500000000000
        expected = []
        for i in range(257):
            if i & 3:
                mixed = (i * 0x100000001b3) & mask
                acc = ((acc ^ mixed ^ salt) * 0xbf58476d1ce4e5b9) & mask
            expected.append(acc)
        self.assertEqual(list(map(int, self.run_cmd(exe).stdout.split())), expected + [91, salt])

    def test_conditional_traps_are_not_speculated(self):
        exe = self.build("""
            fn main() {
                bytes = heap(1)
                bytes[0] = 9
                total = 3
                for i in 0..4 {
                    if i < 1 { total = (total + bytes[i]) * 2 }
                    if i != 0 { total = (total - 3 / i) * 4 }
                }
                print(total)
            }
        """)
        self.assertEqual(self.run_cmd(exe).stdout, "1324\n")

    def test_countdown_with_tagged_returns(self):
        source = """
            struct Answer {
                status: u64
                data: u64
            }
            fn walk(depth: u64, x: u64, trigger: u64) -> Answer {
                if depth == 0 {
                    if trigger != 0 { return Answer(trigger, x + trigger) }
                    return Answer(0, x * 7)
                }
                next = (x + depth * 53) ^ (x >> 13)
                item = walk(depth - 1, next, trigger)
                if item.status != 0 { return item }
                return Answer(0, (item.data ^ next) + depth * 37)
            }
            fn main() {
                for n in 0..97 {
                    for failCode in 0..4 {
                        out = walk(n, 0xffffffffffffffff - n, failCode)
                        print(out.status)
                        print(out.data)
                    }
                }
            }
        """
        for original in (False, True):
            with self.subTest(original=original):
                # Using the incoming state after recursion requires a separate snapshot.
                current = source.replace("item.data ^ next", "item.data ^ x") if original else source
                exe = self.build(current)
                code = self.run_cmd(VELA, "asm", "example.vel").stdout.split("_walk:", 1)[1].split("Lret", 1)[0]
                self.assertEqual(", #8\n    b.hi " in code, not original)
                expected = []
                mask = 2**64 - 1
                for n in range(97):
                    x = mask - n
                    frames = []
                    for depth in reversed(range(1, n + 1)):
                        before = x
                        x = ((x + depth * 53) & mask) ^ (x >> 13)
                        frames.append((before if original else x, depth))
                    total = (x * 7) & mask
                    for saved, depth in reversed(frames):
                        total = ((total ^ saved) + depth * 37) & mask
                    expected.extend([0, total])
                    for tag in (1, 2, 3):
                        expected.extend([tag, (x + tag) & mask])
                self.assertEqual(list(map(int, self.run_cmd(exe).stdout.split())), expected)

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
