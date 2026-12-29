"""Compare the two real compiler executables on repository Vela sources."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))

import compare_compilers


def compare():
    # Refresh the seed and stage without changing the caller's environment.
    subprocess.run([ROOT / "vela", "check", "examples/islands/main.vel"], cwd=ROOT, check=True,
                   env={**os.environ, "VELA_STAGE": "1"})
    seed = ROOT / ".build" / ("vela-linux" if sys.platform == "linux" else "vela")
    stage = ROOT / ".build/vela-bootstrap"
    # Package fragments may require an enclosing generated module. Those are
    # rejected, and the rejection has to match. A program that passes check
    # must also produce a map and assembly.
    valid, rejected, problems = compare_compilers.check(
        seed, stage, ((path, None) for path in compare_compilers.programs()))
    if problems:
        raise ValueError(f"stage 1 differs on {len(problems)} programs\n" + "\n".join(problems[:20]))
    if not valid:
        raise ValueError("no checked programs")
    print(f"{valid} identical checks, maps and assemblies, {rejected} matching rejections")


if __name__ == "__main__":
    compare()
