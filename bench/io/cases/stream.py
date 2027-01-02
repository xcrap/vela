"""Streaming in constant space: lines, blocks, filters, copies and buffered output."""
import hashlib
import os
from pathlib import Path
import random
import shutil

from harness import Case

HERE = Path(__file__).resolve().parents[1] / "programs"
MB = 1 << 20
NEEDLE = "upstream timeout"


def build(ctx):
    source = ctx.root / "bench/io/programs/stream.vel" if ctx.only_vela else HERE / "stream.vel"
    ctx.vela(source, "stream_vela")
    if ctx.only_vela:
        return
    cargo = dict(ctx.env, RUSTFLAGS="-C target-cpu=native", CARGO_TARGET_DIR=str(ctx.work / "cargo"))
    home = ctx.work / "blood-stream"
    shutil.rmtree(home, ignore_errors=True)
    shutil.copytree(HERE / "stream_blood", home / "src")
    (home / "home").mkdir()
    ctx.run("git", "-C", home / "src", "init", "--quiet")
    blood = dict(ctx.env, HOME=str(home / "home"), BLOOD_DB=str(home / "home/store"),
                 XDG_CACHE_HOME=str(home / "home/cache"), BLOOD_CPU="native")
    saved = ctx.env
    try:
        ctx.env = cargo
        ctx.run("cargo", "build", "--release", "--offline", "--locked", "--quiet", cwd=HERE / "stream_rust")
        shutil.copy2(ctx.work / "cargo/release/stream", ctx.bin / "stream_rust")
        ctx.env = blood
        ctx.run("blood", "build", "iostream.main", "--release", "--opt", "3", "-o", ctx.bin / "stream_blood", cwd=home / "src")
    finally:
        ctx.env = saved


def rows(rng, size):
    """Log lines of 0 to 200 bytes. One in about 60 has the needle."""
    words = ["GET", "POST", "/api/items", "/health", "200", "404", "worker", "cache miss", "tenant=42",
             "upstream", "timeout", "latency_ms=17", "região=Açores", "retry"]
    out, total = [], 0
    while total < size:
        n = rng.randrange(0, 20)
        line = " ".join(rng.choice(words) for _ in range(n))
        if rng.random() < 1 / 60:
            line += " " + NEEDLE
        out.append(line.encode() + b"\n")
        total += len(out[-1])
    return b"".join(out)


def table(rng, size):
    out, total = [], 0
    while total < size:
        out.append(b"%d\t%s\t%d\t%.3f\titem %d\n" % (len(out), rng.choice([b"lisboa", b"pico", b"horta", b"faial"]),
                                                   rng.randrange(1 << rng.randrange(1, 33)), rng.random() * 1000, rng.randrange(10000)))
        total += len(out[-1])
    return b"".join(out)


def repeated(path, block, copies, tail=b""):
    """A large file from one block, ending in an unterminated line."""
    size = len(block) * copies + len(tail)
    if not path.exists() or path.stat().st_size != size:
        with open(path, "wb") as f:
            for _ in range(copies):
                f.write(block)
            f.write(tail)
    return size


class Written:
    """The program prints a number and writes a file, or writes the data to stdout."""
    def __init__(self, printed, body, path):
        self.printed, self.size, self.digest, self.path = printed, len(body), hashlib.sha256(body).hexdigest(), path

    def __call__(self, data):
        if data == self.printed:
            data = self.path.read_bytes()
            self.path.unlink()
        if len(data) != self.size or hashlib.sha256(data).hexdigest() != self.digest:
            raise ValueError("wrong output")
        return self.digest


def cases(ctx):
    full = ctx.scale == "full"
    rng = random.Random(11)
    log, tsv = rows(rng, 8 * MB if full else MB), table(rng, 8 * MB if full else MB)
    vela, rust, blood = (ctx.bin / f"stream_{n}" for n in ("vela", "rust", "blood"))
    native = ("vela", "vela blocks", "vela chunks", "vela print", "rust std", "rust tuned", "blood std", "blood tuned")
    found = []
    # The earlier program counted lines with fs.lines. Use that mode as
    # the baseline only when a paired checkout predates countChunks.
    chunks = "countChunks"
    if ctx.only_vela and '"countChunks"' not in (ctx.root / "bench/io/programs/stream.vel").read_text():
        chunks = "count"
    tail = b"no newline at the end"
    for name, copies in (("50MB", 6), ("1GB", 128)) if full else (("2MB", 2),):
        path = ctx.data / f"stream{name}.log"
        size = repeated(path, log, copies, tail)
        count = log.count(b"\n") * copies + 1
        found.append(Case(f"count lines {name}", {
            "vela": [vela, "count", path], "vela blocks": [vela, "countBlocks", path],
            "vela chunks": [vela, chunks, path],
            "rust std": [rust, "std", "count", path], "rust tuned": [rust, "tuned", "count", path],
            "blood std": [blood, "std", "count", path], "blood tuned": [blood, "tuned", "count", path],
            "wc -l": ["/usr/bin/wc", "-l", path],
        }, lambda data, count=count: (int(data.split()[0]) + 1 if b"/" in data else int(data)) == count or 1 / 0, size, native))
    copies = 8 if full else 2
    path = ctx.data / "stream.tsv"
    size = repeated(path, tsv, copies)
    total = sum(int(line.split(b"\t")[2]) for line in tsv.splitlines()) * copies
    found.append(Case("sum column", {
        "vela": [vela, "sum", path], "vela blocks": [vela, "sumBlocks", path],
        "rust std": [rust, "std", "sum", path], "rust tuned": [rust, "tuned", "sum", path],
        "blood std": [blood, "std", "sum", path], "blood tuned": [blood, "tuned", "sum", path],
    }, b"%d\n" % total, size, native))
    path = ctx.data / "filter.log"
    size = repeated(path, log, copies)
    kept = b"".join(x for x in log.splitlines(True) if NEEDLE.encode() in x) * copies
    out = ctx.data / "filtered"
    found.append(Case("filter lines", {
        "vela": [vela, "filter", path, NEEDLE, out], "vela blocks": [vela, "filterBlocks", path, NEEDLE, out],
        "rust std": [rust, "std", "filter", path, NEEDLE, out], "rust tuned": [rust, "tuned", "filter", path, NEEDLE, out],
        "blood std": [blood, "std", "filter", path, NEEDLE, out], "blood tuned": [blood, "tuned", "filter", path, NEEDLE, out],
        "BSD grep -F": ["/usr/bin/grep", "-F", NEEDLE, path],
    }, Written(b"%d\n" % kept.count(b"\n"), kept, out), size, native, env={"LC_ALL": "C"}))
    body = log * copies
    # On APFS fs.copy, fs::copy and Blood's copy share storage. The tuned loop
    # and everything that writes to standard output move the bytes.
    found.append(Case("copy file", {
        "vela": [vela, "copy", path, out], "rust std": [rust, "std", "copy", path, out],
        "rust tuned": [rust, "tuned", "copy", path, out], "blood std": [blood, "std", "copy", path, out],
    }, Written(b"%d\n" % size, body, out), size, native))
    found.append(Case("copy to stdout", {
        "vela": [vela, "cat", path], "rust std": [rust, "std", "cat", path],
        "rust tuned": [rust, "tuned", "cat", path], "cat": ["/bin/cat", path],
    }, Written(b"", body, out), size, native))
    lines = 5_000_000 if full else 50_000
    answer = b"".join(b"%d\n" % i for i in range(lines))
    # All three collect 128 KiB before each write.
    found.append(Case("emit short lines", {
        "vela": [vela, "emit", lines], "rust tuned": [rust, "tuned", "emit", lines],
        "blood std": [blood, "std", "emit", lines],
    }, answer, len(answer), native))
    lines //= 50  # One system call per line in print and in println.
    answer = b"".join(b"%d\n" % i for i in range(lines))
    found.append(Case("print short lines", {
        "vela print": [vela, "print", lines],
        "rust std": [rust, "std", "emit", lines], "blood std": [blood, "std", "emit", lines],
    }, answer, len(answer), native))
    for case in found:  # Only Written opens a file that the next program replaces.
        case.stdout_only = not isinstance(case.expect, Written)
    return found
