"""Run the Vela table on keys that collide and wrap at the final bucket."""
from pathlib import Path
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MASK = (1 << 64) - 1


class HashProbes(unittest.TestCase):
    def test_wrapped_cluster_and_replacements(self):
        # Choose odd keys whose products all land in slot 2^20 - 1. Fill
        # through slot zero, update several existing keys, and include a
        # key differing by two so that a perturbed lookup can also hit.
        inverse = pow(11400714819323198485, -1, 1 << 64)
        cluster = [(MASK - 2 * i) * inverse & MASK for i in range(10)]
        cycle = cluster + [cluster[0] ^ 2]
        data = cycle + cycle[:6]
        expected = {key: i + 1 for i, key in enumerate(data)}
        h = 14695981039346656037
        for i in range(2 * len(data)):
            key = data[i * 7 % len(data)] ^ (2 if i % 2 else 0)
            h = ((h ^ expected.get(key, 0)) * 1099511628211) & MASK

        # Substitute only the key generator. Run the actual port without
        # a timer and compare its digest with an independent dictionary.
        port = (HERE / "vela/compute.vel").read_text()
        body = port[port.index("fn hashmap("):port.index("fn run(")]
        common = (HERE / "vela/common.vel").read_text().split("fn lcg(")[0]
        lines = [f"    if x == {a} {{ return {b} }}" for a, b in zip([3] + cycle, cycle)]
        generator = "\n".join(["fn lcg(x: u64) -> u64 {", *lines, f"    return {cycle[0]}", "}"])
        with tempfile.TemporaryDirectory() as tmp:
            directory = Path(tmp)
            (directory / "common.vel").write_text(common + generator + "\n")
            main = directory / "main.vel"
            main.write_text(f"import common\n{body}fn main() {{ print(hashmap({len(data)})) }}\n")
            output = subprocess.check_output([ROOT / "vela", "run", main], cwd=ROOT, timeout=120)
            self.assertEqual(int(output), h)


if __name__ == "__main__":
    unittest.main()
