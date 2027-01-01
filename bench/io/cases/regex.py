"""Search a 50 MB log for a regular expression. Print the lines that match,
print each match, or count the matches.

Vela reads 1 MiB at a time and Rust 256 KiB, each in one thread. Blood's bgrep
comes from its own tools and uses its regex package. ripgrep and BSD grep are
tools. BSD grep only prints lines here."""
import os
from pathlib import Path
import re
import shutil
import sys

from harness import Case, HERE, ROOT

sys.path.insert(0, str(ROOT / "bench/homepage"))
import full  # noqa: E402

PATTERNS = {
    "homepage": r"svc-(0[0-9]|1[0-5]).*ms=[89][0-9]{2}",
    "rare literal": r"NEEDLE_A",
    "rare alternation": r"panicked|segfault|deadlock|NEEDLE_A",
    "common alternation": r"ERROR|WARN|NEEDLE_A",
    "classes without a literal": r"[0-9]{4}[a-f]{3}[0-9]{1}",
    "anchored": r"^2026-12-10T12:3[0-9]:.*msg=mu$",
    "every byte": r"[a-z]+=[a-z0-9]*[a-f]{6}[a-z0-9]* [a-z]+=[a-z]*ta",
}
LINES = {"small": 20_000, "full": 500_000}
ENV = {"LC_ALL": "C", "BGREP_NO_CACHE": "1", "RIPGREP_CONFIG_PATH": ""}
RUST = HERE / "programs/regex_rust"


def blood_tools():
    for base in (os.environ.get("BLOOD_HOMEPAGE_BIN"), ROOT / ".build/homepage-blood/bin",
                 ROOT.parents[1] / "homepage-blood/bin"):
        if base and (Path(base) / "bgrep").exists():
            return Path(base)


def build(ctx):
    log = ctx.data / f"regex-{ctx.scale}.log"
    if not log.exists():
        partial = log.with_suffix(".partial")
        full.log(partial, LINES[ctx.scale])
        partial.replace(log)
    ctx.vela(HERE / "programs/regex_lines.vel", "regex_vela")
    if not getattr(ctx, "only_vela", False):
        target = ROOT / ".build/regex-cargo"
        ctx.run("cargo", "build", "--release", "--offline", "--quiet", cwd=RUST,
                env=dict(ctx.env, CARGO_TARGET_DIR=str(target), RUSTFLAGS="-C target-cpu=native"))
        shutil.copy2(target / "release/regex-lines", ctx.bin / "regex_rust")


def cases(ctx):
    log = ctx.data / f"regex-{ctx.scale}.log"
    data = log.read_bytes()
    tools = blood_tools()
    for name, pattern in PATTERNS.items():
        search = re.compile(pattern.encode()).search
        expect = b"".join(line + b"\n" for line in data.splitlines() if search(line))
        commands = {"vela": [ctx.bin / "regex_vela", log, pattern], "rust": [ctx.bin / "regex_rust", log, pattern]}
        if tools:
            commands["blood"] = [tools / "bgrep", "-j1", pattern, log]
        if shutil.which("rg"):
            commands["ripgrep"] = [shutil.which("rg"), "-j1", "-N", "--no-unicode", pattern, log]
        commands["BSD grep"] = ["/usr/bin/grep", "-E", pattern, log]
        yield Case("regex " + name, commands, expect, bytes=len(data), native=("vela", "rust", "blood"),
                   env=ENV)
        found = [m.group() for m in re.finditer(pattern.encode(), data, re.M)]
        for kind, mode, flag, expect in (
                ("matches", "matches", "-o", b"".join(m + b"\n" for m in found)),
                ("count", "total", "--count-matches", b"%d\n" % len(found))):
            commands = {"vela": [ctx.bin / "regex_vela", log, pattern, mode],
                        "rust": [ctx.bin / "regex_rust", log, pattern, mode]}
            if tools:
                commands["blood"] = [tools / "bgrep", "-j1", flag, pattern, log]
            if shutil.which("rg"):
                commands["ripgrep"] = [shutil.which("rg"), "-j1", "-N", "--no-unicode", flag, pattern, log]
            yield Case(f"regex {kind} {name}", commands, expect, bytes=len(data), native=("vela", "rust", "blood"),
                       env=ENV)
