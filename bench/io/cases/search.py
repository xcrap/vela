"""Byte and substring search over a file held in memory, repeated so that the
search outweighs reading the file. Vela uses scan.find, Rust the memchr crate
and its standard library, Blood std.bytes, and C the system's memmem."""
from pathlib import Path
import re
import shutil

from harness import Case, ROOT

HERE = Path(__file__).resolve().parents[1] / "programs"
TREES = [ROOT / ".build/homepage-blood/compiler", ROOT.parents[2] / ".build/homepage-blood/compiler"]


def log(size):
    """Lines of about 100 bytes, each with level, status and path fields."""
    levels = ("INFO", "WARN", "DEBUG", "INFO", "INFO", "ERROR")
    lines, total, i = [], 0, 0
    while total < size:
        k = i * 2654435761 % 2**32
        lines.append(f"2027-01-01T{i // 3600 % 24:02}:{i // 60 % 60:02}:{i % 60:02}.{k % 1000:03}Z "
                     f"{levels[k % 6]} worker={k % 64} status={200 + k % 7 * 50} "
                     f"path=/api/items/{k} bytes={k % 99991}\n")
        total += len(lines[-1])
        i += 1
    return "".join(lines).encode()


def source(size):
    """Blood's compiler sources when they are here, and this repository otherwise."""
    for tree in TREES:
        if tree.is_dir():
            paths = sorted(tree.rglob("*.blood"))
            break
    else:
        paths = sorted((ROOT / "packages/vela").rglob("*.vel"))
    parts, total = [], 0
    while total < size:
        for path in paths:
            parts.append(path.read_bytes())
            total += len(parts[-1])
            if total >= size:
                break
    return b"".join(parts)


def build(ctx):
    size = 1 << 20 if ctx.scale == "small" else 15 << 20      # readBlob takes at most 16 MiB
    for name, make in (("source", source), ("log", log)):
        path = ctx.data / f"search-{name}-{ctx.scale}"
        if not path.is_file():
            path.write_bytes(make(size))
    path = ctx.data / f"search-runs-{ctx.scale}"
    if not path.is_file():
        path.write_bytes((b"a" * 99 + b"c") * (size // 400) + b"a" * (size // 4))
    ctx.vela(HERE / "search.vel", "search-vela")
    ctx.clang(HERE / "search.c", "search-c", "-Wall", "-Werror")
    target = ctx.work / "cargo"
    ctx.env.update(CARGO_TARGET_DIR=str(target), RUSTFLAGS="-C target-cpu=native")
    ctx.run("cargo", "build", "--offline", "--release", "--locked", "--manifest-path", HERE / "search-rust/Cargo.toml")
    shutil.copy2(target / "release/search", ctx.bin / "search-rust")
    if shutil.which("blood", path=ctx.env["PATH"]):
        home = ctx.work / "blood-search"
        shutil.rmtree(home, ignore_errors=True)
        shutil.copytree(HERE / "search-blood/src", home / "src")
        ctx.env["BLOOD_CPU"] = "native"
        ctx.run("blood", "build", "search.main", "--release", "--opt", "3", "-o", ctx.bin / "search-blood", cwd=home / "src")


def expected(data, mode, needle, size):
    if mode == "every":
        found = [m.start() for m in re.finditer(re.escape(needle), data)]
    elif mode == "lines":
        found, at = [], data.find(needle)
        while at >= 0:
            found.append(at)
            end = data.find(b"\n", at + len(needle))
            at = data.find(needle, end) if end >= 0 else -1
    else:
        found = [at for at in (data.find(needle, i, i + size) for i in range(0, len(data) // size * size, size)) if at >= 0]
    return len(found), sum(found)


LONG = b"The quick brown fox jumps over the lazy dog, then naps in the sun"
CASES = (
    # name, file, mode, needle, repeats, block size
    ("one rare byte", "source", "every", b"~", 40, 0),
    ("one common byte", "source", "every", b"e", 1, 0),
    ("newlines", "source", "every", b"\n", 4, 0),
    ("two bytes", "source", "every", b"=>", 12, 0),
    ("short word", "source", "every", b"let", 6, 0),
    ("declarations", "source", "lines", b"pub fn", 30, 0),
    ("rare word", "source", "every", b"Keccak", 40, 0),
    ("no match, 8 bytes", "source", "every", b"qwertyui", 40, 0),
    ("no match, common letters", "source", "every", b"set in the state", 40, 0),
    ("no match, 32 bytes", "source", "every", LONG[:32], 40, 0),
    ("no match, 64 bytes", "source", "every", LONG[:64], 40, 0),
    ("every line, 7 bytes", "log", "lines", b"status=", 6, 0),
    ("every line, 1 byte", "log", "lines", b"Z", 6, 0),
    ("one line in six", "log", "lines", b"ERROR worker", 20, 0),
    ("blocks of 64", "source", "blocks", b"return", 10, 64),
    ("blocks of 256", "source", "blocks", b"return", 20, 256),
    ("blocks of 4096", "source", "blocks", b"qwertyui", 40, 4096),
    ("runs, 32 bytes", "runs", "every", b"a" * 31 + b"b", 20, 0),
    ("runs, 101 bytes", "runs", "every", b"a" * 50 + b"b" + b"a" * 50, 20, 0),
    ("almost runs, 201 bytes", "runs", "every", b"a" * 100 + b"c" + b"a" * 100, 4, 0),
)


def cases(ctx):
    loaded = {}
    for name, file, mode, needle, repeat, size in CASES:
        path = ctx.data / f"search-{file}-{ctx.scale}"
        if file not in loaded:
            loaded[file] = path.read_bytes()
        data = loaded[file]
        count, total = expected(data, mode, needle, size)
        rest = [path, needle.decode(), repeat, size]
        commands = {"vela": [ctx.bin / "search-vela", mode, *rest],
                    "rust memchr": [ctx.bin / "search-rust", mode, *rest]}
        if mode != "blocks":
            commands["rust std"] = [ctx.bin / "search-rust", mode + "-std", *rest]
        if (ctx.bin / "search-blood").is_file():
            commands["blood"] = [ctx.bin / "search-blood", mode, *rest]
        commands["C libc"] = [ctx.bin / "search-c", mode, *rest]
        # Apple's memmem and Rust's memchr crate need no more than a few
        # seconds on the runs. The answer repeats, so scale it.
        answer = f"{count * repeat} {total * repeat}\n".encode()
        yield Case("search: " + name, commands, answer, bytes=len(data) * repeat,
                   native=("vela", "rust memchr", "rust std", "blood"))
