"""Alternate two Vela builds on the JSON filter and decimal corpora."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import median
import struct
import subprocess

if __package__:
    from .run import LIMIT, measure, orders_for, run_cmd
else:
    from run import LIMIT, measure, orders_for, run_cmd

# Use relative arguments for both commands, from the generated workload directory.
CASES = {
    "filter": ("search", "vela-cli", "data/array.json"),
    "canada": ("media", "vfloats", "canada.txt"),
    "decimals": ("media", "vfloats", "corpus/floats_hard.txt"),
}
ARMS = ("before", "after")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def oracle(case, path):
    if case == "filter":
        return "".join(f"{r['id']}\n" for r in json.loads(path.read_bytes()) if r["status"] >= LIMIT)
    count = total = xor = 0
    with path.open("rb") as lines:
        for line in lines:
            if line.strip():
                bits, = struct.unpack("<Q", struct.pack("<d", float(line)))
                count += 1
                xor ^= bits
                total += bits
    return f"{count}\n{xor}\n{total % (1 << 64)}\n"


def arguments(name, file):
    return ["filter", file, str(LIMIT)] if name == "filter" else [file]


def collect(baseline, search, media, rounds):
    prepared = {}
    for case, (folder, exe, file) in CASES.items():
        cwd = search if folder == "search" else media
        programs = [baseline / exe, search / exe if folder == "search" else media / "bin" / exe]
        want = oracle(case, cwd / file)
        cmds = {k: [str(p), *arguments(case, file)] for k, p in zip(ARMS, programs)}
        for key, command in cmds.items():
            result = run_cmd(command, cwd)
            if result.returncode or result.stdout != want.encode():
                raise ValueError(f"{case} {key} preflight failed")
        stamps = dict(input_sha256=sha(cwd / file), stdout_sha256=hashlib.sha256(want.encode()).hexdigest(),
                      binaries_sha256={k: sha(p) for k, p in zip(ARMS, programs)})
        prepared[case] = cmds, cwd, want, stamps
    rows = {}
    for case, (cmds, cwd, want, stamps) in prepared.items():
        row = measure(case, cmds, cwd, want, rounds)
        row.update(stamps)
        rows[case] = row
        print(case, row["median"], flush=True)
    return dict(clock="elapsed seconds from command start through exit", rounds=rounds, rows=rows)


def validate(report):
    rounds = report["rounds"]
    if type(rounds) is not int or rounds < 4 or rounds % 2 or set(report["rows"]) != set(CASES):
        raise ValueError("expected complete pairs for all three inputs")
    orders = orders_for(ARMS)
    for name, (_, exe, file) in CASES.items():
        row = report["rows"][name]
        if len(row["order"]) != rounds or any(tuple(turn) != orders[i % 2] for i, turn in enumerate(row["order"])):
            raise ValueError(f"{name} trial order")
        for field in ("commands", "seconds", "median", "binaries_sha256"):
            if set(row[field]) != set(ARMS):
                raise ValueError(f"{name} {field} builds")
        for key in ARMS:
            samples = row["seconds"][key]
            if row["commands"][key] != [exe, *arguments(name, file)]:
                raise ValueError(f"{name} command")
            if len(samples) != rounds or not all(math.isfinite(x) and x > 0 for x in samples):
                raise ValueError(f"{name} samples")
            if median(samples) != row["median"][key]:
                raise ValueError(f"{name} median")


def replay(report, prior, current):
    """Bind the two builds, both fixtures and the outputs to the independent runs."""
    validate(report)
    for name, (_, exe, file) in CASES.items():
        row = report["rows"][name]
        for arm, folder in zip(ARMS, (prior, current)):
            if name == "filter":
                checks = json.loads((folder / "search/wall.json").read_bytes())["checks"]
                binary = checks["binaries_sha256"][exe]
                fixture = checks["fixtures"][Path(file).name]
                output = checks["rows"][name]["expected_sha256"]
            else:
                media = json.loads((folder / "media/results.json").read_bytes())
                files = media["build"]["sha256"]
                binary, fixture = files["bin/" + exe], files[file]
                count, xor, total = media["cases"][name]["answers"]["vela"]
                output = hashlib.sha256(f"{count}\n{int(xor, 16)}\n{int(total, 16)}\n".encode()).hexdigest()
            if (binary, fixture, output) != (row["binaries_sha256"][arm], row["input_sha256"], row["stdout_sha256"]):
                raise ValueError(f"{name} {arm} build or fixture mismatch")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path, required=True, help="directory with the earlier vela-cli and vfloats")
    parser.add_argument("--search", type=Path, required=True, help="full run.py output directory")
    parser.add_argument("--media", type=Path, required=True, help="media/prepare.py work directory")
    parser.add_argument("--rounds", type=int, default=8)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    if args.rounds < 4 or args.rounds % 2 or args.json.exists():
        parser.error("use an even count of at least four trials and a new output file")
    report = collect(args.baseline.resolve(), args.search.resolve(), args.media.resolve(), args.rounds)
    validate(report)
    with args.json.open("x") as output:
        json.dump(report, output, indent=2)
        output.write("\n")
