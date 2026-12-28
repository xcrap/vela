"""Compare the two real compiler executables on repository Vela sources."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]


def sources():
    for tree in ("examples", "apps", "bench", "packages", "demos"):
        for folder, dirs, names in os.walk(ROOT / tree):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and
                             d not in ("target", "node_modules", "__pycache__"))
            for name in sorted(names):
                path = Path(folder) / name
                if name.endswith(".vel") and not path.is_symlink() and path.is_file():
                    yield path.relative_to(ROOT)


def result(driver, mode, source, output):
    flags = ["-o", output] if mode == "asm" else ["--json"]
    output.unlink(missing_ok=True)
    proc = subprocess.run([driver, mode, source, *flags], cwd=ROOT, capture_output=True, timeout=30)
    if proc.returncode < 0:
        raise ValueError(f"{driver.name} crashed on {mode} {source}")
    assembly = output.read_bytes() if mode == "asm" and not proc.returncode else None
    return proc.returncode, proc.stdout, proc.stderr, assembly


def compare():
    # Refresh the seed and stage without changing the caller's environment.
    subprocess.run([ROOT / "vela", "check", "examples/islands/main.vel"], cwd=ROOT, check=True,
                   env={**os.environ, "VELA_STAGE": "1"})
    seed = ROOT / ".build" / ("vela-linux" if sys.platform == "linux" else "vela")
    stage = ROOT / ".build/vela-bootstrap"
    valid = rejected = 0
    with tempfile.TemporaryDirectory() as work:
        output = Path(work) / "program.s"
        for source in sources():
            for mode in ("check", "map", "asm"):
                reference = result(seed, mode, source, output)
                if reference != result(stage, mode, source, output):
                    raise ValueError(f"stage 1 differs on {mode} {source}")
                if reference[0]:
                    if mode != "check":
                        raise ValueError(f"both drivers failed on {mode} {source}")
                    # Package fragments may require an enclosing generated module.
                    rejected += 1
                    break
            else:
                valid += 1
    if not valid:
        raise ValueError("no checked programs")
    print(f"{valid} identical checks, maps and assemblies, {rejected} matching rejections")


if __name__ == "__main__":
    compare()
