"""Link trusted C inputs with the Vela-generated x86-64 image.

Only the host selects files and starts programs. The manifest grammar,
function signatures, code generation, assembler and ELF writer run in Vela.
"""
from pathlib import Path
import os
import platform
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CORE = ROOT / "packages/vela/bootstrap/core"
SRC = ROOT / "packages/vela/src"


def manifest_args(tool, filename, output):
    path = Path(filename).resolve(strict=True)
    if not path.is_file() or path.suffix != ".link":
        raise ValueError("expected a trusted .link manifest")
    data = subprocess.check_output([tool, path]).decode("utf-8")
    inputs, includes, libraries = [], [], []
    for line in data.split("\n"):
        if not line:
            continue
        kind, operand = line.split(" ", 1)
        if kind == "library":
            libraries.append("-l" + operand)
            continue
        item = (path.parent / operand).resolve(strict=True)
        if kind == "include":
            if not item.is_dir():
                raise ValueError("expected an include directory")
            includes.extend(["-I", item])
        elif kind == "input" and item.is_file() and item.suffix in (".c", ".o", ".a"):
            inputs.append(item)
        else:
            raise ValueError("expected a C source, object or static archive")
    if output and Path(output).exists() and any(os.path.samefile(output, p) for p in [path, *inputs]):
        raise ValueError("output conflicts with a native input")
    return [*includes, *inputs, *libraries]


def bridge(stage, obj, exports=()):
    listing = stage / "program.s"
    if exports:
        # The hosted startup code references vc_main even in a library.
        with listing.open("ab") as out:
            out.write(b"\n.text\nvc_main:\n    ret\n")
    runtime = stage / "kernel.s"
    with runtime.open("wb") as stream:
        subprocess.run(["sh", CORE / "runtime.sh"], stdout=stream, check=True)
    image = stage / "native.elf"
    subprocess.run([stage / "vela-core-link", listing, "-o", image, "--kernel", runtime], check=True)
    args = [opt for name in exports for opt in ("--export", name)] or ["--main"]
    subprocess.run([sys.executable, "-B", HERE / "bridge.py", image, obj, *args], check=True)


def link(stage, manifest, output):
    extras = manifest_args(stage / "vela-manifest", manifest, output) if manifest else []
    obj = stage / "program.o"
    bridge(stage, obj)
    sql = any(line.startswith(b"vx_sql_") for line in (stage / "program.s").read_bytes().splitlines())
    flags = ["-DVELA_SQLITE", "-lsqlite3"] if sql else []
    subprocess.run(["cc", "-O3", "-march=native", "-ffunction-sections", "-fdata-sections",
                    "-I", SRC, obj, HERE / "adapters.c", *extras, *flags, "-lm",
                    "-Xlinker", "-T", "-Xlinker", str(obj) + ".ld", "-Wl,--gc-sections",
                    "-o", stage / "program"], check=True)


def main(args):
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        raise ValueError("native object emission requires Linux x86-64")
    mode, directory, *rest = args
    stage = Path(directory)
    if mode == "link":
        link(stage, *rest)
    elif mode == "object":
        # Internal API used by build scripts with private work directories.
        # Do not publish a partially linked executable via the CLI.
        obj = Path(rest[0])
        bridge(stage, obj, rest[1:])
        (obj.with_suffix(".s")).write_bytes((stage / "program.s").read_bytes())
    else:
        raise ValueError("expected link or object")


if __name__ == "__main__":
    try:
        main(sys.argv[1:])
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"vela: {error}")
