"""Turn a Vela library into a Mach-O object that C benchmark drivers can call.

Only the standalone compiler runs here. The listing it prints is linked with
the same runtime as a standalone program, plus one small wrapper per export.
Everything except the exports becomes local to the object.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from assembly import CORE, listing  # noqa: E402
from bootstrap import BIN, SEED, SOURCES  # noqa: E402

ROOT = HERE.parents[1]
ENTRY = HERE / "bench_entry.s"
CC = ["/usr/bin/clang", "-arch", "arm64"]
# The runtime sources and flags match bootstrap.link(profile="hosted").
HELPERS = ("abi.s",)
STACK = "-Wl,-stack_size,0x2000000"
SYSTEM_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
RUST = ("rustc", "cargo", "rustup")
SIGNATURE = re.compile(r"([A-Za-z_][A-Za-z_0-9]*):(u{0,6}|w)")


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def standalone(command, source, *options, capture=False):
    """Run the standalone compiler where no Rust tool can be reached."""
    if os.environ.get("VELA_DRIVER", "self-hosted") != "self-hosted":
        raise ValueError("the object adapter only uses the standalone compiler")
    with tempfile.TemporaryDirectory() as temp:
        # A Rust tool on PATH would mean the reference compiler. Shadow the
        # names, and record any attempt to run one so the build fails.
        home = Path(temp)
        marker = home / "rust-invoked"
        for name in RUST:
            blocker = home / name
            blocker.write_text('#!/bin/sh\necho "$0" >> "$HOME/rust-invoked"\nexit 1\n')
            blocker.chmod(0o755)
        env = {k: v for k, v in os.environ.items() if not k.startswith(("VELA_", "CARGO", "RUST"))}
        env.update(VELA_DRIVER="self-hosted", HOME=temp, PATH=f"{temp}:{SYSTEM_PATH}")
        result = subprocess.run(["/bin/sh", CORE / "hosted.sh", command, source, *options],
                                cwd=ROOT, env=env, stdout=subprocess.PIPE if capture else None)
        if marker.exists():
            raise ValueError("the standalone build tried to run a Rust tool")
        result.check_returncode()
        return result.stdout


def parse(exports):
    found = {}
    for signature in exports:
        match = SIGNATURE.fullmatch(signature)
        if not match:
            raise ValueError("invalid native export " + signature)
        if match[1] in found:
            raise ValueError("duplicate native export " + match[1])
        found[match[1]] = match[2]
    if not found:
        raise ValueError("expected at least one native export")
    return found


def check_signatures(source, names):
    """Compare each export with the function the compiler checked.

    A wrapper cannot see types. A wrong argument count or an array passed as
    a scalar would read stray registers and return a plausible number.
    """
    symbols = json.loads(standalone("map", source, "--json", capture=True))["symbols"]
    known = {item["name"]: item for item in symbols if item["kind"] == "function"}
    for name, args in names.items():
        if name not in known:
            raise ValueError("no such Vela function: " + name)
        expected = ["u64[]"] if args == "w" else ["u64"] * len(args)
        item = known[name]
        if ([p["type"] for p in item["parameters"]] != expected or item["returns"] != "u64"
                or any(p["mutable"] for p in item["parameters"])):
            raise ValueError(f"export {name}:{args} does not match {item['signature']}")


def library(source):
    """Return the hosted runtime and listing without the process entry."""
    text = listing(source, "hosted")
    start, end = ".globl _main\n_main:\n", "\n.Kterminate:\n"
    head, _, rest = text.partition(start)
    entry, _, tail = rest.partition(end)
    if not tail or "bl vc_main" not in entry or len(entry) > 1000:
        raise ValueError("unexpected process entry in the shared runtime")
    return head + end.lstrip("\n") + tail


def wrappers(names):
    yield ENTRY.read_text()
    yield ".text"
    for name, args in names.items():
        yield f".p2align 2\n.globl _{name}\n_{name}:\n    vela_enter"
        if args == "w":
            yield "    vela_length"
        yield f"    bl user_9600_{name}\n    vela_leave"


def check_registers(text):
    # Darwin reserves x18 and may clear it at any time.
    for line in text.splitlines():
        code = re.sub(r'"(?:\\.|[^"\\])*"', "", line).split("//")[0]
        if re.search(r"\b[xw]18\b", code):
            raise ValueError("the adapted listing uses x18: " + line.strip())


def runtime_digest():
    digest = hashlib.sha256(library("").encode())
    for name in (*HELPERS, ENTRY.name):
        digest.update(hashlib.sha256((HERE / name).read_bytes()).digest())
    return digest.hexdigest()


def tools():
    # Take the lock used by bootstrap.prepare to read one generation.
    with (BIN / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_SH)
        return ({name: sha256((BIN / name).read_bytes()) for name in SOURCES},
                (BIN / "ready").read_text())


def compiler_info():
    return {"vela_driver": "self-hosted", "vela_tools_sha256": tools()[0]}


def assemble(text, names, work):
    """Link the listing and runtime into one object with only the exports visible."""
    (work / "vela.s").write_text(text, encoding="utf-8")
    (work / "exports").write_text("".join(f"_{name}\n" for name in names))
    objects, used = [], set()
    # The hosted listing already embeds services.s. Assemble the same
    # libSystem adapter and hosted flag used by bootstrap.link.
    adapter = work / "host.s"
    adapter.write_text(".set VELA_HOSTED, 1\n" + (HERE / "abi.s").read_text())
    for path in (work / "vela.s", adapter):
        objects.append(f"{len(objects)}.o")
        subprocess.run([*CC, "-O2", "-c", path, "-o", objects[-1]],
                       cwd=work, check=True)
        used.update(subprocess.run(["/usr/bin/nm", "-uj", objects[-1]], cwd=work, check=True,
                                   stdout=subprocess.PIPE).stdout.decode().split())
    # An export called read would capture the runtime's own call to read.
    clash = [name for name in names if "_" + name in used]
    if clash:
        raise ValueError("export names used by the runtime: " + ", ".join(clash))
    subprocess.run([*CC, "-r", "-nostdlib", "-Wl,-exported_symbols_list,exports",
                    *objects, "-o", "out.o"], cwd=work, check=True)
    return (work / "out.o").read_bytes()


def standalone_object(source, obj, exports=()):
    source, obj = Path(os.path.abspath(source)), Path(os.path.abspath(obj))
    if obj.suffix != ".o":
        raise ValueError("expected an output path ending in .o")
    exports = list(exports)
    names = parse(exports)
    asm, record = obj.with_suffix(".s"), obj.with_suffix(".json")
    # A failed build must not leave an earlier object to be linked by mistake.
    before = source.read_bytes()
    for path in (obj, asm, record):
        if path.exists() and path.samefile(source):
            raise ValueError("output conflicts with the source")
    for path in (obj, asm, record):
        if path.is_symlink() or path.exists():
            path.unlink()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        standalone("asm", source, "-o", work / "listing.s")
        raw = (work / "listing.s").read_bytes()
        hashes, stamp = tools()
        # hosted.sh compares the stamp with the compiler sources on each run
        # and rebuilds the tools if they differ. This second run therefore
        # also shows that the hashes belong to the tools that made the listing.
        check_signatures(source, names)
        if tools() != (hashes, stamp):
            raise ValueError("the compiler tools changed during the build")
        text = "\n".join([library(raw.decode("utf-8")), *wrappers(names), ""])
        check_registers(text)
        data = assemble(text, names, work)
    if source.read_bytes() != before:
        raise ValueError("the source changed during the build")
    resolved = source.resolve()
    inside = ROOT in resolved.parents
    info = {
        "vela_driver": "self-hosted",
        "vela_tools_sha256": hashes,
        "vela_seed_sha256": sha256((SEED / "vela-core.s.gz").read_bytes()),
        "vela_tools_fingerprint": stamp,
        "source": resolved.relative_to(ROOT).as_posix() if inside else source.name,
        "source_sha256": sha256(before),
        "listing_sha256": sha256(raw),
        "runtime_sha256": runtime_digest(),
        "object_sha256": sha256(data),
        "exports": exports,
    }
    asm.write_bytes(raw)
    record.write_text(json.dumps(info, indent=2) + "\n")
    obj.write_bytes(data)
    return [obj, STACK]


def provenance(obj):
    """Return the record for an object, refusing one that no longer matches."""
    obj = Path(obj)
    info = json.loads(obj.with_suffix(".json").read_text())
    for key, path in (("object_sha256", obj), ("listing_sha256", obj.with_suffix(".s"))):
        if sha256(path.read_bytes()) != info[key]:
            raise ValueError(f"{path.name} does not match its provenance record")
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("object", type=Path)
    parser.add_argument("exports", nargs="+", metavar="NAME:ARGS")
    args = parser.parse_args()
    try:
        standalone_object(args.source, args.object, args.exports)
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"vela: object adapter: {error}")
