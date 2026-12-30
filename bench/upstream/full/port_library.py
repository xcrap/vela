"""Build the real ports as shared libraries for the scalar reference tests."""
import ctypes as c
import os
from pathlib import Path
import platform
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def load_port(directory, name, *functions):
    base = Path(directory) / name
    assembly = base.with_suffix(".s")
    subprocess.run([ROOT / "vela", "asm", HERE / "vela" / (name + ".vel"), "-o", assembly],
                   cwd=ROOT, check=True, env={"VELA_DRIVER": "reference", **os.environ})
    timer = HERE / "native/timer.c"
    if sys.platform == "linux" and platform.machine() == "x86_64":
        # Linux assembly references a separately compiled hosted runtime.
        # All ports in a test class can use the same position-independent object.
        obj = base.parent / "runtime.o"
        if not obj.exists():
            subprocess.run(["cc", "-fPIC", "-O3", "-march=native", "-ffp-contract=off",
                            "-fno-strict-aliasing", "-DVX_NO_MAIN", "-DVX_server", "-c",
                            ROOT / "packages/vela/src/core.c", "-o", obj], check=True)
        path = base.with_suffix(".so")
        subprocess.run(["cc", "-fPIC", "-shared", "-Wl,-z,defs", assembly, timer,
                        obj, "-lm", "-o", path], check=True)
        lib = c.CDLL(str(path))
        for fn in functions:
            setattr(lib, fn, getattr(lib, "vx_user." + fn))
        return lib
    path = base.with_suffix(".dylib")
    subprocess.run(["clang", "-dynamiclib", assembly, timer, "-o", path], check=True)
    return c.CDLL(str(path))
