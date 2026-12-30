"""Link trusted native inputs with the Vela-generated x86-64 image.

Only the host selects files and starts programs. The manifest grammar,
function signatures, code generation, assembler and ELF writer run in Vela.
"""
from pathlib import Path
import os
import platform
import struct
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CORE = ROOT / "packages/vela/bootstrap/core"
SRC = ROOT / "packages/vela/src"
SQLITE = ROOT / "packages/vela-sqlite/src/linux-x86_64.s"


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
    return includes, inputs, libraries


def bridge(stage, obj, exports=()):
    listing = stage / "program.s"
    library = bool(exports and exports[0] == "--library")
    if library:
        # Entry code comes from the checked map in the private build directory.
        if len(exports) < 3:
            raise ValueError("expected library entry code and exports")
        entries = Path(exports[1])
        exports = exports[2:]
        with listing.open("ab") as out:
            out.write(entries.read_bytes())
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
    if library:
        args.append("--library")
    subprocess.run([sys.executable, "-B", HERE / "bridge.py", image, obj, *args], check=True)


def assemble(source, dest, *definitions):
    flags = [opt for name in definitions for opt in ("--defsym", name + "=1")]
    subprocess.run(["as", "--64", *flags, source, "-o", dest], check=True)


def direct_entry(program):
    """A static PIE needs more than _start when the object requires loader work."""
    header = struct.Struct("<IIQQQQQQ")
    with program.open("rb") as stream:
        elf = stream.read(64)
        if elf[:7] != b"\x7fELF\x02\x01\x01" or elf[16:20] != b"\x03\x00\x3e\x00":
            return False
        offset, = struct.unpack_from("<Q", elf, 32)
        size, count = struct.unpack_from("<HH", elf, 54)
        if size != header.size:
            return False
        stream.seek(offset)
        segments = stream.read(count * size)
        for kind, _, start, _, _, length, _, _ in header.iter_unpack(segments):
            if kind in (3, 7):  # PT_INTERP, PT_TLS
                return False
            if kind == 2:  # PT_DYNAMIC
                stream.seek(start)
                for tag, value in struct.iter_unpack("<QQ", stream.read(length)):
                    if not tag:
                        break
                    # Dynamic dependencies, relocations (including RELR and
                    # PLT), and initialization/finalization routines.
                    if tag == 1 or (value and tag in (2, 8, 12, 13, 18, 27, 28, 33, 35)):
                        return False
    return True


def link(stage, manifest, output):
    includes, inputs, libraries = (manifest_args(stage / "vela-manifest", manifest, output)
                                   if manifest else ([], [], []))
    obj = stage / "program.o"
    bridge(stage, obj)
    sql = any(line.startswith(b"vx_sql_") for line in (stage / "program.s").read_bytes().splitlines())
    if sql:
        sql_object = stage / "sqlite.o"
        assemble(SQLITE, sql_object)
        inputs.append(sql_object)
        libraries.append("-l:libsqlite3.so.0")

    program = stage / "program"
    adapter = stage / "adapters.o"
    source = HERE / "adapters.s"
    script = str(obj) + ".ld"
    if any(item.suffix == ".c" for item in inputs):
        # Only a manifest explicitly containing user C source opts into cc.
        assemble(source, adapter)
        subprocess.run(["cc", "-O3", "-march=native", "-ffunction-sections", "-fdata-sections",
                        "-I", SRC, *includes, obj, adapter, *inputs, *libraries, "-lm",
                        "-Xlinker", "-T", "-Xlinker", script, "-Wl,--gc-sections",
                        "-o", program], check=True)
        return

    flags = ["ld", "-pie", "-z", "text", "-z", "noexecstack", "--gc-sections",
             "-T", script, "-o", program]
    if not libraries:
        # Let ld resolve archive members before deciding whether the selected
        # objects are self-contained. No input is executed during this check.
        assemble(source, adapter, "VELA_ENTRY", "VELA_STATIC")
        probe = subprocess.run([*flags, "--no-dynamic-linker", "-static", obj, adapter, *inputs],
                               stderr=subprocess.PIPE)
        if probe.returncode == 0 and direct_entry(program):
            sys.stderr.buffer.write(probe.stderr)
            return

    # Foreign objects can use the system allocator, TLS, constructors and
    # buffered I/O. Use the glibc entry ABI without compiler startup objects.
    assemble(source, adapter, "VELA_ENTRY")
    subprocess.run([*flags, "--dynamic-linker", "/lib64/ld-linux-x86-64.so.2",
                    "-z", "relro", "-z", "now", "--as-needed", obj, adapter, *inputs,
                    *libraries, "-l:libm.so.6", "-l:libc.so.6"], check=True)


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
