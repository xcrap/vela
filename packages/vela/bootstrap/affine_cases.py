"""Compare both affine loop planners and their scalar fallback boundaries."""
from pathlib import Path
import subprocess

PROBE = Path(__file__).with_name("affine_probe.rs")


def check(folder, objects):
    def evaluate(name, *args):
        path = (folder / name).resolve()
        subprocess.run(["rustc", "--edition=2021", PROBE, "-o", path, *args], check=True)
        return subprocess.check_output([path]).splitlines()

    expected = evaluate("seed-affine")
    obj = next(obj for obj in objects if obj.stem == "affine")
    actual = evaluate("stage-affine", "--cfg", "vela_bootstrap", "-C", f"link-arg={obj}")
    if not expected or len(expected) != len(actual):
        raise ValueError("incomplete affine comparison")
    for case, (a, b) in enumerate(zip(expected, actual), 1):
        if a != b:
            raise ValueError(f"affine IR changed in case {case}: "
                             f"seed {a[:160]!r}, stage {b[:160]!r}")
    print(f"Affine batching matched {len(expected):,} loop bodies and scalar checks")
