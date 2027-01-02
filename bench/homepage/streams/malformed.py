"""Give the programs of ../json that read a document ten short malformed ones.

usage: malformed.py TRANSFORMS FOLDER

TRANSFORMS is the directory of ../json/build.py that holds the programs, and
FOLDER has the two reports of their timed runs. The programs have to be the ones
in these reports. The result goes to FOLDER/malformed.json, for pages.py.

The documents have the mistakes that filters.py uses, in records with the fields
that the transforms read. Most mistakes are in a field that nobody asks for.
Every program first gets a valid document with the same layout. One that refuses
it, or writes something else than Python expects, was called the wrong way or
cannot read the layout. Then its other results mean nothing.

Nothing is timed. The benchmark lock only keeps these processes out of the
measurements of others.
"""
import argparse
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import broken
import build
import filters
import lock

# simdjson On-Demand finds the fields only in this order, which is the one of the timed records.
MEMBERS = b'"name":"a","age":70,"score":1.5'
HEAD, TAIL = b'{"rows":[', b"]}"
# The right way to write what the malformed records get wrong.
GOOD = [b"1.2e+3", b"0.1", b"1.0", rb'"a\tb"', rb'"\\q"', rb'"\u12a4"', '"é"'.encode(), b"1"]
# For one process, and for all of them together.
SECONDS, TOTAL = 5, 50
# Do not start if the lock was busy for longer, since the quiet moment for this is over by then.
PATIENCE = 60


def valid():
    records = [b'{"id":1,' + MEMBERS + b',"x":' + value + b"}" for value in GOOD]
    return HEAD + b",".join(records * 10) + TAIL


def documents():
    return filters.malformed(MEMBERS, HEAD, TAIL)


def expected(mode, document):
    """What Python makes of a valid document."""
    found = json.loads(document)
    if mode == "minify":
        return found
    return [{key: row[key] for key in ("id", "name", "score")} for row in found["rows"] if row["age"] >= 60]


def reads(mode, document, output):
    """Whether a program wrote the right answer. It may spell numbers and strings in its own way."""
    try:
        return json.loads(output) == expected(mode, document)
    except ValueError:
        return False


def check(table, seconds=SECONDS, total=TOTAL):
    """Run {mode: {program: command}} and return {mode: {program: {"valid": outcome, "found": {document: outcome}}}}."""
    end = time.monotonic() + total

    def start(command, document):
        path.write_bytes(document)
        left = min(seconds, end - time.monotonic())
        if left <= 0:
            return "not run", b""
        try:
            done = subprocess.run([str(path) if part == "{file}" else part for part in command], capture_output=True, timeout=left)
        except subprocess.TimeoutExpired:
            return "unfinished", b""
        return broken.ended(done)[0], done.stdout

    result = {}
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "document"
        for mode, programs in table.items():
            result[mode] = {}
            for name, command in programs.items():
                how, output = start(command, valid())
                if how == "accepted" and not reads(mode, valid(), output):
                    how = "wrong output"
                result[mode][name] = {"valid": how, "found": {label: start(command, text)[0] for label, text in documents().items()}}
    return result


def problems(result):
    """What makes a result useless, and what is a mistake of Vela."""
    wrong = []
    for mode, programs in result.items():
        for name, row in programs.items():
            if row["valid"] != "accepted":
                wrong.append(f"{mode} {name}: the valid document was {row['valid']}")
            wrong += [f"{mode} {name}: {label} was {how}" for label, how in row["found"].items()
                      if how == "not run" or name == "vela" and how != "refused"]
    return wrong


def timed(folder):
    """The hashes of the programs in both timed runs."""
    one, two = (json.loads((folder / f"transforms-{n}.json").read_text())["binaries_sha256"] for n in ("one", "two"))
    if one != two:
        raise ValueError("the timed runs used different programs")
    return one


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("transforms", type=Path)
    ap.add_argument("folder", type=Path)
    args = ap.parse_args()
    target = args.folder / "malformed.json"
    if target.exists():
        ap.error(f"{target} exists")
    table = broken.programs(args.transforms, args.transforms.resolve())
    table = {mode: table[mode][1] for mode in ("filter", "minify")}
    hashes = {mode: {name: build.digest(Path(command[0])) for name, command in rows.items()} for mode, rows in table.items()}
    known = timed(args.folder)
    if other := [name for rows in hashes.values() for name, digest in rows.items() if known.get(name) != digest]:
        sys.exit("not the programs of the timed runs: " + ", ".join(other))
    with lock.exclusive():
        if lock.waited > PATIENCE:
            sys.exit(f"not started, because the lock was busy for {lock.waited:.0f} s")
        started, before = datetime.datetime.now(datetime.timezone.utc), time.monotonic()
        result = check(table)
        took = time.monotonic() - before
    for mode, rows in result.items():
        for name, row in rows.items():
            row["sha256"] = hashes[mode][name]
            ends = {}
            for label, how in row["found"].items():
                ends.setdefault(how, []).append(label)
            print(f"{mode:6} {name:24} valid: {row['valid']};", "; ".join(
                f"{how}: {len(labels)}" + ("" if how == "refused" else f" ({', '.join(labels)})") for how, labels in ends.items()))
    target.write_text(json.dumps({
        "started": started.isoformat(timespec="seconds"), "took_s": round(took, 2), "waited_s": round(lock.waited, 2), "seconds": SECONDS,
        "valid_sha256": hashlib.sha256(valid()).hexdigest(),
        "documents_sha256": {label: hashlib.sha256(text).hexdigest() for label, text in documents().items()},
        "programs": result}, indent=1) + "\n")
    print(f"{took:.1f} s under the lock, after waiting {lock.waited:.1f} s. Wrote {target}")
    if wrong := problems(result):
        sys.exit("\n".join(wrong))
