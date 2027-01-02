"""Source manifests for independent tests and the optional benchmark harness.

Ordinary builds start with bootstrap.sh and execute main.vel. Keep the
reference lists here so a missing or misordered input fails test_driver.
"""
from pathlib import Path
import subprocess

from assembly import CORE

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SEED = CORE.parent / "seed/darwin-arm64"
BIN = ROOT / ".build/darwin-arm64"
FRONT = ("scanner", "declarations", "types", "syntax", "literals", "tree", "position", "layout")
SOURCES = {
    "vela-core": [CORE / "compiler.vel", *(CORE.parent / (s + ".vel") for s in FRONT),
                  CORE / "linux.vel", CORE / "decimal.vel", CORE / "fingerprint.vel"],
    "vela-bundle": [CORE / (s + ".vel") for s in ("bundle", "diagnostic", "symbols", "injection")],
    "vela-optimize": [CORE / "optimize.vel", *(CORE.parent / (s + ".vel") for s in
                                             ("affine", "alu", "integers", "peepholes"))],
}


def extra_sources(name):
    boot = CORE.parent
    if name == "manifest":
        return [CORE / "manifest.vel"]
    if name == "reference":
        return [boot / "reference/host.vel", CORE / "compiler.vel", *sorted(boot.glob("*.vel")),
                CORE / "linux.vel", CORE / "decimal.vel", CORE / "fingerprint.vel"]
    if name == "wasm":
        return [*(boot / "wasm" / (f + ".vel") for f in ("main", "loader", "writer", "binary")),
                *(boot / (s + ".vel") for s in FRONT[:-1]), CORE / "decimal.vel"]
    if name == "explain":
        return [boot / "explain/explain.vel", boot / "scanner.vel", CORE / "diagnostic.vel"]
    if name == "recover":
        return [boot / "recovery/recover.vel", boot / "recovery/spelling.vel"]
    raise ValueError("unknown compiler tool")


def prepare(destination):
    """Pin the same tools as a normal build for the benchmark harness."""
    subprocess.run(["sh", HERE / "bootstrap.sh", "pin", destination, "", "no", "build"], check=True)
