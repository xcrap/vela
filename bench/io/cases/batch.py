"""Parallel work over many files: scheduling, ordered delivery and large results.

Every implementation does the same work per file, so the differences come from
file access, scheduling and moving results. Vela uses its adaptive default
and also runs with one worker and with one per performance core. The latter was
its old default. rayon and Blood still use the performance core count, since
using every core took more CPU time and more wall time. On lists with many
small files, keep the six-worker comparisons and include the four-worker
rivals that were fastest on tiny files. Copies also
run in windows of 64 files, which needs less CPU time and more wall time on many
small files, so both forms are rivals."""
import os
from pathlib import Path
import random
import shutil

from harness import Case, performance_cores

HERE = Path(__file__).resolve().parents[1] / "programs"
FEW = 6
SIZES = (1, 4, FEW, 10)
WINDOW = 64
WRAP = (1 << 64) - 1


def with_env(ctx, extra, *argv, **options):
    saved, ctx.env = ctx.env, dict(ctx.env, **extra)
    try:
        ctx.run(*argv, **options)
    finally:
        ctx.env = saved


def build(ctx):
    ctx.vela(HERE / "batch.vel", "batch_vela")
    ctx.vela(HERE.parents[2] / "examples/batch/search.vel", "batch_search")
    if getattr(ctx, "only_vela", False):
        return
    target = ctx.work / "batch-cargo"
    with_env(ctx, dict(CARGO_TARGET_DIR=str(target), RUSTFLAGS="-C target-cpu=native"),
             "cargo", "build", "--release", "--offline", "--locked", "--manifest-path", HERE / "batch-rust/Cargo.toml")
    shutil.copy2(target / "release/batch-rust", ctx.bin / "batch_rust")
    # Blood keeps its store outside the sources.
    home = ctx.work / "blood-batch"
    shutil.rmtree(home, ignore_errors=True)
    shutil.copytree(HERE / "batch-blood", home / "src")
    (home / "home").mkdir()
    ctx.run("git", "-C", home / "src", "init", "--quiet")
    with_env(ctx, dict(HOME=str(home / "home"), BLOOD_DB=str(home / "home/store"),
                       XDG_CACHE_HOME=str(home / "home/cache"), BLOOD_CPU="native"),
             "blood", "build", "batchio.main", "--release", "--opt", "3", "-o", ctx.bin / "batch_blood", cwd=home / "src")


def fixtures(ctx):
    rng = random.Random(9)
    block = bytes(rng.randrange(32, 127) if rng.random() > .02 else 10 for _ in range(1 << 20))
    full = ctx.scale == "full"
    sizes = {"few": [rng.randrange(200, 4097) for _ in range(20)],
             "tiny": [rng.randrange(200, 4097) for _ in range(10_000 if full else 300)],
             "mixed": [rng.randrange(500, 16_000) for _ in range(3000 if full else 100)],
             "large": [1 << 20] * (300 if full else 20)}
    # Three big files next to each other and one in the middle.
    for at in (5, 6, 7, len(sizes["mixed"]) // 2):
        sizes["mixed"][at] = 15 << 20 if full else 2 << 20
    lists = {}
    for name, lengths in sizes.items():
        paths = [ctx.data / "batch" / ctx.scale / name / f"{i % 64:02}" / f"{i}.txt" for i in range(len(lengths))]
        for path, size in zip(paths, lengths):
            if not path.exists() or path.stat().st_size != size:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((block * (size // len(block) + 1))[:size])
        lists[name] = ctx.data / f"batch-{ctx.scale}-{name}.list"
        lists[name].write_text("".join(f"{p}\n" for p in paths))
    return lists


def expected(ctx, mode, file):
    """One worker of the Rust program checks the others. Its copy digest is also
    computed here, so the reference itself does not go unchecked."""
    if mode == "copy":
        total = 0
        for path in file.read_text().splitlines():
            data = Path(path).read_bytes()
            value = len(data) + data[0] + data[len(data) // 2] * 256 + data[-1] * 65536 if data else 0
            total = (total * 31 + value) & WRAP
        return f"{total} 0\n".encode()
    total = 0
    sizes = sum(os.path.getsize(p) for p in file.read_text().splitlines())
    # Paired runs build only Vela. Compute the reference outside the clock.
    if sizes < 8 << 20 or getattr(ctx, "only_vela", False):
        for path in file.read_text().splitlines():
            h = 14_695_981_039_346_656_037
            for c in Path(path).read_bytes():
                h = ((h ^ c) * 1_099_511_628_211) & WRAP
            total = (total * 31 + h) & WRAP
        return f"{total} 0\n".encode()
    return ctx.run(ctx.bin / "batch_rust", "hash", file, "1")


def needle(path):
    """Eight letters or digits from one place in every file above 3 KB."""
    data = path.read_bytes()
    at = next(i for i in range(3000, len(data)) if data[i:i + 8].isalnum())
    return data[at:at + 8]


def same_lines(folder, word):
    """Both print path:line:text. ripgrep's order depends on its threads and
    the Vela example ends with a summary, which must count the same files."""
    want, matching = [], 0
    for path in folder.rglob("*.txt"):
        data = path.read_bytes()
        if word in data:
            matching += 1
            want += [b"%s:%d:%s" % (os.fsencode(path), i, row) for i, row in enumerate(data.split(b"\n"), 1) if word in row]
    want.sort()

    def check(out):
        rows = out.splitlines()
        if rows and rows[-1].endswith(b" files match, 0 unreadable"):
            if int(rows.pop().split()[0]) != matching:
                return False
        return sorted(rows) == want
    return check


def cases(ctx):
    workers = performance_cores()
    vela, rust, blood = (ctx.bin / f"batch_{n}" for n in ("vela", "rust", "blood"))
    fewer = {f"{name} {FEW} workers": program for name, program in (("vela", vela), ("rust", rust), ("blood", blood))}
    four = {"rust 4 workers": rust, "blood 4 workers": blood}
    native = ("vela", "vela one", "vela per core", "blood pool", "blood windows",
              "rust one", "rust rayon", "rust windows", *fewer, *four)
    found = []
    lists = fixtures(ctx)
    for mode, name in (("hash", "few"), ("hash", "tiny"), ("hash", "mixed"), ("copy", "tiny"), ("copy", "large")):
        file = lists[name]
        want = expected(ctx, mode, file)
        size = sum(os.path.getsize(p) for p in file.read_text().splitlines())
        windows = {} if mode == "hash" else {
            "rust windows": [rust, mode, file, workers, WINDOW], "blood windows": [blood, mode, file, workers, WINDOW]}
        commands = {
            "vela": [vela, mode, file, 0], "vela per core": [vela, mode, file, workers],
            "rust rayon": [rust, mode, file, workers],
            "blood pool": [blood, mode, file, workers], "vela one": [vela, mode, file, "1"],
            "rust one": [rust, mode, file, "1"]} | windows
        if name in ("tiny", "mixed"):
            commands.update({n: [program, mode, file, FEW] for n, program in fewer.items()})
            commands.update({n: [program, mode, file, 4] for n, program in four.items()})
        found.append(Case(f"{mode} {name}", commands, want, size, native))
    for name in ("tiny", "mixed"):
        file = lists[name]
        want = expected(ctx, "hash", file)
        for count in SIZES:
            found.append(Case(f"scale {name} {count}", {
                "vela": [vela, "hash", file, count], "rust rayon": [rust, "hash", file, count],
                "blood pool": [blood, "hash", file, count]}, want, 0, native))
    rg = shutil.which("rg", path=ctx.env["PATH"])
    folder = ctx.data / "batch" / ctx.scale / "mixed"
    word = needle(max(folder.rglob("*.txt"), key=lambda p: p.stat().st_size))
    search = [ctx.bin / "batch_search", word.decode(), folder]
    commands = {"vela": search + [0], "vela per core": search + [workers], "vela one": search + ["1"]}
    if rg:
        commands["ripgrep"] = [rg, "-uu", "-a", f"-j{workers}", "--no-heading", "--color=never", "-nF", "-e", word.decode(), folder]
    found.append(Case("search mixed", commands, same_lines(folder, word), 0, native))
    return found
