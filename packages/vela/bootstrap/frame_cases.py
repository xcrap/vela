"""Compare complete ARM64 frame code and incoming argument addresses."""
from pathlib import Path
import platform
import re
import subprocess
import sys

PROBE = Path(__file__).with_name("frame_probe.rs")


def check(folder, obj, seed=None, rebuilt=None):
    def evaluate(name, *args):
        path = folder / name
        subprocess.run(["rustc", "--edition=2021", PROBE, "-o", path, *args], check=True)
        return subprocess.check_output([path]).splitlines()

    expected = evaluate("seed-frames")
    actual = evaluate("stage-frames", "--cfg", "vela_bootstrap", "-C", f"link-arg={obj}")
    if not expected or len(expected) != len(actual):
        raise ValueError("incomplete frame comparison")
    for case, (reference, stage) in enumerate(zip(expected, actual), 1):
        if reference != stage:
            raise ValueError(f"frame mismatch at case {case}: seed {reference!r}, stage {stage!r}")
    print(f"ARM64 frame emission and argument addressing matched {len(expected):,} cases")
    if rebuilt is not None:
        wide_calls(folder, seed, rebuilt)


def wide_calls(folder, seed, rebuilt):
    # Three inline zeroes keep the first function a leaf while pushing
    # its last stack arguments beyond the 12-bit scaled immediate range.
    words = range(2048)
    params = ", ".join(f"p{i}: u64" for i in words)
    args = ", ".join(map(str, words))
    lines = []
    for name in ("leaf", "caller"):
        lines.extend([f"fn {name}({params}) -> u64 {{",
                      "a = bytes(64)", "b = bytes(64)", "c = bytes(64)",
                      "total = a[0] + b[2] + c[63]"])
        if name == "caller":
            lines.append("print(total)")
        lines.extend(f"total = total + p{i}" for i in words)
        lines.extend(["return total", "}"])
    lines.extend(["fn main() {", f"print(leaf({args}))", f"print(caller({args}))", "}"])
    path = folder / "wide_calls.vel"
    path.write_text("\n".join(lines) + "\n")
    expected = subprocess.check_output([seed, "asm", path])
    if platform.machine() == "x86_64":
        # Six integer arguments in registers, the other 2,042 on the stack.
        slots = re.findall(rb"(\d+)\(%r(?:sp|bp)\)", expected)
        if not slots or max(map(int, slots)) < (len(words) - 6) * 8:
            raise ValueError("wide call did not load the last SysV stack arguments")
    elif not all(token in expected for token in (b"[sp, #32760]", b"[sp, x17]", b"[x29, #16]")):
        raise ValueError("wide call did not exercise both stack bases and indexed addressing")
    if expected != subprocess.check_output([rebuilt, "asm", path]):
        raise ValueError("wide call assembly changed")
    # During Linux bootstrap the candidate lives one directory too deep
    # to link hosted C sources. Run the identical assembly via the installed seed.
    driver = seed if sys.platform == "linux" else rebuilt
    if subprocess.check_output([driver, "run", path]) != f"{sum(words)}\n0\n{sum(words)}\n".encode():
        raise ValueError("wrong stack arguments in a 2048-word call")
    print("Both 2,048-word calls reproduced seed assembly and ran correctly")
