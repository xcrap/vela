"""Generate Blood v0.0.24 CLI fixtures. See the upstream MIT license in ../upstream/LICENSE."""
import hashlib


def numbers(x, y, n):
    # The paired congruential sequences in apps/bdev/bench/cli/corpus.blood.
    for i in range(1, n + 1):
        x = (251 * x + 11) % 32749
        y = (241 * y + 7) % 32719
        yield i, x * 32719 + y


def log(path, count=500000):
    words = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu".split()
    with path.open("w", encoding="ascii") as output:
        for i, (_, r) in enumerate(numbers(7, 11, count)):
            level = ("ERROR", "WARN", "DEBUG")[r % 20] if r % 20 < 3 else "INFO"
            extra = " NEEDLE_A" if i % 997 == 0 else ""
            output.write(f"2026-12-10T12:{(i // 60) % 60:02d}:{i % 60:02d}Z level={level} "
                         f"svc=svc-{r % 32:02d} host=node-{r % 128:03d} req={i % 10000000:07d} "
                         f"ms={r % 900 + 1:03d} trace={r:08x} msg={words[r % 12]}{extra}\n")


def events(path):
    levels = ("info", "warn", "error", "debug")
    with path.open("w", encoding="ascii") as output:
        output.write("[")
        for i, r in numbers(23, 17, 100000):
            status = 200 if r % 5 else 404 if r % 10 else 500
            if i > 1:
                output.write(",")
            output.write('{"id":%d,"level":"%s","status":%d,"ms":%d,"user":"u%05d",'
                         '"path":"/api/v1/items/%d","shard":%d,"ok":%s,"message":"request %d completed"}'
                         % (i, levels[r % 4], status, r % 900 + 1, r % 99999,
                            r % 5000, r % 64, "true" if status == 200 else "false", i))
        output.write("]\n")


def table(path):
    regions = ("us-east", "us-west", "eu-west", "eu-central", "ap-south")
    with path.open("w", encoding="ascii") as output:
        for i, r in numbers(41, 29, 500000):
            status = 200 if r % 10 else 500
            output.write(f"{i}\t{regions[r % 5]}\t{r % 100000}\t{r % 2000}\t{status}\n")


def folder(root):
    extensions = ["log"] * 4 + ["txt"] * 3 + ["blood"] * 2 + ["json"]
    for d in range(100):
        directory = root / f"d{d:02d}"
        directory.mkdir(parents=True)
        for f in range(100):
            i = d * 100 + f
            body = f"alpha beta gamma delta {i}\n" if i % 37 else f"alpha beta gamma\nNEEDLE_A file {i}\n"
            (directory / f"file_{f:03d}.{extensions[i % 10]}").write_text(body)


def source(root):
    # A generated tree with roughly the file count and byte volume of the
    # compiler. The optional --source-dir runs on a real source tree instead.
    for i, r in numbers(31, 47, 2315):
        directory = root / f"pkg{i % 80:02d}"
        directory.mkdir(parents=True, exist_ok=True)
        lines = []
        for j in range(64 + r % 1500):
            if i % 3 and j % 128 == 0:
                lines.append(f"pub fn task_{i}_{j}(value: u64) -> u64 {{ return value }}")
            else:
                lines.append(f"    let item_{j} = values[{j % 16}] + {r} // update {i}")
        (directory / f"module{i}.blood").write_text("\n".join(lines))


def generate(root, synthetic_source):
    events(root / "array.json")
    table(root / "rows.tsv")
    log(root / "log50m.txt")
    for filename, digest in {
        "log50m.txt": "5cd8bb327d8124c941add4ff761722957628528ea7ac02b142b62b2ff62663a4",
        "array.json": "5953804a64bacc258fb5e09f4c6d46663cb25acbdb90eca970b05aaf0f0a4edc",
        "rows.tsv": "104747f84fcbf0f2d9f101d50854434ea1bf41c8648735b8bb92fba322ac0a65",
    }.items():
        if hashlib.sha256((root / filename).read_bytes()).hexdigest() != digest:
            raise ValueError(f"{filename} differs from the pinned CLI fixture")
    folder(root / "tree")
    if synthetic_source:
        source(root / "source")
