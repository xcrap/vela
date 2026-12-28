"""Compare complete text emitted by the seed and stage-1 FP loop schedulers."""
from pathlib import Path
import subprocess

PROBE = Path(__file__).with_name("schedule_probe.rs")


def check(folder, obj):
    def evaluate(name, *args):
        path = folder / name
        subprocess.run(["rustc", "--edition=2021", PROBE, "-o", path, *args], check=True)
        return subprocess.check_output([path]).splitlines()

    expected = evaluate("seed-schedule")
    actual = evaluate("stage-schedule", "--cfg", "vela_bootstrap", "-C", f"link-arg={obj}")
    if len(actual) != len(expected) or not actual:
        raise ValueError("incomplete schedule comparison")
    for index, (a, b) in enumerate(zip(expected, actual), 1):
        if a != b:
            raise ValueError(f"FP schedule disagreement at case {index}: "
                             f"seed {a[:160]!r}, stage {b[:160]!r}")
    print(f"FP scheduling matched {len(expected):,} graphs")
