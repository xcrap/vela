"""Deterministic inputs shared by every area. Nothing is downloaded.

  from corpus import get
  path = get(ctx, "log")        a file or folder under ctx.data, for ctx.scale

Each corpus is generated once, moved into place whole and compared with the
pinned SHA-256 on every use. Run this file to build and verify all of them.

  tree     many small files, one in 37 holding NEEDLE_A
  source   nested code with long lines, CRLF, UTF-8, empty, hidden and binary files
  log      service log lines, from the homepage generator
  tsv      five columns, the third an integer
  json     one array of flat objects
  binary   tables, padding, text and repeated records, as in an executable
  random   incompressible bytes"""
import hashlib
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "homepage"))
import full  # noqa: E402

# Files for trees, records for the rest, megabytes for binary and random.
SIZES = {"small": {"tree": 400, "source": 120, "log": 20_000, "tsv": 20_000, "json": 5_000, "binary": 2, "random": 1},
         "full": {"tree": 10_000, "source": 2_400, "log": 2_500_000, "tsv": 2_500_000, "json": 500_000,
                  "binary": 128, "random": 64}}
PINS = {
    ("small", "tree"): "f42a964629868559b0b6ba746d780029f5c04e626c53b50ab6a354e843932b5a",
    ("small", "source"): "23d9d75b16acb83d1b9248fd0cfd61156e14415e776bf9668478a374f978dd17",
    ("small", "log"): "9562c65b5564cecc345c9921a1745046d8958bc6b4ebf8c0d551168115174c28",
    ("small", "tsv"): "e9b60974a3a3fe8b0a79019695a3295c607b01e7025c55314e36a983641916f0",
    ("small", "json"): "836cc9bed2ad3109302b5b41ba84da576788e0dfb1e623288453f60add2cc7ef",
    ("small", "binary"): "1fc8158fd4c1083f2cca59c52a6087ab2f0e0ddf617166533d47875da92d22aa",
    ("small", "random"): "0092c60ca17c79e62db38ee4483f12baad90ffab87d9a0b95c2d2a86befabb8c",
    ("full", "tree"): "bb1a57f5a915c80aa31082a89f273e01e1e6ccf2e76cb8cc12e57ac3d9c3702e",
    ("full", "source"): "26a8c51ec62012a2334daf841f3bded43a1544c2968284774e745285b14b5ee2",
    ("full", "log"): "c19ec492691e1ca1645512d019546f9d12239a1d895bd08e8a03fcd87c368cf3",
    ("full", "tsv"): "d9efc44dc82db8923e2ca7bc1e86abc8d6420fdf0f6bc1c484d54665355d1990",
    ("full", "json"): "5be33db8ffb35c27798c7afe67ccfe0cf912e983c2499fc2b9d6522ccf47b908",
    ("full", "binary"): "c3992ecccd781552797f6318342d10cc27f7a4f099397d313ece74bdb3807679",
    ("full", "random"): "8c86f64775ae2beec4f88903d8d37e38e52160ba3f86f77b2eb7ca7aa8f60f20",
}


def stream(label, size):
    """Random bytes fixed by the SHAKE-256 standard rather than by Python."""
    return hashlib.shake_256(f"vela corpus {label}".encode()).digest(size)


def tree(root, count):
    endings = ["log"] * 4 + ["txt"] * 3 + ["vel"] * 2 + ["json"]
    for i in range(count):
        folder = root / f"d{i // 100:03d}"
        if i % 100 == 0:
            folder.mkdir()
        body = f"alpha beta gamma delta {i}\n" if i % 37 else f"alpha beta gamma\nNEEDLE_A file {i}\n"
        (folder / f"file_{i % 100:03d}.{endings[i % 10]}").write_text(body)


def source(root, count):
    for i, r in full.numbers(31, 47, count):
        folder = root / f"pkg{i % 40:02d}"
        for level in range(i % 4):
            folder /= ("core", "text", "deep")[level]
        folder.mkdir(parents=True, exist_ok=True)
        lines = []
        for j in range(20 + r % 900):
            pick = (r + 7919 * j) % 97
            if pick == 0 and i % 3:
                lines.append(f"pub fn task_{i}_{j}(value: u64) -> u64 {{ return value + {j} }}")
            elif pick == 1:
                lines.append("")
            elif pick == 2:
                lines.append(f"    // Nota {j}: não é ação, só texto. 速度 {r % 100}")
            elif pick == 3:
                lines.append(f"    const TABLE_{j} = [" + ", ".join(str((r + k) % 251) for k in range(r % 120)) + "]")
            else:
                lines.append(f"    let item_{j} = values[{pick}] * {r % 1000} + offset_{j % 7}")
        joint = "\r\n" if i % 50 == 0 else "\n"
        (folder / f"module_{i}.{('vel', 'rs', 'c')[i % 3]}").write_bytes(
            (joint.join(lines) + (joint if i % 5 else "")).encode())
    (root / "empty.vel").write_bytes(b"")
    (root / "needle_at_end.vel").write_bytes(b"no newline after pub fn")
    (root / "one_long_line.json").write_bytes(b"[" + b"12345," * 60_000 + b"0]")
    (root / "image.bin").write_bytes(b"\x89PNG\r\n\x1a\n\0pub fn" + stream("image", 50_000))
    (root / ".hidden").mkdir()
    (root / ".hidden" / "kept.vel").write_bytes(b"pub fn hidden() {}\n")


def log(path, count):
    full.log(path, count)


def tsv(path, count):
    regions = ("us-east", "us-west", "eu-west", "eu-central", "ap-south")
    with path.open("w", encoding="ascii", buffering=1 << 20) as out:
        for i, r in full.numbers(41, 29, count):
            out.write(f"{i}\t{regions[r % 5]}\t{r % 100000}\t{r % 2000}\t{200 if r % 10 else 500}\n")


def json(path, count):
    levels = ("info", "warn", "error", "debug")
    with path.open("w", encoding="utf-8", buffering=1 << 20) as out:
        out.write("[")
        for i, r in full.numbers(23, 17, count):
            status = 200 if r % 5 else 404 if r % 10 else 500
            out.write(f'{"," if i > 1 else ""}{{"id":{i},"level":"{levels[r % 4]}","status":{status},"ms":{r % 900 + 1},'
                      f'"user":"u{r % 99999:05d}","path":"/api/v1/items/{r % 5000}","message":"pedido {i} concluído"}}')
        out.write("]\n")


def binary(path, megabytes):
    noise = stream("binary", 1 << 20)
    words = b"_start\0_main\0error: cannot open %s\n\0warning\0__TEXT\0__DATA\0readFile\0writeBlob\0level=INFO\0"
    with path.open("wb") as out:
        for m in range(megabytes):
            # A quarter each of a rising table, near repeats, text and padding, then noise.
            table = b"".join((m * 4096 + i * 24).to_bytes(4, "little") for i in range(65_536))
            records = bytearray(noise[m:m + 64] * 4096)
            records[::64] = bytes((m + i) & 255 for i in range(4096))
            text = (words * (262_144 // len(words) + 1))[:196_608]
            at = (m * 7919) % (len(noise) - 131_072)
            out.write(table + records + text + bytes(196_608) + noise[at:at + 131_072])


def random(path, megabytes):
    with path.open("wb") as out:
        for m in range(megabytes):
            out.write(stream(f"random {m}", 1 << 20))


MAKERS = {"tree": tree, "source": source, "log": log, "tsv": tsv, "json": json, "binary": binary, "random": random}


def digest(path):
    """SHA-256 of a file, or of sorted relative names and contents."""
    if path.is_file():
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest()
    state = hashlib.sha256()
    names = sorted(Path(folder, f).relative_to(path).as_posix() for folder, _, files in os.walk(path) for f in files)
    for name in names:
        state.update(name.encode() + b"\0" + hashlib.sha256((path / name).read_bytes()).digest())
    return state.hexdigest()


def get(ctx, name, scale=None):
    scale = scale or ctx.scale
    home = Path(ctx.data) / f"corpus-{scale}"
    path = home / name
    if not path.exists():
        home.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=home) as folder:
            made = Path(folder, name)
            if name in ("tree", "source"):
                made.mkdir()
            MAKERS[name](made, SIZES[scale][name])
            check(made, name, scale)
            try:
                made.rename(path)
            except OSError:  # Another run finished first.
                if not path.exists():
                    raise
    check(path, name, scale)
    return path


def check(path, name, scale):
    found = digest(path)
    if PINS.get((scale, name)) != found:
        raise ValueError(f"{scale} {name} has SHA-256 {found}, expected {PINS.get((scale, name))}")


def main():
    from harness import ROOT, Context
    for scale in sys.argv[1:] or SIZES:
        ctx = Context(ROOT / ".build/io-bench", scale)
        for name in MAKERS:
            path = get(ctx, name)
            files = [path] if path.is_file() else [p for p in path.rglob("*") if p.is_file()]
            print(f"{scale:6} {name:7} {len(files):6} files {sum(p.stat().st_size for p in files) / 1e6:9.1f} MB", flush=True)


if __name__ == "__main__":
    main()
