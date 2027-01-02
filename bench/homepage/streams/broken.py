"""Give every program long malformed documents. None of them may crash.

usage: broken.py DIR TRANSFORMS [--json FILE]

DIR is a finished build.py directory with the controls, filters and small.vel,
and TRANSFORMS one from ../json/build.py. Each document starts like an array of
records, leaves something open and ends in one or two megabytes of one byte. A
loop without an end reads past such a text. Behind a short one it finds other
memory and may still give the right answer, but behind a long one it is more
likely to reach memory that nobody owns. Tests of a kernel beside an unreadable
page are stricter than this one.

Every program first gets valid documents of the same sizes and layouts and has
to answer them correctly. Otherwise it could refuse the others for a reason that
has nothing to do with their end.

Vela has to refuse each malformed document with its own message, without any
output. The report holds what the rivals do, and the pages show it.
"""
import argparse
import contextlib
import functools
import json
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

import build
import controls
import filters
import lock
import run
import small

# simdjson On-Demand finds id, name, age and score only in this order. The record
# filter reads id and status.
READ = [b'"id":7', b'"name":"a"', b'"age":70', b'"score":1']
STATUS = b'"status":500'
LAST = b"{" + b",".join([*READ, STATUS]) + b',"x":'
# What is open at the end, and the byte that follows.
OPEN = {
    "an open record": b"{",
    "a missing value": LAST,
    "an open string": LAST + b'"',
    "an open number": LAST + b"1",
    "an open array": LAST + b"[",
}
BYTES = {"0x01": b"\x01", "spaces": b" ", "quotes": b'"', "backslashes": b"\\", "digits": b"1"}
SIZES = (1 << 20, 2 << 20)
# The record before the open one decides which reader of Vela gets that one:
# one for records that repeat a layout, another once the layouts vary.
BEFORE = {
    "like records": [b"{" + b",".join([*READ, STATUS]) + b"}"] * 40,
    "varied records": [b"{" + b",".join([*READ[:n % 5], STATUS, *READ[n % 5:], *[b'"y":[]'] * (n % 3)]) + b"}" for n in range(40)],
}
SECONDS = 20


def documents(head=b"["):
    """Yield (what is open, the byte, records before, size) and the document."""
    for size in SIZES:
        for before, records in BEFORE.items():
            for opening, start in OPEN.items():
                for name, byte in BYTES.items():
                    yield (opening, name, before, size), head + b",".join([*records, start]) + byte * size


def valid(head=b"["):
    """Yield (records before, size) and a document whose last record ends as it should."""
    for size in SIZES:
        for before, records in BEFORE.items():
            # Half of it is space before a value, the other half is inside a string.
            long = b" " * (size // 2) + b'"' + b"1" * (size // 2) + b'"}'
            yield (before, size), head + b",".join([*records, LAST]) + long + (b"]}" if head.startswith(b"{") else b"]")


def transformed(mode, document):
    """What Python makes of a valid document."""
    found = json.loads(document)
    if mode == "minify":
        return found
    return [{key: row[key] for key in ("id", "name", "score")} for row in found["rows"] if row["age"] >= 60]


def reads(mode, document, output):
    """Whether a program wrote the right answer. It may spell numbers and strings in its own way."""
    try:
        return json.loads(output) == transformed(mode, document)
    except ValueError:
        return False


@functools.lru_cache(maxsize=2)
def totals(document, hashing):
    return run.expected(document, 1, hashing)


def answers(group, name, document, output):
    """Whether a program gave the right answer for a valid document."""
    if group == "stream":
        return output == totals(document, "parse" not in name)
    if group == "records":
        return output == b"".join(b"%d\n" % row["id"] for row in json.loads(document) if row["status"] >= 500)
    return reads(group, document, output)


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


def execute(command):
    """Return how a program ends, its exit code and its output."""
    try:
        done = subprocess.run(command, capture_output=True, timeout=SECONDS)
    except subprocess.TimeoutExpired:
        return "unfinished", None, b""
    return *ended(done), done.stdout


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


def check(groups, guard=contextlib.nullcontext):
    """Return {group: {program: {outcome: [documents]}}}, the failures of Vela and
    the valid documents that a program did not answer. guard surrounds the runs of one document."""
    found, failed, unread = {}, [], []
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "document"

        def each(table, document):
            path.write_bytes(document)
            with guard():
                ends = {name: execute([str(path) if part == "{file}" else part for part in command]) for name, command in table.items()}
            return ends.items()

        for group, (head, table) in groups.items():
            found[group] = {name: {} for name in table}
            for label, document in valid(head):
                for name, (end, code, output) in each(table, document):
                    if end != "accepted" or not answers(group, name, document, output):
                        unread.append(f"{group} {name}: {end if end != 'accepted' else 'wrong answer'}, exit code {code}, {', '.join(map(str, label))}")
            for label, document in documents(head):
                for name, (end, code, _) in each(table, document):
                    found[group][name].setdefault(end, []).append(label)
                    # Vela exits with 1 after its own message and with 70 after a runtime error.
                    if name.startswith("vela") and (end, code) != ("refused", 1):
                        failed.append(f"{group} {name}: {end}, exit code {code}, {', '.join(map(str, label))}")
    return found, failed, unread


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("transforms", type=Path)
    ap.add_argument("--json", type=Path, help="write a report for the pages")
    args = ap.parse_args()
    if args.json and args.json.exists():
        ap.error("use a fresh report path")
    table = programs(args.out.resolve(), args.transforms.resolve())
    result, wrong, unread = check(table, lock.exclusive)
    for group, rows in result.items():
        for name, ends in rows.items():
            print(f"{group:8} {name:24}", ", ".join(f"{end}: {len(labels)}" for end, labels in ends.items()), flush=True)
    if args.json:
        args.json.write_text(json.dumps({
            "documents": sum(1 for _ in documents()), "valid": sum(1 for _ in valid()), "seconds": SECONDS,
            "found": result, "failed": wrong, "unread": unread,
            "binaries_sha256": {group: {name: build.digest(Path(command[0])) for name, command in rows.items()}
                                for group, (_, rows) in table.items()}}, indent=1) + "\n")
    if unread:
        print("These programs have to answer the valid documents first:\n" + "\n".join(unread), file=sys.stderr)
    if wrong:
        print("Vela has to refuse every malformed document:\n" + "\n".join(wrong), file=sys.stderr)
    sys.exit(1 if wrong or unread else 0)
