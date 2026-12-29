"""Compare affine, periodic and memory loop planners and their scalar fallback boundaries."""
from pathlib import Path
import subprocess

PROBE = Path(__file__).with_name("affine_probe.rs")


def check(folder, objects):
    def evaluate(name, *args):
        path = (folder / name).resolve()
        subprocess.run(["rustc", "--edition=2021", PROBE, "-o", path, *args], check=True)
        return subprocess.check_output([path]).splitlines()

    expected = evaluate("seed-affine")
    args = ["--cfg", "vela_bootstrap"]
    for module in ("affine", "memory_loops", "periodic", "bulk_loops", "collection_loops"):
        obj = next(obj for obj in objects if obj.stem == module)
        args.extend(["-C", f"link-arg={obj}"])
    actual = evaluate("stage-affine", *args)
    if not expected or len(expected) != len(actual):
        raise ValueError("incomplete affine comparison")
    for case, (a, b) in enumerate(zip(expected, actual), 1):
        if a != b:
            raise ValueError(f"loop IR changed in case {case}: "
                             f"seed {a[:160]!r}, stage {b[:160]!r}")
    print(f"Affine, periodic, collection, bulk and memory plans matched {len(expected):,} loop bodies and scalar checks")
