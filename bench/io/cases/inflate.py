"""DEFLATE decompression and checksums. Every program reads one file, decodes it
several times into one buffer that it reuses, and prints the length and a
sample of the output. build() compares whole outputs with the originals.

The inputs are the corpus of the compression comparison, compressed by
libdeflate at levels 1, 6 and 9. libdeflate and Apple's zlib also take part
in the comparison as C libraries."""
import ctypes
from pathlib import Path
import shutil
import sys
import zlib

from harness import store

HERE = Path(__file__).resolve().parent
IO = HERE.parent
PROGRAMS = IO / "programs"
LEVELS = (1, 6, 9)
DEFLATE = Path("/opt/homebrew/opt/libdeflate")
WORK = {"full": 64 << 20, "small": 8 << 20}  # bytes decoded by one run
WRAPPED = ("source", "log", "mixed")  # also timed as gzip, whole and in pieces
FOUND = {}


MESSAGES = (1, 16)  # KiB from the middle of the source text, one call each


def corpus(ctx):
    """The files of the compression comparison, and two short messages."""
    sys.path.insert(0, str(HERE))
    import compress
    found = dict(compress.corpus(ctx))
    body = found["source"].read_bytes()
    for size in MESSAGES:
        path = ctx.data / f"message{size}k-{ctx.scale}.bin"
        if not path.exists():
            store(path, body[len(body) // 2:][:size << 10])
        found[f"message{size}k"] = path
    return found


def deflate(body, level):
    """A raw stream from libdeflate, or from zlib if it is not installed."""
    if not DEFLATE.is_dir():
        maker = zlib.compressobj(level, zlib.DEFLATED, -15)
        return maker.compress(body) + maker.flush()
    lib = ctypes.CDLL(str(DEFLATE / "lib/libdeflate.dylib"))
    lib.libdeflate_alloc_compressor.restype = ctypes.c_void_p
    lib.libdeflate_free_compressor.argtypes = [ctypes.c_void_p]
    lib.libdeflate_deflate_compress.restype = ctypes.c_size_t
    lib.libdeflate_deflate_compress.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p, ctypes.c_size_t]
    maker = lib.libdeflate_alloc_compressor(level)
    out = ctypes.create_string_buffer(len(body) + len(body) // 1000 + 1024)
    size = lib.libdeflate_deflate_compress(maker, body, len(body), out, len(out))
    lib.libdeflate_free_compressor(maker)
    if not size:
        raise ValueError("libdeflate ran out of room")
    return out.raw[:size]


def streams(ctx):
    """Yield (name, level, kind, path, decoded size) for every compressed input."""
    top = ctx.data / f"streams-{ctx.scale}"  # the corpus differs between scales
    top.mkdir(exist_ok=True)
    for name, path in corpus(ctx).items():
        body = path.read_bytes()
        for level in LEVELS if len(body) > 1 << 16 else (6,):
            raw, gz = top / f"{name}.{level}.raw", top / f"{name}.{level}.gz"
            if not gz.exists():
                data = deflate(body, level)
                store(raw, data)  # The .gz comes last and stands for both.
                store(gz, b"\x1f\x8b\x08\0\0\0\0\0\0\xff" + data + zlib.crc32(body).to_bytes(4, "little") +
                      (len(body) & 0xffffffff).to_bytes(4, "little"))
            yield name, level, "raw", raw, len(body)
            if level == 6 and name in WRAPPED:
                yield name, level, "gzip", gz, len(body)


def build_rust(ctx):
    target = ctx.work / "cargo-inflate"
    for name, feature in (("rust-miniz", "miniz"), ("rust-zlibrs", "zlibrs")):
        ctx.run("cargo", "build", "--release", "--offline", "--locked", "--quiet", "--no-default-features", "--features", feature,
                cwd=PROGRAMS / "inflate-rust", env=dict(ctx.env, CARGO_TARGET_DIR=str(target), RUSTFLAGS="-C target-cpu=native"))
        FOUND[name] = ctx.bin / f"inflate-{name}"
        shutil.copy2(target / "release/inflate", FOUND[name])


def build_blood(ctx):
    """Blood keeps its store outside the package, so build from a copy."""
    if not shutil.which("blood", path=ctx.env["PATH"]):
        return
    work = ctx.work / "blood-inflate"
    shutil.rmtree(work, ignore_errors=True)
    shutil.copytree(PROGRAMS / "inflate-blood", work)
    ctx.run("git", "init", "--quiet", cwd=work)
    ctx.run("blood", "build", "inflate.main", "--release", "--opt", "3", "-o", ctx.bin / "inflate-blood", cwd=work,
            env=dict(ctx.env, BLOOD_DB=str(ctx.work / "blood-inflate-store"), BLOOD_CPU="native"))
    FOUND["blood"] = ctx.bin / "inflate-blood"


def build(ctx):
    FOUND.clear()
    FOUND["vela"] = ctx.vela(PROGRAMS / "inflate.vel", "inflate-vela")
    if not ctx.only_vela:
        build_rust(ctx)
        build_blood(ctx)
        if DEFLATE.is_dir():
            FOUND["libdeflate"] = ctx.clang(PROGRAMS / "inflate.c", "inflate-libdeflate", "-DLIBDEFLATE", "-I", DEFLATE / "include",
                                            DEFLATE / "lib/libdeflate.a")
        FOUND["apple-zlib"] = ctx.clang(PROGRAMS / "inflate.c", "inflate-apple", "-lz")
    originals = corpus(ctx)
    for name, level, kind, path, size in streams(ctx):
        for tool, program in FOUND.items():
            out = ctx.work / "decoded"
            out.unlink(missing_ok=True)
            ctx.run(program, kind, path, size, 1, out)
            if out.read_bytes() != originals[name].read_bytes():
                raise ValueError(f"{tool} decoded {path.name} wrongly")


def cases(ctx):
    from harness import Case
    native = ("vela", "rust-miniz", "rust-zlibrs", "rust", "blood")
    found = []
    for name, level, kind, path, size in streams(ctx):
        body = corpus(ctx)[name].read_bytes()
        sample = 0
        for byte in body[::1021]:
            sample = (sample * 31 + byte) & 0xffffffff
        repeat = max(1, WORK[ctx.scale] // size // (1 if size > 1 << 16 else 4))
        found.append(Case(f"{'gunzip' if kind == 'gzip' else 'inflate'}-{level}-{name}",
                          {tool: [program, kind, path, size, repeat] for tool, program in FOUND.items()},
                          f"{size} {sample}\n".encode(), size * repeat, native=native))
        if kind == "gzip":  # libdeflate cannot decode in pieces
            found.append(Case(f"stream-{level}-{name}",
                              {tool: [program, "stream", path, size, repeat] for tool, program in FOUND.items() if tool != "libdeflate"},
                              f"{size}\n".encode(), size * repeat, native=native))
    # Both Rust programs hold the same checksum crates. Blood's Adler-32 takes no running value.
    path = corpus(ctx)["mixed"]
    body = path.read_bytes()
    for kind, start, step in (("crc32", 0, zlib.crc32), ("adler32", 1, zlib.adler32)):
        repeat = 40 * WORK[ctx.scale] // len(body)
        for _ in range(repeat):
            start = step(body, start)
        tools = {("rust" if t == "rust-zlibrs" else t): p for t, p in FOUND.items()
                 if t != "rust-miniz" and (t != "blood" or kind == "crc32")}
        found.append(Case(f"{kind}-{len(body) >> 20}MiB", {t: [p, kind, path, len(body), repeat] for t, p in tools.items()},
                          f"{len(body)} {start}\n".encode(), len(body) * repeat, native=native))
    return found
