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
    "vela-bundle": [CORE / (s + ".vel") for s in ("bundle", "diagnostic", "symbols", "injection")],
    "vela-optimize": [CORE / "optimize.vel", *(CORE.parent / (s + ".vel") for s in
                                             ("affine", "alu", "integers", "peepholes"))],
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
    # Use the Apple assembler and Mach-O linker directly. The runtime
    # adapters share the system ABI, including libSystem on all Macs.
    adapter = out.with_suffix(".abi.s")
    prefix = ".set VELA_HOSTED, 1\n" if profile == "hosted" else ""
    adapter.write_text(prefix + (HERE / "abi.s").read_text())
    objects = []
    for src in (asm, adapter):
        obj = src.with_suffix(".o")
        subprocess.run(["/usr/bin/as", "-arch", "arm64", "-o", obj, src], check=True)
        objects.append(obj)

    def sdk(option):
        return subprocess.check_output(["/usr/bin/xcrun", "--sdk", "macosx", option], text=True).strip()

    minimum = os.getenv("MACOSX_DEPLOYMENT_TARGET") or "11.0"
    subprocess.run(["/usr/bin/ld", "-arch", "arm64", "-stack_size", "0x2000000",
                    "-platform_version", "macos", minimum, sdk("--show-sdk-version"),
                    "-syslibroot", sdk("--show-sdk-path"), *objects, "-lSystem", "-o", out], check=True)


def fingerprint():
    digest = hashlib.sha256()
    files = [HERE / name for name in ("bootstrap.py", "assembly.py", "abi.s", "services.s")]
    if (HERE / "utf8.s").is_file():
        files.append(HERE / "utf8.s")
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


def extra_sources(name):
    boot = CORE.parent
    if name == "reference":
        return [boot / "reference/host.vel", CORE / "compiler.vel", *sorted(boot.glob("*.vel")),
                CORE / "linux.vel", CORE / "decimal.vel"]
    if name == "wasm":
        return [*(boot / "wasm" / (f + ".vel") for f in ("main", "loader", "writer", "binary")),
                *(boot / (s + ".vel") for s in FRONT[:-1]), CORE / "decimal.vel"]
    if name == "explain":
        return [boot / "explain/explain.vel", boot / "scanner.vel", CORE / "diagnostic.vel"]
    if name == "recover":
        return [boot / "recovery/recover.vel", boot / "recovery/spelling.vel"]
    raise ValueError("unknown compiler tool")


def additional(name, stamp, force=False):
    sources = extra_sources(name)
    ref = name == "reference"
    names = [f"vela-reference{i}" for i in range(3)] if ref else ["vela-" + name]
    digest = hashlib.sha256(stamp.encode())
    for source in sources:
        digest.update(source.name.encode())
        digest.update(hashlib.sha256(source.read_bytes()).digest())
    ready = BIN / (name + ".ready")
    if (not force and ready.is_file() and ready.read_text() == digest.hexdigest()
            and all(os.access(BIN / n, os.X_OK) for n in names)):
        return
    with tempfile.TemporaryDirectory(dir=BIN) as work:
        stage = Path(work)
        compiler = BIN / "vela-core"
        prior = None
        for output in names:
            options = ["--tool"] if ref else []
            data = subprocess.check_output([compiler, "--darwin", *options, *sources])
            if prior is not None and prior != data:
                raise ValueError("Darwin reference compiler did not reproduce its assembly")
            prior = data
            compiler = stage / output
            link(data, compiler, profile="linker" if name == "explain" else "compiler")
        (stage / "stamp").write_text(digest.hexdigest())
        ready.unlink(missing_ok=True)
        for output in names:
            os.replace(stage / output, BIN / output)
        os.replace(stage / "stamp", ready)
    if ref:
        print("Verified three identical generations of Vela reference assembly", file=sys.stderr)


def prepare(destination=None, reference="", wasm=False, recover=False, explain=False):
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
        if recover:
            additional("recover", stamp)
            os.link(BIN / "vela-recover", destination / "vela-recover")
            return
        if reference:
            if reference not in ("vela-reference0", "vela-reference1", "vela-reference2"):
                raise ValueError("unknown reference stage")
            additional("reference", stamp, destination is None)
        if destination is not None:
            for name in SOURCES:
                src = reference if name == "vela-core" and reference else name
                os.link(BIN / src, destination / name)
            if explain:
                additional("explain", stamp)
                os.link(BIN / "vela-explain", destination / "vela-explain")
            if wasm:
                additional("wasm", stamp)
                os.link(BIN / "vela-wasm", destination / "vela-wasm")


def main(args):
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        raise ValueError("native Apple Silicon required")
    if args == ["rebuild"]:
        prepare()
    elif args == ["reference"]:
        prepare(reference="vela-reference0")
    elif len(args) in (4, 5) and args[0] == "pin":
        prepare(Path(args[1]), args[2], args[3] == "yes",
                explain=len(args) == 5 and args[4] == "explain")
    elif len(args) == 2 and args[0] == "recover":
        prepare(Path(args[1]), recover=True)
    elif len(args) == 2 and args[0] == "link":
        stage = Path(args[1])
        link((stage / "program.s").read_bytes(), stage / "program", profile="hosted")
    else:
        raise ValueError("expected rebuild, reference, pin DIR STAGE WASM, recover DIR or link DIR")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"vela: {error}")
