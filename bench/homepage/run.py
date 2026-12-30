#!/usr/bin/env python3
"""Offline correctness harness for the Blood homepage tasks.

Generates deterministic fixtures, computes expected outputs in Python,
builds the Vela and Rust ports and runs them, plus Blood's own tools when a
directory containing them is given. The default mode reads no clocks.
`--wall PATH` adds descriptive elapsed times, which are never a verdict.
"""
import argparse
import hashlib
import itertools
import json
import os
import platform
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

if __package__:
    from . import full
else:
    import full

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RUST_FLAGS = ["--edition=2021", "-C", "panic=abort", "-C", "opt-level=3", "-C", "target-cpu=native"]
ROWS = ("filter", "column", "source", "folder", "regex")
REGEX = "svc-(0[0-9]|1[0-5]).*ms=[89][0-9]{2}"
RIVALS = {"filter": ("jq", "jaq"), "column": ("mawk", "gawk"), "source": ("rg",),
          "folder": ("rg",), "regex": ("rg", "grep")}
ENV = {"LC_ALL": "C", "BGREP_NO_CACHE": "1", "RIPGREP_CONFIG_PATH": ""}
NEEDLE_SOURCE = "pub fn"
NEEDLE_FOLDER = "NEEDLE_A"
LIMIT = 500


class Rng:
    """64-bit LCG so fixtures do not depend on Python's random module."""
    def __init__(self, seed):
        self.x = seed & 0xFFFFFFFFFFFFFFFF

    def next(self, n):
        self.x = (self.x * 6364136223846793005 + 1442695040888963407) & 0xFFFFFFFFFFFFFFFF
        return (self.x >> 33) % n


def fixture_filter(path, count):
    rng = Rng(1)
    rows = []
    for i in range(count):
        ident = i + 1
        # Boundary statuses around LIMIT appear often.
        status = [499, 500, 501, 200, 404, 503, 599, 100][rng.next(8)]
        name = "user\\\"%d" % rng.next(1000) if rng.next(5) == 0 else "u%d" % i
        meta = '{"status": 999, "tags": ["a", {"id": 7}], "ok": true, "x": null, "f": -1.5e3}'
        parts = ['"id": %d' % ident, '"status": %d' % status, '"name": "%s"' % name, '"meta": %s' % meta]
        if rng.next(2):
            parts.reverse()
        sep = [",", ", ", " ,\n  "][rng.next(3)]
        rows.append("{" + sep.join(parts) + "}")
    path.write_text("[\n" + ",\n".join(rows) + "\n]\n")


def fixture_column(path, count):
    rng = Rng(2)
    out = []
    for i in range(count):
        value = rng.next(1 << 31) if i % 97 else [0, 9, 10, 4294967295][i % 4]
        out.append("k%d\tname %d\t%d\textra\n" % (i, rng.next(50), value))
    path.write_text("".join(out))


def fixture_tree(root, files, needle, seed, word):
    rng = Rng(seed)
    for i in range(files):
        sub = root / ("d%d" % (i % 5)) / ("e%d" % (i % 3))
        sub.mkdir(parents=True, exist_ok=True)
        lines = []
        for j in range(rng.next(60)):
            pick = rng.next(9)
            if pick == 0:
                lines.append("%s %s_%d() {}" % (needle, word, j))
            elif pick == 1:
                lines.append("x %s y %s twice" % (needle, needle))
            elif pick == 2:
                lines.append("")
            else:
                lines.append("let v%d = %d; // %s" % (j, rng.next(10000), word))
        body = "\n".join(lines)
        if rng.next(2):
            body += "\n"
        (sub / ("f%03d.txt" % i)).write_text(body)
    (root / "empty.txt").write_text("")
    (root / "tail.txt").write_text("no newline " + needle)


def generate(data, scale="smoke", source=None):
    if source and (not source.is_dir() or source == data or source in data.parents or data in source.parents):
        raise ValueError("use a separate source directory outside generated data")
    marker = data / ".vela-homepage"
    if data.exists():
        if not marker.is_file() or data.is_symlink():
            raise ValueError(f"{data} is not a harness fixture, choose a fresh --out")
        shutil.rmtree(data)
    data.mkdir(parents=True)
    marker.touch()
    if scale == "full":
        full.generate(data, source is None)
    else:
        fixture_filter(data / "array.json", 3000)
        fixture_column(data / "rows.tsv", 5000)
        full.log(data / "log50m.txt", 2000)
        fixture_tree(data / "tree", 60, NEEDLE_FOLDER, 4, "leaf")
        if source is None:
            fixture_tree(data / "source", 40, NEEDLE_SOURCE, 3, "item")
    if source:
        if any(p.is_symlink() for p in source.rglob("*")):
            raise ValueError("expected a source tree without symbolic links")
        shutil.copytree(source, data / "source")


def fixtures(data):
    # Include file names as well as contents in each directory digest.
    hashes = {}
    for path in sorted(data.iterdir()):
        if path.name.startswith("."):
            continue
        if path.is_file():
            hashes[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
        else:
            h = hashlib.sha256()
            count = 0
            for f in sorted(path.rglob("*")):
                if f.is_file():
                    h.update(f.relative_to(path).as_posix().encode() + b"\0")
                    h.update(hashlib.sha256(f.read_bytes()).digest())
                    count += 1
            hashes[path.name] = {"files": count, "sha256": h.hexdigest()}
    return hashes


def tree_files(root):
    for dirpath, dirs, names in os.walk(root):
        dirs.sort()
        for name in sorted(names):
            yield os.path.join(dirpath, name)


def expected(data, rel):
    """Independent answers, using Python's json and line splitting."""
    out = {}
    doc = json.loads((data / "array.json").read_text())
    out["filter"] = "".join("%d\n" % o["id"] for o in doc if o["status"] >= LIMIT)
    total = sum(int(line.split("\t")[2]) for line in (data / "rows.tsv").read_text().splitlines())
    out["column"] = "%d\n" % (total % (1 << 64))
    expression = re.compile(REGEX.encode("ascii"))
    with (data / "log50m.txt").open("rb") as log:
        out["regex"] = b"".join(line.removesuffix(b"\n") + b"\n" for line in log
                                  if expression.search(line)).decode()
    words, counts = [], []
    for path in tree_files(rel("source")):
        with Path(path).open("rb") as source:
            for n, line in enumerate(source, 1):
                if NEEDLE_SOURCE.encode() in line:
                    words.append("%s:%d:%s\n" % (path, n, line.removesuffix(b"\n").decode()))
    for path in tree_files(rel("tree")):
        hits = sum(NEEDLE_FOLDER.encode() in line for line in Path(path).read_bytes().split(b"\n"))
        if hits:
            counts.append("%s:%d\n" % (path, hits))
    out["source"] = "".join(words)
    out["folder"] = "".join(counts)
    return out


def commands(row, exe, rel):
    return {
        "filter": [exe, "filter", rel("array.json"), str(LIMIT)],
        "column": [exe, "sum", rel("rows.tsv")],
        "source": [exe, "words", rel("source"), NEEDLE_SOURCE],
        "regex": [exe, "regex", rel("log50m.txt"), REGEX],
        "folder": [exe, "count", rel("tree"), NEEDLE_FOLDER],
    }[row]


def blood_commands(row, bin_dir, rel):
    tool = lambda name: str(Path(bin_dir) / name)
    return {
        "filter": [tool("bjq"), "-r", ".[] | select(.status >= %d) | .id" % LIMIT, rel("array.json")],
        "column": [tool("bawk2"), "-F", "\\t", '{s+=$3} END{printf "%.0f\\n", s}', rel("rows.tsv")],
        "source": [tool("bgrep"), "-j1", "-n", NEEDLE_SOURCE, rel("source")],
        "regex": [tool("bgrep"), "-j1", REGEX, rel("log50m.txt")],
        "folder": [tool("bgrep"), "-j1", "-c", NEEDLE_FOLDER, rel("tree")],
    }[row]


def normalize(row, text):
    """Search tools may walk in any order; grep -c style tools may list zero counts."""
    lines = text.removesuffix("\n").split("\n") if text else []
    if row == "folder":
        lines = [l for l in lines if not l.endswith(":0")]
    if row in ("source", "folder"):
        lines = sorted(l[2:] if l.startswith("./") else l for l in lines)
    return lines


def build(out, rows):
    exe = {}
    log = {}
    for name in ("cli", "regex"):
        if not any((row == "regex") == (name == "regex") for row in rows):
            continue
        source = HERE / (name + ".vel")
        dest = out / ("vela-" + name)
        check = subprocess.run([ROOT / "vela", "check", source, "--json"], cwd=ROOT,
                               capture_output=True, text=True)
        if check.returncode or not json.loads(check.stdout).get("ok"):
            log[name] = check.stdout + check.stderr
            continue
        r = subprocess.run([ROOT / "vela", "build", source, "-o", dest], cwd=ROOT,
                           capture_output=True, text=True)
        if r.returncode == 0:
            exe[name] = str(dest)
        else:
            log[name] = r.stdout + r.stderr
    rust = out / "rust-cli"
    rustc = shutil.which("rustc") or shutil.which("rustc", path=str(Path.home() / ".cargo/bin"))
    if rustc:
        r = subprocess.run([rustc, *RUST_FLAGS, str(HERE / "cli.rs"), "-o", str(rust)],
                           capture_output=True, text=True)
        if r.returncode == 0:
            exe["rust"] = str(rust)
        else:
            log["rust"] = r.stdout + r.stderr
    else:
        log["rust"] = "rustc not found"
    versions = {"rustc": subprocess.check_output([rustc, "-V"], text=True).strip() if rustc else None,
                "rust_flags": RUST_FLAGS, "platform": platform.platform(),
                "vela": subprocess.check_output([ROOT / "vela", "--version"], text=True).strip()}
    return exe, log, versions


def run_cmd(cmd, cwd):
    return subprocess.run(cmd, cwd=cwd, env={**os.environ, **ENV}, capture_output=True, timeout=60)


def matches(row, got, want):
    if row in ("source", "folder"):
        return (not got or got.endswith("\n")) and normalize(row, got) == normalize(row, want)
    return got == want


def orders_for(names):
    names = list(names)
    n = len(names)
    if n <= 3:
        return list(itertools.permutations(names))
    # Williams design. Rotate the zig-zag order, and include its reverse
    # for odd n. Each position and ordered pair of neighbors is balanced.
    base = [(j + 1) // 2 if j % 2 else -j // 2 for j in range(n)]
    orders = [tuple(names[(i + j) % n] for j in base) for i in range(n)]
    return orders + [turn[::-1] for turn in orders] if n % 2 else orders


def measure(row, cmds, cwd, want, rounds):
    samples = {name: [] for name in cmds}
    orders = orders_for(cmds)
    order = []
    for r in range(rounds):
        turn = orders[r % len(orders)]
        order.append(turn)
        for name in turn:
            start = time.perf_counter_ns()
            result = run_cmd(cmds[name], cwd)
            elapsed = time.perf_counter_ns() - start
            if result.returncode or not matches(row, result.stdout.decode(), want):
                raise ValueError(f"{name} {row} failed in round {r + 1}, "
                                 f"exit {result.returncode} {result.stderr[-400:]!r}")
            samples[name].append(elapsed / 1e9)
    return {"commands": {name: [Path(cmd[0]).name, *cmd[1:]] for name, cmd in cmds.items()},
            "order": order, "seconds": samples,
            "median": {name: statistics.median(values) for name, values in samples.items()}}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=".build/homepage-run", help="fresh work directory, relative to the Vela root")
    ap.add_argument("--blood-bin", default=os.environ.get("BLOOD_HOMEPAGE_BIN", ""),
                    help="directory with Blood's bjq, bawk2 and bgrep builds")
    ap.add_argument("--rivals", action="store_true", help="check the selected tasks against local tools on PATH")
    ap.add_argument("--baseline", type=Path, help="also check a previous Vela CLI on source and folder")
    ap.add_argument("--json", help="write the correctness report here")
    ap.add_argument("--wall", help="also write descriptive elapsed times here (not a verdict)")
    ap.add_argument("--rounds", "--repeat", type=int, default=12)
    ap.add_argument("--scale", choices=["smoke", "full"], default="smoke")
    ap.add_argument("--source-dir", type=Path, help="copy this source tree instead of generating one")
    ap.add_argument("rows", nargs="*", help="subset of " + ", ".join(ROWS))
    args = ap.parse_args()
    rows = args.rows or list(ROWS)
    if any(r not in ROWS for r in rows):
        ap.error("rows must be among " + ", ".join(ROWS))
    if args.rounds < 1:
        ap.error("rounds must be positive")
    if len(set(rows)) != len(rows):
        ap.error("select each task once")
    outputs = [Path(path).resolve() for path in (args.wall, args.json) if path]
    if len(set(outputs)) != len(outputs) or any(p.exists() for p in outputs):
        ap.error("use distinct new report paths")
    if args.wall and not args.blood_bin:
        ap.error("--wall requires all three implementations, specify --blood-bin")
    out = (ROOT / args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    data = out / "data"
    if any(data in path.parents for path in outputs):
        ap.error("keep reports outside the regenerated data directory")
    for path in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
    try:
        generate(data, args.scale, args.source_dir.resolve() if args.source_dir else None)
    except ValueError as error:
        ap.error(str(error))
    # Run with cwd=out and relative paths so outputs contain no absolute paths.
    rel = lambda name: os.path.join("data", name)
    cwd = str(out)
    prev = os.getcwd()
    os.chdir(cwd)
    try:
        want = expected(data, rel)
    finally:
        os.chdir(prev)

    exe, log, versions = build(out, rows)
    blood_dir = Path(args.blood_bin).resolve() if args.blood_bin else None
    if blood_dir:
        manifest = blood_dir / "build.txt"
        versions["blood"] = manifest.read_text().splitlines() if manifest.is_file() else ["caller-supplied binaries"]

    report = {"environment": ENV, "rows": {}, "build_errors": log, "toolchains": versions,
              "scale": args.scale, "source": "supplied" if args.source_dir else "generated",
              "fixtures": fixtures(data), "binaries_sha256": {}}
    checked = {}
    failed = bool(log)
    for row in rows:
        entry = {"expected_lines": want[row].count("\n"), "expected_bytes": len(want[row].encode()),
                 "expected_sha256": hashlib.sha256(want[row].encode()).hexdigest()}
        checked[row] = {}
        cmds = {}
        if row == "regex":
            if "regex" in exe:
                cmds["vela"] = [exe["regex"], rel("log50m.txt"), REGEX]
        elif "cli" in exe:
            cmds["vela"] = commands(row, exe["cli"], rel)
        if "rust" in exe:
            cmds["rust"] = commands(row, exe["rust"], rel)
        if blood_dir:
            cmds["blood"] = blood_commands(row, blood_dir, rel)
        if args.baseline and row in ("source", "folder"):
            cmds["baseline"] = commands(row, str(args.baseline.resolve()), rel)
        if args.rivals:
            for name in RIVALS[row]:
                binary = shutil.which(name)
                if binary is None:
                    entry[name] = "blocked: missing from PATH"
                    failed = True
                    continue
                binary = os.path.abspath(binary)
                if name not in versions:
                    flags = ["-W", "version"] if name == "mawk" else ["--version"]
                    version = run_cmd([binary, *flags], cwd)
                    versions[name] = (version.stdout + version.stderr).decode().splitlines()[0]
                argv = blood_commands(row, ".", rel)[1:]
                if name == "grep":
                    argv = ["-E", REGEX, rel("log50m.txt")]
                cmds[name] = [binary, *argv]
        for name, cmd in cmds.items():
            path = Path(cmd[0])
            if not path.is_file() or not os.access(path, os.X_OK):
                entry[name] = f"blocked: {path.name} missing or not executable"
                failed = True
                continue
            key = "baseline" if name == "baseline" else path.name
            report["binaries_sha256"][key] = hashlib.sha256(path.read_bytes()).hexdigest()
            result = run_cmd(cmd, cwd)
            got = result.stdout.decode()
            ok = result.returncode == 0 and matches(row, got, want[row])
            if ok:
                entry[name] = "ok" if got == want[row] else "ok (normalized order)"
                checked[row][name] = cmd
            else:
                entry[name] = f"FAIL status={result.returncode} {result.stderr[-400:]!r}"
                failed = True
        if not blood_dir:
            entry["blood"] = "blocked: no --blood-bin or BLOOD_HOMEPAGE_BIN"
        report["rows"][row] = entry
        print(row, " ".join("%s=%s" % (k, v) for k, v in entry.items() if not k.startswith("expected")), flush=True)
    for language, reason in log.items():
        print(f"{language} build failed: {reason}", file=sys.stderr)
    if args.wall and not failed:
        wall = {"descriptive_wall_includes_process_start": True, "rounds": args.rounds,
                "checks": report, "rows": {}}
        for row in rows:
            wall["rows"][row] = measure(row, checked[row], cwd, want[row], args.rounds)
        with Path(args.wall).open("x") as output:
            json.dump(wall, output, indent=1)
            output.write("\n")
    if args.json:
        with Path(args.json).open("x") as output:
            json.dump(report, output, indent=1)
            output.write("\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
