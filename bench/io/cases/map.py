"""Mapped files against copies, from 4 KiB to 1 GiB. Every program opens the
file again for each repeat, so small sizes measure the calls themselves.
bench/io/map_cold.py covers files outside the page cache."""
from pathlib import Path
import random
import shutil

from harness import Case

HERE = Path(__file__).resolve().parents[1] / "programs"
KIB, MIB = 1 << 10, 1 << 20
# Name, size and repeats per process. Odd sizes end inside a page.
SIZES = [("4 KiB", 4 * KIB, 1000), ("64 KiB", 64 * KIB, 1000), ("256 KiB", 256 * KIB, 500), ("1 MiB", MIB, 200),
         ("4 MiB", 4 * MIB + 777, 50), ("16 MiB", 16 * MIB, 16), ("256 MiB", 256 * MIB + 5, 2), ("1 GiB", 1024 * MIB, 1)]


def build(ctx):
    ctx.vela(HERE / "map.vel", "map_vela")
    saved = ctx.env
    ctx.env = dict(saved, CARGO_TARGET_DIR=str(ctx.work / "cargo-map"), RUSTFLAGS="-C target-cpu=native")
    ctx.run("cargo", "build", "--quiet", "--release", "--offline", "--manifest-path", HERE / "map_rust/Cargo.toml")
    shutil.copy2(ctx.work / "cargo-map/release/map_rust", ctx.bin / "map_rust")
    home = ctx.work / "blood-map"  # Blood keeps its store outside the sources.
    shutil.rmtree(home, ignore_errors=True)
    shutil.copytree(HERE / "map_blood", home / "src")
    ctx.run("git", "-C", home / "src", "init", "--quiet")
    (home / "home").mkdir()
    ctx.env = dict(saved, HOME=str(home / "home"), BLOOD_DB=str(home / "home/store"),
                   XDG_CACHE_HOME=str(home / "home/cache"), BLOOD_CPU="native")
    ctx.run("blood", "build", "iomap.main", "--release", "--opt", "3", "-o", ctx.bin / "map_blood", cwd=home / "src")
    ctx.env = saved


def fixture(ctx, size):
    path = ctx.data / f"map-{size}"
    block = random.Random(size).randbytes(MIB)
    if not path.exists() or path.stat().st_size != size:
        with open(path, "wb") as f:
            for at in range(0, size, MIB):
                f.write(block[:size - at])
    return path, block


def answer(kind, size, block):
    full, rest = divmod(size, MIB)
    if kind == "sum":
        return size + sum(block) * full + sum(block[:rest])
    if kind == "touch":
        return size + sum(block[::4096]) * full + sum(block[:rest:4096])
    return size + block[size // 2 % MIB]


def commands(ctx, kind, repeat, path):
    vela, rust, blood = (ctx.bin / f"map_{x}" for x in ("vela", "rust", "blood"))
    tail = (kind, repeat, path)
    found = {"vela map": [vela, "map", *tail], "vela sparse": [vela, "sparse", *tail],
             "rust memmap2": [rust, "mmap", *tail], "rust memmap2 willneed": [rust, "advised", *tail],
             "rust fs::read": [rust, "read", *tail], "rust reused Vec": [rust, "reuse", *tail],
             "blood mmap_ro": [blood, "mmap", *tail], "blood Fs.read": [blood, "read", *tail]}
    if kind != "head":
        found["rust 1 MiB stream"] = [rust, "stream", *tail]
    return found


NATIVE = ("vela map", "vela sparse", "rust fs::read", "rust reused Vec", "rust 1 MiB stream", "blood mmap_ro", "blood Fs.read")


def cases(ctx):
    for kind in ("touch", "sum", "head"):
        for name, size, repeat in SIZES:
            if (ctx.scale == "small" and size > 16 * MIB) or (kind == "head" and size < MIB):
                continue
            path, block = fixture(ctx, size)
            want = answer(kind, size, block) * repeat % (1 << 64)
            yield Case(f"map {kind} {name}", commands(ctx, kind, repeat, path), f"{want}\n".encode(),
                       bytes=size * repeat if kind != "head" else 0, native=NATIVE)
