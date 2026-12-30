"""Reproduce the standalone Apple Silicon compiler from a pinned assembly seed."""
import fcntl
import gzip
import hashlib
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

from assembly import CORE, listing

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SEED = CORE.parent / "seed/darwin-arm64"
BIN = ROOT / ".build/darwin-arm64"
FRONT = ("scanner", "declarations", "types", "syntax", "literals", "tree", "position", "layout")
SOURCES = {
    "vela-core": [CORE / "compiler.vel", *(CORE.parent / (s + ".vel") for s in FRONT),
                  CORE / "linux.vel", CORE / "decimal.vel"],
    "vela-bundle": [CORE / (s + ".vel") for s in ("bundle", "diagnostic", "symbols")],
    "vela-optimize": [CORE / "optimize.vel", CORE.parent / "affine.vel"],
}


def compile_with(tool, program):
    return subprocess.check_output([tool, "--darwin", *SOURCES[program]])


def seed():
    archive = SEED / "vela-core.s.gz"
    data = archive.read_bytes()
    if (SEED / "SHA256SUMS").read_text().strip() != hashlib.sha256(data).hexdigest() + "  " + archive.name:
        raise ValueError("Darwin assembly seed checksum mismatch")
    return gzip.decompress(data)


def link(source, out, profile="compiler"):
    # Keep application-only services out of the bootstrap tools.
    asm = out.with_suffix(".darwin.s")
    asm.write_text(listing(source.decode("utf-8"), profile), encoding="utf-8")
    extra = ["-DVELA_HOSTED", HERE / "services.c"] if profile == "hosted" else []
    subprocess.run(["/usr/bin/clang", "-arch", "arm64", "-O2", "-Wl,-stack_size,0x2000000",
                    asm, HERE / "abi.s", HERE / "abi.c", *extra, "-o", out], check=True)


def fingerprint():
    digest = hashlib.sha256()
    files = [HERE / name for name in ("bootstrap.py", "assembly.py", "abi.s", "abi.c")]
    files += list(CORE.glob("*.s")) + [SEED / "SHA256SUMS", SEED / "vela-core.s.gz"]
    for sources in SOURCES.values():
        files.extend(sources)
    for path in sorted(files):
        digest.update(path.name.encode())
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    for key in ("MACOSX_DEPLOYMENT_TARGET", "SDKROOT", "DEVELOPER_DIR"):
        digest.update(os.getenv(key, "").encode() + b"\0")
    return digest.hexdigest()


def rebuild(stage):
    compiler = stage / "seed"
    link(seed(), compiler)
    # First let the pinned compiler build the edited source. Compare three
    # further sets of listings, excluding SDK-specific linker metadata.
    prior = None
    for step in range(4):
        outputs = {name: compile_with(compiler, name) for name in SOURCES}
        if step >= 2 and prior != outputs:
            raise ValueError("Darwin bootstrap tools failed to reproduce their assembly")
        prior = outputs
        compiler = stage / f"compiler-{step}"
        link(outputs["vela-core"], compiler)
    link(prior["vela-bundle"], stage / "vela-bundle")
    # Generated assembly can exceed the compiler's 2 MiB source limit.
    link(prior["vela-optimize"], stage / "vela-optimize", profile="linker")
    compiler.rename(stage / "vela-core")
    print("Verified three identical generations of Vela compiler, loader and optimizer assembly",
          file=sys.stderr)


def prepare(destination=None):
    BIN.mkdir(parents=True, exist_ok=True)
    ready = BIN / "ready"
    with (BIN / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        stamp = fingerprint()
        if (destination is None or not ready.is_file() or ready.read_text() != stamp or
                not all(os.access(BIN / name, os.X_OK) for name in SOURCES)):
            with tempfile.TemporaryDirectory(dir=BIN) as work:
                stage = Path(work)
                rebuild(stage)
                if fingerprint() != stamp:
                    raise ValueError("compiler sources changed during bootstrap, retry")
                (stage / "ready").write_text(stamp)
                ready.unlink(missing_ok=True)
                for name in (*SOURCES, "ready"):
                    os.replace(stage / name, BIN / name)
        if destination is not None:
            for name in SOURCES:
                os.link(BIN / name, destination / name)


def main(args):
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("native Apple Silicon required")
    if args == ["rebuild"]:
        prepare()
    elif len(args) == 2 and args[0] == "pin":
        prepare(Path(args[1]))
    elif len(args) == 2 and args[0] == "link":
        stage = Path(args[1])
        link((stage / "program.s").read_bytes(), stage / "program", profile="hosted")
    else:
        raise ValueError("expected rebuild, pin DIR or link DIR")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"vela: {error}")
