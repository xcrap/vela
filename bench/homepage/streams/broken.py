"""Give every program long malformed documents. None of them may crash.

usage: broken.py DIR TRANSFORMS [--json FILE]

DIR is a finished build.py directory with the controls, filters and small.vel,
and TRANSFORMS one from ../json/build.py. Each document starts like an array of
records, leaves something open and ends in one or two megabytes of one byte. A
loop without an end reads past such a text. Behind a short one it finds other
memory and may still give the right answer, but behind a long one it is more
likely to reach memory that nobody owns. Tests of a kernel beside an unreadable
page are stricter than this one.

Vela has to refuse each document with its own message, without any output. The
report holds what the rivals do, and the pages show it.
"""
import argparse
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

import build
import controls
import filters
import run
import small

# What is open at the end, and the byte that follows.
OPEN = {
    "an open record": b"{",
    "a missing value": b'{"id":7,"status":500,"x":',
    "an open string": b'{"id":7,"status":500,"x":"',
    "an open number": b'{"id":7,"status":500,"x":1',
    "an open array": b'{"id":7,"status":500,"x":[',
}
BYTES = {"0x01": b"\x01", "spaces": b" ", "quotes": b'"', "backslashes": b"\\", "digits": b"1"}
SIZES = (1 << 20, 2 << 20)
# The record before the open one decides which reader of Vela gets that one:
# one for records that repeat a layout, another once the layouts vary.
MEMBERS = [b'"id":7', b'"status":500', b'"age":70', b'"name":"a"', b'"score":1']
BEFORE = {
    "like records": [b"{" + b",".join(MEMBERS) + b"}"] * 40,
    "varied records": [b"{" + b",".join(MEMBERS[n % 5:] + MEMBERS[:n % 5] + [b'"y":[]'] * (n % 3)) + b"}" for n in range(40)],
}
SECONDS = 20


def documents(head=b"["):
    """Yield (what is open, the byte, records before, size) and the document."""
    for size in SIZES:
        for before, records in BEFORE.items():
            for opening, start in OPEN.items():
                for name, byte in BYTES.items():
                    yield (opening, name, before, size), head + b",".join([*records, start]) + byte * size


def transforms():
    """Return the programs of ../json that read a whole document. Its modules have the names of ours."""
    found = subprocess.check_output([sys.executable, "-B", "-c", "import json, run; print(json.dumps(run.PROGRAMS))"],
                                    cwd=build.HERE.parent / "json")
    return {mode: json.loads(found)[mode] for mode in ("filter", "minify")}


def programs(out, folder):
    """Return {group: (start of its documents, {program: command})}. A command has a {file}."""
    streams = {name: [*command, "{file}", "1"] for name, command in {**run.DRIVERS, **small.COMMANDS}.items()}
    for name in ("vela-stream", *(controls.binary("vela", c["vela"]) for c in controls.CONTROLS.values() if "vela" in c)):
        streams[name] = [name, "{file}", "1"]
    groups = {"stream": (b"[", {name: [str(out / exe), *rest] for name, (exe, *rest) in streams.items()}),
              "records": (b"[", {name: [str(out / exe), *rest] for name, (exe, *rest) in filters.COMMANDS.items()})}
    for mode, table in transforms().items():
        groups[mode] = (b'{"rows":[', {name: [str(folder / f"{exe}-transform"), how, "{file}", "1"] for name, (exe, how) in table.items()})
    return groups


def outcome(command):
    """Say how a program ends, with its exit code."""
    try:
        return ended(subprocess.run(command, capture_output=True, timeout=SECONDS))
    except subprocess.TimeoutExpired:
        return "unfinished", None


def ended(done):
    """Describe a finished process."""
    code = done.returncode
    if code == 0:
        return "accepted", code
    # An abort is how Rust and C++ end after an error that nothing handles.
    if code == -signal.SIGABRT:
        return "aborted", code
    if code < 0:
        return "crashed with " + signal.Signals(-code).name, code
    return "refused after output" if done.stdout else "refused", code


def check(groups):
    """Return {group: {program: {outcome: [documents]}}} and the failures of Vela."""
    found, failed = {}, []
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "document"
        for group, (head, table) in groups.items():
            found[group] = {name: {} for name in table}
            for label, document in documents(head):
                path.write_bytes(document)
                for name, command in table.items():
                    command = [str(path) if part == "{file}" else part for part in command]
                    end, code = outcome(command)
                    found[group][name].setdefault(end, []).append(label)
                    # Vela exits with 1 after its own message and with 70 after a runtime error.
                    if name.startswith("vela") and (end, code) != ("refused", 1):
                        failed.append(f"{group} {name}: {end}, exit code {code}, {', '.join(map(str, label))}")
    return found, failed


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("transforms", type=Path)
    ap.add_argument("--json", type=Path, help="write a report for the pages")
    args = ap.parse_args()
    if args.json and args.json.exists():
        ap.error("use a fresh report path")
    table = programs(args.out.resolve(), args.transforms.resolve())
    result, wrong = check(table)
    for group, rows in result.items():
        for name, ends in rows.items():
            print(f"{group:8} {name:24}", ", ".join(f"{end}: {len(labels)}" for end, labels in ends.items()), flush=True)
    if args.json:
        args.json.write_text(json.dumps({
            "documents": sum(1 for _ in documents()), "seconds": SECONDS, "found": result, "failed": wrong,
            "binaries_sha256": {group: {name: build.digest(Path(command[0])) for name, command in rows.items()}
                                for group, (_, rows) in table.items()}}, indent=1) + "\n")
    if wrong:
        sys.exit("Vela has to refuse every document:\n" + "\n".join(wrong))
