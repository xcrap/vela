"""Measure the nine small documents with the same pass count for each reader.

Use the directory from linux_streams.py on the measured revision. The only
inputs to the batch size are the document length and the constants below.
Keep these samples separate from the primary, calibrated comparisons.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "homepage/streams"))
import linux_streams
from linux_streams import lock, run, small


def measure(folder):
    commands = {**run.DRIVERS, "vela": ["vela-checked"]}
    order = run.orders(list(commands), 24)
    report = run.describe(folder, commands, len(order), small.DOCUMENTS)
    report["source_sha256"]["checked.vel"] = run.digest(folder / "checked.vel")
    report["source_sha256"]["short_control.py"] = run.digest(Path(__file__))
    report["clock"] = ["elapsed ns", "child user + system CPU ns"]
    report["order"] = order
    rows = report["rows"]
    for name, original in small.DOCUMENTS.items():
        raw = (folder / name).read_bytes()
        if raw != original.encode():
            raise ValueError(f"{name} changed since the primary measurement")
        count = 32_000_000 // (16 + 2 * len(raw))
        answers = {str(n): run.expected(raw, n).decode() for n in (1, count + 1)}
        rows[name] = dict(bytes=len(raw), subtract=1, passes=dict.fromkeys(commands, count),
                          answers=dict.fromkeys(commands, answers), samples={k: [] for k in commands})
        for exe, *argv in commands.values():
            run.execute([folder / exe, *argv, folder / name, "1"], answers["1"].encode(), False)

    for turn, name in lock.turns([(turn, name) for turn in order for name in rows]):
        row = rows[name]
        for program in turn:
            exe, *argv = commands[program]
            cmd = [folder / exe, *argv, folder / name]
            pair = [linux_streams.measure([*cmd, n], answer.encode())
                    for n, answer in row["answers"][program].items()]
            row["samples"][program].append(pair)
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--json", type=Path, required=True)
    args = cli.parse_args()
    if args.json.exists() or sys.platform != "linux":
        cli.error("Use a fresh output file on Linux")
    lock.refuse_held_back()
    result = measure(args.folder.resolve())
    with args.json.open("x") as f:
        json.dump(result, f, indent=1)
        f.write("\n")
