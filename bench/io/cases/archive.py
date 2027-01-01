"""gzip and gunzip as whole programs, from file to file.

compress.py and inflate.py compare the algorithms in memory. Here reading,
writing and startup count too, which is what someone replacing a command sees.
The Rust program is zlib-rs behind flate2. libdeflate-gzip and Apple's gzip
are tools. Levels do not mean the same in every library, so read each time
together with the size that the report gives as the answer. A half starts once
flate has the function it needs."""
import gzip
import random

from corpus import get
from harness import HERE, Case
import hostile

SIZE = {"small": 1 << 20, "full": 15 << 20}
LEVELS = (1, 6, 9)
TOOL = "/opt/homebrew/opt/libdeflate/bin/libdeflate-gzip"


def present(ctx, name):
    return any(f[2] == "flate." + name for f in hostile.Library(ctx.root).functions.values())


def build(ctx):
    for name in ("gzip", "gunzip"):
        if present(ctx, name):
            ctx.vela(HERE / f"programs/archive_{name}.vel", "archive_" + name)
    ctx.rivals("codec")


def part(ctx, name):
    """The start of a corpus, or source files one after another."""
    path = ctx.data / f"archive-{name}-{ctx.scale}"
    if not path.exists():
        whole, size = get(ctx, name), SIZE[ctx.scale]
        if whole.is_dir():
            files = sorted(p for p in whole.rglob("*") if p.is_file())
            random.Random(3).shuffle(files)
            data = b"".join(p.read_bytes() for p in files)[:size]
        else:
            with whole.open("rb") as file:
                data = file.read(size)
        path.write_bytes(data)
    return path


def cases(ctx):
    out = ctx.data / "archive.out"
    for name in ("log", "source", "binary"):
        path = part(ctx, name)
        body = path.read_bytes()
        options = {"bytes": len(body), "native": ("vela", "rust"), "fresh": [out]}

        def packed(data, body=body):
            data = data or out.read_bytes()
            return gzip.decompress(data) == body and len(data)

        def unpacked(data, body=body):
            return (data or out.read_bytes()) == body
        if present(ctx, "gzip"):
            for level in LEVELS:
                yield Case(f"gzip -{level} {name}", {
                    "vela": [ctx.bin / "archive_gzip", level, path, out], "rust": [ctx.bin / "codec", "gzip", level, path, out],
                    "libdeflate-gzip": [TOOL, f"-{level}", "-c", path], "gzip": ["/usr/bin/gzip", f"-{level}", "-c", path]},
                    packed, **options)
        if present(ctx, "gunzip"):
            small = ctx.data / f"archive-{name}-{ctx.scale}.gz"
            if not small.exists():
                small.write_bytes(gzip.compress(body, 6, mtime=0))
            yield Case(f"gunzip {name}", {
                "vela": [ctx.bin / "archive_gunzip", small, out], "rust": [ctx.bin / "codec", "gunzip", small, out],
                "libdeflate-gzip": [TOOL, "-d", "-c", small], "gzip": ["/usr/bin/gzip", "-d", "-c", small]},
                unpacked, **options)
