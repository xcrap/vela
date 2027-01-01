"""Whole-file reads and writes, from thousands of small files to 1 GiB, file sizes and reads at a position."""
import os
from pathlib import Path
import random
import shutil

from harness import Case

HERE = Path(__file__).resolve().parents[1] / "programs"
KB, MB = 1 << 10, 1 << 20


def text(rng, size):
    """Mostly ASCII lines with an accented word now and then, cut on a character."""
    words = ["alpha", "beta", "gamma", "delta", "maçã", "42", "return", "value =", "[x, y]"]
    line = " ".join(rng.choice(words) for _ in range(4000)).encode()
    data = (line * (size // len(line) + 1))[:size]
    return data.decode(errors="ignore").encode().ljust(size, b"\n")


def build(ctx):
    ctx.vela(HERE / "file.vel", "file_vela")
    ctx.rust(HERE / "file.rs", "file_rust")
    ctx.vela(HERE / "file_at.vel", "file_at_vela")
    ctx.rust(HERE / "file_at.rs", "file_at_rust")
    # Blood keeps its store outside the sources.
    home = ctx.work / "blood-file"
    shutil.rmtree(home, ignore_errors=True)
    shutil.copytree(HERE / "file_blood", home / "src")
    ctx.run("git", "-C", home / "src", "init", "--quiet")
    saved = ctx.env
    ctx.env = dict(saved, HOME=str(home / "home"), BLOOD_DB=str(home / "home/store"),
                   XDG_CACHE_HOME=str(home / "home/cache"), BLOOD_CPU="native")
    (home / "home").mkdir()
    ctx.run("blood", "build", "iofile.main", "--release", "--opt", "3", "-o", ctx.bin / "file_blood", cwd=home / "src")
    ctx.env = saved


def fixtures(ctx):
    rng = random.Random(7)
    count = 4000 if ctx.scale == "full" else 200
    folder = ctx.data / "small"
    paths = [folder / f"{i % 64:02}" / f"{i}.txt" for i in range(count)]
    if not paths[-1].exists():
        for path in paths:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text(rng, rng.randrange(1 * KB, 8 * KB + 1)))
    groups = {"small": paths}
    sizes = [("64KB", 64 * KB), ("1MB", MB), ("16MB", 16 * MB), ("119MB", 119_000_000), ("256MB", 256 * MB), ("1GB", 1024 * MB)]
    for name, size in sizes if ctx.scale == "full" else sizes[:3]:
        path = ctx.data / f"{name}.txt"
        if not path.exists() or path.stat().st_size != size:
            block = text(rng, min(size, 16 * MB))
            with open(path, "wb") as f:
                for at in range(0, size, len(block)):
                    f.write(text(rng, size - at) if size - at < len(block) else block)
        groups[name] = [path]
    for name, paths in groups.items():
        (ctx.data / f"{name}.list").write_text("".join(f"{p}\n" for p in paths))
    return groups


def sample(data):
    n = len(data)
    return n + data[0] + data[n // 2] * 256 + data[-1] * 65536 if n else 1


def middle(data):
    return len(data) + data[len(data) // 2]


def scattered(path, count, repeat):
    """The same positions as file_at, read with Python."""
    seed, total, top = 1, 0, (1 << 64) - 1
    with open(path, "rb") as file:
        size = os.fstat(file.fileno()).st_size
        for _ in range(repeat):
            seed = seed * 6364136223846793005 + 1442695040888963407 & top
            at = (seed >> 20) % (size - count)
            first, last = os.pread(file.fileno(), 1, at), os.pread(file.fileno(), 1, at + count - 1)
            total += count + first[0] + last[0] * 256
    return total


def expected(paths, answer, repeat):
    """Compute an answer on first use, so a selected case reads only its files."""
    known = []

    def check(out):
        if not known:
            known.append(f"{sum(answer(p.read_bytes()) for p in paths) * repeat}\n".encode())
        if out != known[0]:
            raise ValueError(f"expected {known[0]}, found {out[:200]}")
        return out.decode().strip()
    return check


REPEAT = {"small": 8, "64KB": 4000, "1MB": 1000, "16MB": 50, "119MB": 6, "256MB": 3, "1GB": 1}


def cases(ctx):
    vela, rust, blood = (ctx.bin / f"file_{n}" for n in ("vela", "rust", "blood"))
    found = []
    native = ("vela", "rust std", "rust pread", "blood std", "rust reused", "blood reused", "vela held")
    for name, paths in fixtures(ctx).items():
        repeat = REPEAT[name] if ctx.scale == "full" else 2
        total = sum(p.stat().st_size for p in paths) * repeat
        rest = (ctx.data / f"{name}.list", repeat)
        found.append(Case(f"read {name}", {
            "vela": [vela, "read", *rest], "rust std": [rust, "std", *rest], "rust pread": [rust, "pread", *rest],
            "blood std": [blood, "std", *rest], "rust reused": [rust, "reuse", *rest],
            "blood reused": [blood, "reuse", *rest], "vela held": [vela, "held", *rest],
        }, expected(paths, sample, repeat), total, native))
        found.append(Case(f"text {name}", {
            "vela": [vela, "text", *rest], "rust std": [rust, "text", *rest], "rust pread": [rust, "textpread", *rest],
            "blood std": [blood, "text", *rest],
        }, expected(paths, middle, repeat), total, native))
        if name in ("64KB", "16MB", "256MB"):
            turns = {"64KB": 200, "16MB": 8, "256MB": 1}[name] if ctx.scale == "full" else 1
            rest = (ctx.data / f"{name}.list", turns, ctx.data / "written")
            found.append(Case(f"write {name}", {
                "vela": [vela, "write", *rest], "rust std": [rust, "write", *rest],
                "rust pread": [rust, "pwrite", *rest], "blood std": [blood, "write", *rest],
            }, expected(paths, sample, 1), paths[0].stat().st_size * turns, native))
    groups = fixtures(ctx)
    at = {"vela": ctx.bin / "file_at_vela", "rust std": ctx.bin / "file_at_rust", "blood std": blood}
    repeat = 50 if ctx.scale == "full" else 2
    rest = (ctx.data / "small.list", repeat)
    found.append(Case("size small", {name: [app, "size", *rest] for name, app in at.items()},
                      lambda out: int(out) == sum(p.stat().st_size for p in groups["small"]) * repeat, 0, native))
    for count, turns in ((4 * KB, 200_000), (64 * KB, 20_000), (MB, 1000)):
        turns = turns if ctx.scale == "full" else 200
        rest = (ctx.data / "16MB.list", turns)
        answer = []

        def check(out, count=count, turns=turns, answer=answer):
            if not answer:
                answer.append(scattered(groups["16MB"][0], count, turns))
            return int(out) == answer[0]
        found.append(Case(f"at {count // KB}KB", {name: [app, str(count), *rest] for name, app in at.items()},
                          check, count * turns, native))
    for case in found:
        case.stdout_only = True
    return found
