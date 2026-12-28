"""Compare the seed and stage-1 small-call pass on identical input IR."""
from pathlib import Path
import subprocess

PROBE = Path(__file__).with_name("inline_probe.rs")


def check(folder, objects):
    def evaluate(name, args):
        path = folder / name
        subprocess.run(["rustc", "--edition=2021", PROBE, "-o", path, *args], check=True)
        return subprocess.check_output([path]).splitlines()

    expected = evaluate("seed-inline", [])
    args = ["--cfg", "vela_bootstrap"]
    for obj in objects:
        if obj.stem in ("inline", "integers"):
            args.extend(["-C", f"link-arg={obj}"])
    actual = evaluate("stage-inline", args)
    if not expected or len(expected) != len(actual):
        raise ValueError("incomplete inlining comparison")
    for case, (a, b) in enumerate(zip(expected, actual), 1):
        if a != b:
            raise ValueError(f"inlining changed the IR in case {case}")
    print(f"Small-call policy matched {len(expected)} inlining cases")
