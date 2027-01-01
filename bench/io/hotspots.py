"""Show where a Vela program spends its time, grouped by kind of work.

  hotspots.py PROGRAM.vel ARGUMENT...

Repeats the program's main in one process, so short runs can be sampled and
startup is left out, then reads Apple's sample(1). Sibling modules are copied
along. Shares of one-millisecond samples help to choose work. They are not
timings, so this takes no lock and its numbers never support a claim. Two
things differ from a real run: garbage of earlier repeats can be collected in
later ones, and a busy machine inflates whatever waits for the disk."""
import argparse
import bisect
from collections import Counter
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import ROOT  # noqa: E402

# The first match names the group. Symbols are those of the hosted runtime.
GROUPS = (
    ("open and close", r"^_*(openat?|close)(_nocancel|\$|$)|__open|__close"),
    ("read", r"^_*p?read(_nocancel|$)|__read"),
    ("stat", r"stat(at)?(64)?$"),
    ("list folders", r"getdirentries|getattrlist|readdir|opendir"),
    ("write output", r"^_*write(_nocancel|$)|__write"),
    ("map memory", r"mmap|munmap|madvise|vm_|mach_"),
    ("copy or clear", r"memmove|memcpy|memset|bzero|Kcopy|Kzero|copyBytes"),
    ("collect", r"collect|mark|sweep|Agc|Ascan|trace"),
    ("allocate", r"alloc|vc_bytes|vc_string|Kstring|arena|\.?A[a-z]+|heap"),
    ("strings and numbers", r"vc_(plus|text|join|slice|as_text|equal)|scan_core|Utext|Vowned|Kvalidate|utf8"),
)


def group(symbol):
    return next((name for name, pattern in GROUPS if re.search(pattern, symbol)), "the program itself")


def repeat(source, count):
    """The same program with its main run many times over."""
    text, changed = re.subn(r"^fn main\(\) \{(.*?)^\}", lambda m: "fn profileOnce() -> Result {" + m[1] +
                            '    return success("")\n}', source, count=1, flags=re.M | re.S)
    if not changed:
        raise SystemExit("expected fn main() { at the start of a line")
    return text + f"\nfn main() {{\n    for i in 0..{count} {{\n        r = profileOnce()\n" \
                  "        if !r.ok { fail(r.error) }\n    }\n}\n"


def functions(binary):
    """Sorted (address, name) of functions, without the labels inside them."""
    listed = subprocess.run(["/usr/bin/nm", "-n", str(binary)], capture_output=True, text=True, check=True).stdout
    found = [(int(m[1], 16), m[2]) for m in re.finditer(r"^([0-9a-f]+) [tT] (\S+)$", listed, re.M)]
    return [(at, name) for at, name in found if not re.match(r"\.?L(core|repeat)?\d+$", name)]


def leaves(report, table):
    """Self samples per symbol. sample(1) names every local label, and calls many
    of them deduplicated, so addresses of the program are looked up in nm's table."""
    load = re.search(r"^Load Address: +0x([0-9a-f]+)", report, re.M)
    if not load or "Call graph:" not in report:
        raise SystemExit("sample gave no result")
    load, starts = int(load[1], 16), [at for at, _ in table]
    found, open_nodes = Counter(), []

    def close(depth):
        while open_nodes and open_nodes[-1][0] >= depth:
            _, name, own = open_nodes.pop()
            found[name] += own
    for line in report.split("Call graph:", 1)[1].split("\n\n", 1)[0].split("\n"):
        m = re.match(r"([ +!:|]*)(\d+) (\S+)(?:  \(in ([^)]*)\)(?:.*?\[0x([0-9a-f]+))?)?", line)
        if not m:
            continue
        depth, count, name = len(m[1]), int(m[2]), m[3]
        if m[5]:
            i = bisect.bisect_right(starts, int(m[5], 16) - load + 0x100000000) - 1
            if 0 <= i < len(table) - 1:
                name = table[i][1]
        close(depth)
        if open_nodes:
            open_nodes[-1][2] -= count
        open_nodes.append([depth, name, count])
    close(0)
    return Counter({k: v for k, v in found.items() if v > 0})


def profile(program, arguments, seconds):
    program = Path(program).resolve()
    with tempfile.TemporaryDirectory(dir=ROOT / ".build") as folder:
        copy = Path(folder)
        for path in program.parent.glob("*.vel"):
            shutil.copy2(path, copy)
        (copy / program.name).write_text(repeat(program.read_text(), 1_000_000))
        target = copy / "profiled"
        subprocess.run([ROOT / "vela", "build", copy / program.name, "-o", target], cwd=ROOT, check=True,
                       stderr=subprocess.DEVNULL)
        child = subprocess.Popen([target, *arguments], stdout=subprocess.DEVNULL)
        try:
            time.sleep(.3)
            if child.poll() is not None:
                raise SystemExit(f"the program stopped early with status {child.returncode}")
            report = subprocess.run(["/usr/bin/sample", str(child.pid), str(seconds), "1", "-mayDie"],
                                    capture_output=True, text=True).stdout
        finally:
            child.kill()
            child.wait()
        return leaves(report, functions(target))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("program")
    parser.add_argument("arguments", nargs=argparse.REMAINDER)
    parser.add_argument("--seconds", type=int, default=3)
    args = parser.parse_args()
    found = profile(args.program, args.arguments, args.seconds)
    total = sum(found.values())
    groups = Counter()
    for symbol, count in found.items():
        groups[group(symbol)] += count
    for name, count in groups.most_common():
        print(f"{100 * count / total:5.1f}%  {name}")
        for symbol, n in found.most_common():
            if group(symbol) == name and n >= total / 100:
                print(f"         {100 * n / total:5.1f}%  {symbol}")


if __name__ == "__main__":
    main()
