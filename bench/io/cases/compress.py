"""DEFLATE compression. Every program reads a file, writes one zlib stream and
prints its length and CRC-32. The "short" cases cut a file into messages that
each become a stream, with one compressor state for all of them. corpus(ctx) is the shared input recipe for the
compression, decompression and batch comparisons."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import shutil
import sys
import zlib

HERE = Path(__file__).resolve().parent
IO = HERE.parent
ROOT = IO.parents[1]
MIB = 1 << 20
LEVELS = (1, 6, 9)
FILES = ("source", "log", "table", "events", "macho", "random", "mixed")
MESSAGES = (200, 1000, 4096)
TIMED = 4 * MIB  # of each file. A round of all programs then stays short, at level 9 too
DEFLATE = Path("/opt/homebrew/opt/libdeflate")


def fixtures():
    spec = importlib.util.spec_from_file_location("homepage_full", ROOT / "bench/homepage/full.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def compiler_tree():
    """The pinned Blood 0.0.24 compiler sources, if a parent checkout unpacked them."""
    for parent in (ROOT, *ROOT.parents):
        tree = parent / ".build/homepage-blood/compiler"
        if tree.is_dir():
            return tree
    return None


def corpus(ctx):
    """Write the deterministic corpus under ctx.data/corpus and return its
    paths by name. Full files are at most 16 MiB, small ones at most 1 MiB.
    The hashes are in corpus.json beside the files."""
    top = ctx.data / "corpus"
    record = top / "corpus.json"
    paths = {name: top / (name + ".bin") for name in FILES}
    binary = Path.home() / "Library/Developer/Blood/default/blood"
    machine = binary if binary.is_file() else Path(shutil.which("blood") or sys.executable).resolve()
    tree = compiler_tree()
    origin = "Blood 0.0.24 compiler sources" if tree else "generated source tree"
    if record.exists():
        old = json.loads(record.read_text())
        if (old["scale"], old["source"], old["binary"]) == (ctx.scale, origin, machine.name):
            return paths
    shutil.rmtree(top, ignore_errors=True)
    raw = top / "raw"
    raw.mkdir(parents=True)
    limit = 16 * MIB if ctx.scale == "full" else MIB
    full = fixtures()
    if tree is None:
        full.source(raw / "tree")
        tree = raw / "tree"
    source = bytearray()
    for path in sorted(p for p in tree.rglob("*") if p.is_file() and not p.is_symlink()):
        source += path.read_bytes()
        if len(source) >= limit:
            break
    full.log(raw / "log", limit // 90)
    full.table(raw / "table")
    full.events(raw / "events")
    data = {"source": bytes(source[:limit]), "log": (raw / "log").read_bytes()[:limit],
            "table": (raw / "table").read_bytes()[:limit], "events": (raw / "events").read_bytes()[:limit],
            "macho": machine.read_bytes()[:limit], "random": random.Random(1951).randbytes(limit // 4)}
    part = limit // 4
    data["mixed"] = b"".join((data["source"][-part:], data["log"][:part // 2], data["events"][:part // 2],
                              data["macho"][-part:], data["table"][:part // 2], data["random"][:part // 4],
                              data["source"][:part // 4]))
    shutil.rmtree(raw)
    for name, body in data.items():
        paths[name].write_bytes(body)
    record.write_text(json.dumps({"scale": ctx.scale, "source": origin, "binary": machine.name, "files": {
        name: {"bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()} for name, body in data.items()}},
        indent=1) + "\n")
    return paths


def messages(ctx):
    """Half a MiB each of source, log, table and JSON, to cut into messages."""
    path = ctx.data / "messages.bin"
    parts = corpus(ctx)
    path.write_bytes(b"".join(parts[name].read_bytes()[-MIB // 2:] for name in ("source", "log", "table", "events")))
    return path


def starts(ctx):
    """The part of each corpus file that is timed. Sizes come from whole files."""
    found = {}
    for name, path in corpus(ctx).items():
        found[name] = ctx.data / f"start-{name}.bin"
        body = path.read_bytes()[:TIMED]
        if not found[name].exists() or found[name].read_bytes() != body:
            found[name].write_bytes(body)
    return found


def decode(stream, size):
    """Every message of a file of zlib streams, each of at most size bytes."""
    at = 0
    while at < len(stream):
        decoder = zlib.decompressobj()
        window = stream[at:at + 2 * size + 100]
        yield decoder.decompress(window)
        if not decoder.eof:
            raise ValueError("a stream has no end")
        at += len(window) - len(decoder.unused_data)


def check_short_sizes(body, sizes, raw=ROOT / "bench/results/v0.9-mac-io/raw"):
    """Compare independently decoded outputs with both published passes."""
    digest = hashlib.sha256(body).hexdigest()
    for turn in (1, 2):
        baseline = json.loads((raw / f"pass-{turn}/deflate.json").read_bytes())
        rows = {r["case"]: r for r in baseline["rows"]}
        for size in MESSAGES:
            for level in LEVELS:
                case = f"compress-short-{level}-{size}"
                if case not in rows:
                    raise ValueError(f"{case} missing from published pass {turn}")
                row = rows[case]
                if row["inputs"]["WORK/data/messages.bin"]["sha256"] != digest:
                    raise ValueError(f"{case} has different input from published pass {turn}. Check the pinned Blood sources")
                before = row["answers"]["vela"][0]
                after = sizes[f"short-{size}"][str(level)]["vela"]
                if after > before:
                    raise ValueError(f"{case} grew from {before} to {after} bytes")


def build_rust(ctx):
    target = ctx.work / "cargo"
    env = dict(ctx.env, CARGO_TARGET_DIR=str(target), RUSTFLAGS="-C target-cpu=native")
    found = {}
    for name, feature in (("rust-miniz", "miniz"), ("rust-zlibrs", "zlibrs")):
        import subprocess
        subprocess.run(["cargo", "build", "--release", "--offline", "--locked", "--quiet", "--no-default-features", "--features", feature],
                       cwd=IO / "programs/compress-rust", env=env, check=True)
        found[name] = ctx.bin / name
        shutil.copy2(target / "release/compress", found[name])
    return found


def build_blood(ctx):
    """Blood keeps its store outside the package, so build from a copy."""
    import subprocess
    if not shutil.which("blood", path=ctx.env["PATH"]):
        return {}
    work = ctx.work / "blood-compress"
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(IO / "programs/compress-blood", work)
    subprocess.run(["git", "init", "--quiet"], cwd=work, check=True)
    env = dict(ctx.env, BLOOD_DB=str(ctx.work / "blood-store"), BLOOD_CPU="native")
    subprocess.run(["blood", "build", "compress.main", "--release", "--opt", "3", "-o", ctx.bin / "blood-compress"],
                   cwd=work, env=env, check=True, stdout=subprocess.DEVNULL)
    return {"blood": ctx.bin / "blood-compress"}


PROGRAMS = {}


def build(ctx):
    programs = {"vela": ctx.vela(IO / "programs/compress.vel", "vela-compress")}
    if not ctx.only_vela:
        programs.update(build_rust(ctx))
        programs.update(build_blood(ctx))
        source = IO / "programs/compress.c"
        if DEFLATE.is_dir():
            programs["libdeflate"] = ctx.clang(source, "libdeflate-compress", "-DLIBDEFLATE", "-I", DEFLATE / "include",
                                               DEFLATE / "lib/libdeflate.a")
        programs["apple-zlib"] = ctx.clang(source, "apple-compress", "-lz")
    PROGRAMS.clear()
    PROGRAMS.update(programs)
    sizes = {}
    for name, path in corpus(ctx).items():
        body = path.read_bytes()
        for level in LEVELS:
            for tool, program in programs.items():
                out = ctx.work / "stream"
                told = ctx.run(program, level, path, out).split()
                stream = out.read_bytes()
                if zlib.decompress(stream) != body or told != [b"%d" % len(stream), b"%d" % zlib.crc32(stream)]:
                    raise ValueError(f"{tool} level {level} damaged {name}")
                sizes.setdefault(name, {}).setdefault(str(level), {})[tool] = len(stream)
    path = messages(ctx)
    body = path.read_bytes()
    for size in MESSAGES:
        expected = [body[at:at + size] for at in range(0, len(body), size)]
        for level in LEVELS:
            for tool, program in programs.items():
                out = ctx.work / "stream"
                told = ctx.run(program, level, path, out, size).split()
                stream = out.read_bytes()
                pieces = list(decode(stream, size))
                if pieces != expected or told != [b"%d" % len(stream), b"%d" % zlib.crc32(stream)]:
                    raise ValueError(f"{tool} level {level} damaged messages of {size} bytes")
                sizes.setdefault(f"short-{size}", {}).setdefault(str(level), {})[tool] = len(stream)
    (ctx.work / "compress-sizes.json").write_text(json.dumps(sizes, indent=1) + "\n")
    if ctx.scale == "full" and os.environ.get("IO_CHECK_SIZES") == "1":
        check_short_sizes(body, sizes)
        print(f"Checked {len(MESSAGES) * len(LEVELS)} short-message sizes against both published passes", flush=True)


def answer(out):
    size, crc = out.split()
    return [int(size), int(crc)]


def cases(ctx):
    from harness import Case
    return [Case(f"compress-{level}-{name}-4m", {tool: [program, level, path] for tool, program in PROGRAMS.items()},
                 answer, path.stat().st_size, native=("vela", "rust-miniz", "rust-zlibrs", "blood"))
            for level in LEVELS for name, path in starts(ctx).items()] + [
        Case(f"compress-short-{level}-{size}", {tool: [program, level, path, "-", size] for tool, program in PROGRAMS.items()},
             answer, path.stat().st_size, native=("vela", "rust-miniz", "rust-zlibrs", "blood"))
        for path in [messages(ctx)] for level in LEVELS for size in MESSAGES]
