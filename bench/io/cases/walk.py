"""Directory traversal alone, then literal search of source trees.

compiler is the Blood 0.0.24 compiler, 2,315 files and 98 MB. Set
VELA_SOURCE_TREE to use another tree. folder is the 10,000-file corpus of
bench/homepage/full.py. Python computes every answer. Tools may print files in
any order, so lines are sorted before comparison. Only vela and rust_* sort."""
import importlib.util
import os
from pathlib import Path
import shutil
import stat

from harness import ROOT, Case

PROGRAMS = ROOT / "bench/io/programs"


def compiler():
    chosen = os.environ.get("VELA_SOURCE_TREE")
    places = [Path(chosen)] if chosen else [p / ".build/homepage-blood/compiler" for p in (ROOT, *ROOT.parents)]
    return next((p for p in places if p.is_dir()), None)


def blood():
    chosen = os.environ.get("BLOOD_HOMEPAGE_BIN")
    places = [Path(chosen)] if chosen else [p / ".build/homepage-blood/bin" for p in (ROOT, *ROOT.parents)]
    return next((p / "bgrep" for p in places if (p / "bgrep").exists()), None)


def build(ctx):
    folder = ctx.data / "folder"
    if not folder.exists():
        spec = importlib.util.spec_from_file_location("full", ROOT / "bench/homepage/full.py")
        full = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(full)
        partial = ctx.data / "folder.partial"
        shutil.rmtree(partial, ignore_errors=True)
        full.folder(partial)
        partial.rename(folder)
    ctx.vela(PROGRAMS / "walk.vel", "walk")
    ctx.vela(PROGRAMS / "grep.vel", "grep")
    if not ctx.only_vela:
        target = ROOT / ".build/cargo"
        ctx.run("cargo", "build", "--release", "--offline", "--locked", cwd=PROGRAMS / "grep_rust",
                env=dict(ctx.env, CARGO_TARGET_DIR=str(target), RUSTFLAGS="-C target-cpu=native"))
        shutil.copy2(target / "release/grep_rust", ctx.bin / "grep_rust")
        ctx.run("rustc", "--edition=2021", "-C", "opt-level=3", "-C", "target-cpu=native", "-C", "panic=abort",
                ROOT / "bench/homepage/cli.rs", "-o", ctx.bin / "cli_rust")


def regular(root):
    found = []
    for base, folders, names in os.walk(root):
        found += [p for p in (os.path.join(base, n) for n in names) if stat.S_ISREG(os.lstat(p).st_mode)]
    return sorted(found)


def lines(text):
    return sorted(line for line in text.split(b"\n") if line)


def same(expected):
    def check(output):
        found = lines(output)
        if found != expected:
            odd = next((a for a, b in zip(found, expected) if a != b), None)
            raise ValueError(f"{len(found)} lines, expected {len(expected)}, first difference {odd!r}")
        return len(found)
    return check


def answers(paths, needle):
    numbered, counted = [], []
    for path in paths:
        data = Path(path).read_bytes()
        if needle in data:
            hits = [(i, line) for i, line in enumerate(data.split(b"\n"), 1) if needle in line]
            numbered += [b"%s:%d:%s" % (os.fsencode(path), i, line) for i, line in hits]
            counted.append(b"%s:%d" % (os.fsencode(path), len(hits)))
    return lines(b"\n".join(numbered)), lines(b"\n".join(counted))


def cases(ctx):
    b, rg, found = ctx.bin, ["rg", "--no-ignore", "--hidden"], []
    bgrep = blood()
    for name, root in (("compiler", compiler()), ("folder", ctx.data / "folder")):
        if root is None:
            continue
        paths = regular(root)
        size = sum(os.path.getsize(p) for p in paths)
        listing = lines("\n".join(paths).encode())
        commands = {"vela_files": [b / "walk", "files", root], "vela_walk": [b / "walk", "visit", root],
                    "rust_readdir": [b / "grep_rust", "--files", root], "ripgrep_1": [*rg, "-j1", "--files", root],
                    "bsd_find": ["/usr/bin/find", root, "-type", "f"]}
        if bgrep:
            commands["bgrep_files"] = [bgrep, "-j1", "--files", root]
        found.append(Case("walk " + name, commands, same(listing), stdout_only=True,
                          native=("vela_files", "vela_walk", "rust_readdir", "bgrep_files")))
        for label, needle, counts in (("search", "pub fn", False), ("absent", "zzqqz", False), ("count", "NEEDLE_A", True)):
            if (name == "compiler") == counts:
                continue
            numbered, counted = answers(paths, needle.encode())
            flag, mode = ("-c", "count") if counts else ("-n", "words")
            commands = {"vela": [b / "grep", flag, needle, root], "rust_memchr": [b / "grep_rust", flag, needle, root],
                        "rust_repository": [b / "cli_rust", mode, root, needle],
                        "ripgrep_1": [*rg, "-j1", flag, "-F", needle, root], "ripgrep": [*rg, flag, "-F", needle, root],
                        "bsd_grep": ["/usr/bin/grep", "-rF", flag, needle, root]}
            if bgrep:
                commands["blood_bgrep_1"] = [bgrep, "-j1", flag, needle, root]
            expect = same(counted if counts else numbered)
            if counts:  # BSD grep also prints files without a match.
                expect = (lambda check: lambda out: check(b"\n".join(x for x in out.split(b"\n") if not x.endswith(b":0"))))(expect)
            status = 1 if not numbered else 0
            if status:  # The repository's program always exits with zero.
                del commands["rust_repository"]
            found.append(Case(f"{label} {name}", commands, expect, size, status=status, stdout_only=True,
                              native=("vela", "rust_memchr", "rust_repository", "blood_bgrep_1")))
    return found
