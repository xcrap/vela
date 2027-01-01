"""Show where a command spends its time, by symbol and by instruction.

usage: pcprofile.py [--top N] [--code N] [--json FILE] -- COMMAND...

Builds pcsample.c, runs the command under the benchmark lock and maps every
sample to the symbols and disassembly of the executable. A stopped thread is
usually reported a few instructions after the one it waited for, so read the
instruction counts as regions, not as exact costs. Use enough passes for a run
of several seconds.
"""
import argparse
import bisect
from collections import Counter
import json
from pathlib import Path
import re
import struct
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent))
import counters
import lock


def symbols(exe):
    """Return sorted (address, name) pairs for the text section.

    Several labels can share an address. Prefer the one that starts a kernel,
    or its samples would count for the function in front of it.
    """
    found = {}
    for line in subprocess.check_output(["nm", "-n", exe], text=True).splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[1] in "tT" and parts[2] != "__mh_execute_header":
            at = int(parts[0], 16)
            if at not in found or parts[2] in KERNELS:
                found[at] = parts[2]
    return sorted(found.items())


# Labels that serve a Vela function, such as .Nfind for scan.find.
KERNELS = {label for folder in ("tools/darwin/native", "packages/vela-json/src/arm64")
           for path in (HERE.parents[1] / folder).glob("*.s")
           for label in re.findall(r"^// hook \w+ (\.\w+)$", path.read_text(), re.M)}


def owners(table):
    """Return the function of every symbol.

    Local labels of compiled Vela code and of its kernels start with a dot. A
    kernel begins at the label that its hook comment names.
    """
    result, current = [], "(start)"
    for _, name in table:
        if not name.startswith(".") or name in KERNELS:
            current = name
        result.append(current)
    return result


def disassembly(exe):
    text = subprocess.check_output(["otool", "-tV", exe], text=True)
    return {int(m[1], 16): m[2].replace("\t", " ").strip()
            for m in re.finditer(r"^([0-9a-f]{16})\t(.*)$", text, re.M)}


def sample(command, timeout=120):
    with tempfile.TemporaryDirectory() as d:
        library, data = Path(d) / "pcsample.dylib", Path(d) / "samples"
        subprocess.run(["clang", "-O2", "-Wall", "-Wextra", "-dynamiclib", HERE / "pcsample.c", "-o", library],
                       check=True)
        with lock.exclusive():
            status, stdout, stderr, usage = counters.measure(
                command, timeout, env={"DYLD_INSERT_LIBRARIES": str(library), "PCSAMPLE_OUT": str(data)})
        if status:
            raise SystemExit(f"the command failed with {status}: {stderr[-400:].decode('utf-8', 'replace')}")
        raw = data.read_bytes()
    slide, used = struct.unpack_from("<QQ", raw)
    return [pc - slide for pc in struct.unpack_from(f"<{used}Q", raw, 16)], usage


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--top", type=int, default=25, help="symbols to list")
    ap.add_argument("--code", type=int, default=0, help="hottest symbols to disassemble with sample shares")
    ap.add_argument("--json", type=Path)
    ap.add_argument("command", nargs="+")
    args = ap.parse_args()
    exe = args.command[0]
    table, code = symbols(exe), disassembly(exe)
    starts = [a for a, _ in table]
    pcs, usage = sample(args.command)
    hits = Counter(pcs)
    names, functions, owner = Counter(), Counter(), owners(table)
    for pc, n in hits.items():
        at = bisect.bisect_right(starts, pc) - 1
        known = pc in code and at >= 0
        names[table[at][1] if known else "(system)"] += n
        functions[owner[at] if known else "(system)"] += n
    total = len(pcs)
    print(f"{total} samples, {usage['cycles'] / 1e6:.0f}M cycles, {usage['instructions'] / 1e6:.0f}M instructions, "
          f"IPC {usage['instructions'] / usage['cycles']:.2f}, {usage['p_cycles'] / usage['cycles']:.0%} on performance cores")
    inside = {name: owner[i] for i, (_, name) in reversed(list(enumerate(table)))}
    for title, counts in ("functions", functions), ("labels", names):
        if title == "labels" and names == functions:
            continue
        print(title)
        for name, n in counts.most_common(args.top):
            place = f" in {inside[name]}" if title == "labels" and inside.get(name, name) != name else ""
            print(f"{n / total:7.1%}  {n / total * usage['cycles'] / 1e6:9.1f}M cycles  {name}{place}")
    for name, _ in [x for x in names.most_common() if x[0] != "(system)"][:args.code]:
        at = next(i for i, (_, s) in enumerate(table) if s == name)
        end = starts[at + 1] if at + 1 < len(starts) else 1 << 64
        print(f"\n{name}")
        for address in sorted(a for a in code if starts[at] <= a < end):
            share = hits[address] / total
            print(f"{share:7.2%}  {address:x}  {code[address]}" if share else f"{'':7}  {address:x}  {code[address]}")
    if args.json:
        args.json.write_text(json.dumps({"usage": usage, "samples": total, "functions": functions.most_common(),
                                         "symbols": names.most_common()}, indent=2) + "\n")


if __name__ == "__main__":
    main()
