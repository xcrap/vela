"""Compare the code two Vela compilers emit, apart from failed-check reports.

    python3 -B bench/hot_code.py BASELINE/.build/vela .build/vela

Every .vel file in the repository is an entry on an Apple Silicon Mac. Each is
compiled as assembly for macOS and the freestanding target, then as a complete
program for macOS, Linux and the freestanding target. Programs one compiler
rejects must be rejected by the other. The rest must match line for line once
trap labels, their cold blocks and their constant text are removed. Closures are
compared by order, since a name holds the source offset of its closure. Nothing
is linked, run or timed.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import difflib
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".build", ".git", "node_modules"}
ASM = {"macos": [], "freestanding": ["--no-runtime"]}
BUILD = {
    "macos": [],
    "linux": ["--target", "aarch64-linux-gnu"],
    "freestanding": ["--target", "aarch64-linux-freestanding"],
}
# One shared report per message, up to Vela 0.7.0-dev of December 2026.
SHARED = re.compile(
    r'(?:\.section \.text\.Ltrap\d+,"ax",@progbits\n\.p2align 2\n)?'
    r"(?:Ltrap\d+:\n)+    mov x0, #2\n    adrp x1, (Lstr\d+)\S*\n    add x1, x1, \S+\n"
    r"    mov x2, #\d+\n    bl _?write\n    mov x0, #70\n    bl _?exit\n    brk #0\n")
# One stub per check, the reporter they share, and its constant tables.
STUBS = re.compile(
    r'(?:\.section \.text\.Ltraps,"ax",@progbits\n)?\.p2align 2\nLtraps:\n'
    r"(?:Ltrap\d+:\n    bl Lfault\n)+Lfault:\n.*?\nLfault_operand:\n.*?"
    r"    ldr x0, \[sp, w0, uxtw #3\]\n    ret\n", re.S)
TABLES = re.compile(
    r"\.p2align 2\nLfaults:\n(?:    \.long .*\n)+"
    r"(?:\.p2align 3\nLfault_words:\n(?:    \.quad .*\n)+)?"
    r"Lfault_text:\n(?:    \.byte .*\n)+")
CONSTANTS = re.compile(r'\.section (?:__TEXT,__const|\.rodata(?:\.Lstr\d+|\.Lfaults)?(?:,"a",@progbits)?)\n')


def hot(text):
    """Return the lines outside every failure report, and the reports' count."""
    names = SHARED.findall(text)
    text, shared = SHARED.subn("", text)
    for name in names:
        text, n = re.subn(rf"\.p2align 3\n    \.quad .*\n{name}:\n(?:    \.byte .*\n)+", "", text)
        if n != 1:
            raise ValueError(f"expected one constant {name}, found {n}")
    text, stubs = STUBS.subn("", text)
    text, tables = TABLES.subn("", text)
    if stubs > 1 or stubs != tables:
        raise ValueError(f"found {stubs} stub blocks and {tables} tables")
    text = CONSTANTS.sub("", text)
    if re.search(r"^Ltrap|Lfault", text, re.M):
        raise ValueError("a failure report was not recognized")
    order = {}
    text = re.sub(r"vx_closure\.\d+", lambda m: f"vx_closure.{order.setdefault(m[0], len(order))}", text)
    # clang adds line markers when it hands a file to another assembler.
    lines = re.sub(r"\bLtrap\d+\b", "Ltrap", text).splitlines()
    return [line for line in lines if line and not line.startswith("# ")], shared + stubs


def emit(compiler, entry, options):
    done = subprocess.run([compiler, "asm", entry, *options], cwd=ROOT, capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


class Capture:
    """Stand in for the assemblers, to read what a whole-program build emits."""

    def __init__(self, folder):
        self.folder = folder
        for name in ("as", "clang", "zig"):
            script = folder / name
            script.write_text('#!/bin/sh\nfor f; do case "$f" in *program*.s) cp "$f" "$HOT_CODE_OUT";; esac; done\nexit 1\n')
            script.chmod(0o755)

    def emit(self, compiler, entry, options):
        with tempfile.TemporaryDirectory(dir=self.folder) as work:
            out = Path(work) / "captured"
            # The macOS driver names /usr/bin/clang. Have it call our assembler.
            env = {**os.environ, "HOT_CODE_OUT": str(out), "TMPDIR": work,
                   "PATH": f"{self.folder}:{os.environ['PATH']}",
                   "CCC_OVERRIDE_OPTIONS": f"# +-fno-integrated-as +-B{self.folder}"}
            subprocess.run([compiler, "build", entry, *options, "-o", Path(work) / "exe"],
                           cwd=ROOT, env=env, capture_output=True)
            return out.read_text() if out.exists() else None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("entries", nargs="*", help="default: every .vel file")
    args = parser.parse_args()
    compilers = [args.baseline.resolve(), args.candidate.resolve()]
    entries = args.entries or sorted(
        str(p.relative_to(ROOT)) for p in ROOT.rglob("*.vel")
        if not SKIP.intersection(p.relative_to(ROOT).parts))
    failed = False
    with tempfile.TemporaryDirectory() as folder, ThreadPoolExecutor(4) as pool:
        capture = Capture(Path(folder))
        for kind, run, targets in (("asm", emit, ASM), ("build", capture.emit, BUILD)):
            for target, options in targets.items():
                def compare(entry):
                    old, new = (run(c, entry, options) for c in compilers)
                    if old is None or new is None:
                        return entry, None if old is new else ["only one compiler accepts it"], 0, 0
                    (old, _), (new, reports) = hot(old), hot(new)
                    diff = list(difflib.unified_diff(old, new, "baseline", "candidate", lineterm="", n=1)) if old != new else []
                    return entry, diff, len(new), reports
                same = lines = checked = rejected = 0
                for entry, diff, count, reports in pool.map(compare, entries):
                    if diff is None:
                        rejected += 1
                    elif diff:
                        failed = True
                        print(f"{kind} {target}: {entry} differs", *diff[:20], sep="\n    ")
                    else:
                        same += 1
                        lines += count
                        checked += reports > 0
                print(f"{kind:5} {target:12} {same} programs identical, {checked} with runtime checks, "
                      f"{lines} lines, {rejected} rejected by both")
                if not same:
                    failed = True
                    print(f"{kind} {target}: nothing was compared")
    return failed


if __name__ == "__main__":
    sys.exit(main())
