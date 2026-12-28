"""Compare integer folds and comparison rules against the seed on signed boundaries."""
from pathlib import Path
import json
import subprocess

PROBE = Path(__file__).with_name("integer_probe.rs")


def check(folder, assembly, seed, rebuilt=None):
    obj = folder / "integers.o"
    subprocess.run(["cc", "-x", "assembler", "-c", assembly, "-o", obj], check=True)

    def evaluate(name, *args):
        path = folder / name
        subprocess.run(["rustc", "--edition=2021", PROBE, "-o", path, *args], check=True)
        return subprocess.check_output([path]).splitlines()

    expected = evaluate("seed-integers")
    actual = evaluate("stage-integers", "--cfg", "vela_bootstrap", "-C", f"link-arg={obj}")
    rules = sum(line.startswith(b"rule ") for line in expected)
    folds = len(expected) - rules
    if len(actual) != len(expected) or rules != 23 or folds != 9120:
        raise ValueError("incomplete integer comparison")
    for a, b in zip(expected, actual):
        if a != b:
            raise ValueError(f"integer rule disagreement: seed {a!r}, stage {b!r}")
    print(f"Integer folder matched {folds:,} results")
    print(f"Comparison, reversal and inversion matched all {rules} operation tags")

    if rebuilt is None:
        return
    src = folder / "zero.vel"
    for expr in ("1 / 0", "1 % 0", "i64(7) / i64(0)", "i64(7) % i64(0)"):
        src.write_text("fn main() { print(" + expr + ") }\n")
        rows = [subprocess.run([driver, "check", src, "--json"], capture_output=True)
                for driver in (seed, rebuilt)]
        if (not rows[0].returncode or rows[0].returncode != rows[1].returncode
                or rows[0].stdout != rows[1].stdout
                or json.loads(rows[0].stdout)["code"] != "invalid_constant"):
            raise ValueError(f"expected matching division-by-zero diagnostics for {expr}")
