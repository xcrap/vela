"""Check grouped appends, first-element updates and sorted digests independently."""
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MASK = (1 << 64) - 1


def mix(x):
    x = ((x ^ (x >> 30)) * 0xbf58476d1ce4e5b9) & MASK
    x = ((x ^ (x >> 27)) * 0x94d049bb133111eb) & MASK
    return x ^ (x >> 31)


def fold(h, x):
    return ((h ^ x) * 0x100000001b3) & MASK


def digest(count, operations):
    rows = [[] for _ in range(count)]
    for i in range(operations):
        row = rows[mix(i) % count]
        value = mix(i + 0x9e3779b9)
        row.append(value)
        if i % 8 == 0:
            row[0] = (row[0] + value) & MASK
    result = 0xcbf29ce484222325
    for index, row in enumerate(rows):
        if row:
            row.sort()
            sig = fold(fold(len(row), row[0]), row[len(row) // 2])
            result = fold(result, index ^ fold(sig, row[-1] ^ (sum(row) & MASK)))
    return result


class Grouping(unittest.TestCase):
    def test_sparse_dense_and_growing_rows(self):
        # Cross the reservation threshold, the per-row cap and both
        # short word-sort boundaries. Empty rows do not contribute.
        cases = [(0, 0), (1, 0), (1, 1), (500, 10), (3, 47), (3, 48), (3, 49),
                 (1, 31), (1, 32), (1, 511), (1, 512), (5, 3000), (257, 10003)]
        port = (HERE / "vela/churn.vel").read_text()
        source = port[port.index("fn symbols("):port.index("fn run(")]
        calls = "".join(f"    checkGroup({n}, {ops})\n" for n, ops in cases)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work / "common.vel").write_bytes((HERE / "vela/common.vel").read_bytes())
            main = work / "main.vel"
            main.write_text("import common\n" + source + """
fn checkGroup(n: u64, ops: u64) {
    keys = dict()
    symbols(mut keys, n)
    print(nested(keys, ops))
}
fn main() {
""" + calls + "}\n")
            output = subprocess.check_output([ROOT / "vela", "run", main], cwd=ROOT, timeout=120)
        self.assertEqual(list(map(int, output.splitlines())), [digest(*case) for case in cases])


if __name__ == "__main__":
    unittest.main()
