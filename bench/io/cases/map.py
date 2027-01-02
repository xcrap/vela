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
SIZES = [("4 KiB", 4 * KIB, 400), ("64 KiB", 64 * KIB, 400), ("256 KiB", 256 * KIB, 200), ("1 MiB", MIB, 100),
         ("16 MiB", 16 * MIB + 777, 10), ("256 MiB", 256 * MIB + 5, 1), ("1 GiB", 1024 * MIB, 1)]
STEP = {"sum": 1, "line": 64, "page": 4096}


def build(ctx):
    ctx.vela(HERE / "map.vel", "map_vela")
    if getattr(ctx, "only_vela", False):  # A paired run needs no rivals.
        return
    saved = ctx.env
    ctx.env = dict(saved, CARGO_TARGET_DIR=str(ctx.work / "cargo-map"), RUSTFLAGS="-C target-cpu=native")
    ctx.run("cargo", "build", "--quiet", "--release", "--offline", "--locked", "--manifest-path", HERE / "map_rust/Cargo.toml")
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
    if kind == "one":
        return size + block[size // 2 % MIB]
    full, rest = divmod(size, MIB)
    return size + sum(block[::STEP[kind]]) * full + sum(block[:rest:STEP[kind]])


def commands(ctx, kind, repeat, path):
    vela, rust, blood = (ctx.bin / f"map_{x}" for x in ("vela", "rust", "blood"))
    tail = (kind, repeat, path)
    found = {"vela map": [vela, "map", *tail], "vela sparse": [vela, "sparse", *tail],
             "rust memmap2": [rust, "mmap", *tail], "rust memmap2 willneed": [rust, "advised", *tail],
             "rust fs::read": [rust, "read", *tail],
             "blood mmap_ro": [blood, "mmap", *tail], "blood Fs.read": [blood, "read", *tail]}
    if kind != "one":
        found["rust 1 MiB stream"] = [rust, "stream", *tail]
    return found


NATIVE = ("vela map", "vela sparse", "rust memmap2", "rust memmap2 willneed", "rust fs::read", "rust 1 MiB stream", "blood mmap_ro", "blood Fs.read")


def cases(ctx):
    for kind in ("page", "line", "one", "sum"):
        for name, size, repeat in SIZES:
            if ctx.scale == "small" and size > 17 * MIB:
                continue
            # The sum shows how fast each language adds bytes, not files.
            if (kind == "one" and size < MIB) or (kind == "sum" and size != 256 * MIB + 5) or (kind == "page" and size < MIB):
                continue
            path, block = fixture(ctx, size)
            want = answer(kind, size, block) * repeat % (1 << 64)
            yield Case(f"map {kind} {name}", commands(ctx, kind, repeat, path), f"{want}\n".encode(),
                       bytes=size * repeat if kind != "one" else 0, native=NATIVE)
