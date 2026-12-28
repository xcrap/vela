"""Compare complete Rust and Vela register assignments on synthetic IR."""
from pathlib import Path
import subprocess

PROBE = Path(__file__).with_name("register_probe.rs")


def check(folder, obj):
    def evaluate(name, *args):
        path = folder / name
        subprocess.run(["rustc", "--edition=2021", PROBE, "-o", path, *args], check=True)
        return subprocess.check_output([path]).splitlines()

    expected = evaluate("seed-registers")
    actual = evaluate("stage-registers", "--cfg", "vela_bootstrap", "-C", f"link-arg={obj}",
                      "-C", f"link-arg={obj.with_name('integers.o')}",
                      "-C", f"link-arg={obj.with_name('frames.o')}",
                      "-C", f"link-arg={obj.with_name('liveness.o')}")
    if len(actual) != len(expected) or not actual:
        raise ValueError("incomplete register comparison")
    for index, (a, b) in enumerate(zip(expected, actual), 1):
        if a != b:
            raise ValueError(f"register allocation disagreement at case {index}: "
                             f"seed {a[:160]!r}, stage {b[:160]!r}")
    if not expected[-2].startswith(b"Ok(") or b"exceeds the stack spill limit" not in expected[-1]:
        raise ValueError("register probe missed the spill limit")
    print(f"Register allocation matched {len(expected):,} frames")
