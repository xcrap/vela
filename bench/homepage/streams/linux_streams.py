"""Linux JSON streams and short documents with UTF-8 checked on every pass.

Run after build.py. Use a fresh file for each run. Keep the public driver
unchanged and compile a second driver with one extra text check in the loop.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import resource
from statistics import median
import tempfile

import build
import run
import small
from run import lock


def checked_source(source):
    start = "    for i in 0..u64(count.value) {\n"
    if source.count(start) != 1:
        raise ValueError("Expected a single stream pass loop")
    return source.replace(start, "    source = scan.asBytes(doc)?\n" + start +
                          '        if !scan.utf8(source, 0, source.len) { fail("invalid UTF-8") }\n')


def prepare(folder):
    build.dependencies(folder)
    small.write(folder)
    original = (build.HERE / "stream.vel").read_text()
    if (folder / "stream.vel").read_text() != original:
        raise ValueError("Rebuild the Vela driver for this revision")
    source = checked_source(original)
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "checked.vel"
        path.write_text(source)
        build.build_vela(folder, path, "vela-checked")


def cpu():
    usage = resource.getrusage(resource.RUSAGE_CHILDREN)
    return round((usage.ru_utime + usage.ru_stime) * 1e9)


def measure(command, answer):
    before = cpu()
    wall = run.execute(command, answer, True)
    return [wall, cpu() - before]


def passes_for(command, raw):
    """Aim for 20 ms of child CPU after subtracting one pass."""
    base = measure([*command, "1"], run.expected(raw, 1))[1]
    count = 500
    while True:
        work = measure([*command, str(count + 1)], run.expected(raw, count + 1))[1] - base
        if work > 2_000_000 or count >= small.MOST:
            return max(1, min(small.MOST, round(20_000_000 * count / max(1, work))))
        count *= 8


def timed(folder, rounds):
    programs = {**run.DRIVERS, "vela": ["vela-checked"]}
    files = {**run.ROWS, **dict.fromkeys(small.DOCUMENTS)}
    report = run.describe(folder, programs, rounds, files)
    report["source_sha256"]["checked.vel"] = build.digest(folder / "checked.vel")
    report["cpu_affinity"] = sorted(os.sched_getaffinity(0))
    report["clock"] = ["elapsed ns", "child user + system CPU ns"]
    report["order"] = run.orders(list(programs), rounds)
    report["load"] = [os.getloadavg()]
    rows = report["rows"]
    commands = {}
    for file, count in files.items():
        path = folder / file
        raw = path.read_bytes()
        commands[file] = {name: [folder / exe, *args, path] for name, (exe, *args) in programs.items()}
        for n in (1, 2, 7) if count is None else (count,):
            want = run.expected(raw, n)
            for cmd in commands[file].values():
                run.execute([*cmd, str(n)], want, False)
        rows[file] = {"bytes": len(raw), "subtract": int(count is None),
                      "samples": {k: [] for k in programs}, "passes": {}, "answers": {}}
        print(file, "checked", *programs, flush=True)

    for file, name in lock.turns([(f, k) for f in files for k in programs]):
        row = rows[file]
        raw = (folder / file).read_bytes()
        count = files[file] or passes_for(commands[file][name], raw)
        row["passes"][name] = count
        repeat = (1, count + 1) if row["subtract"] else (count,)
        row["answers"][name] = {str(n): run.expected(raw, n).decode() for n in repeat}

    for turn, file in lock.turns([(i, f) for i in range(rounds) for f in files]):
        row = rows[file]
        for name in report["order"][turn]:
            # Store each process separately, including startup, file access and output.
            data = [measure([*commands[file][name], n], answer.encode())
                    for n, answer in row["answers"][name].items()]
            row["samples"][name].append(data)
        if turn == rounds - 1:
            print(file, {k: round(median(cost(row, k)), 2) for k in programs}, flush=True)
    report["load"].append(os.getloadavg())
    return report


def cost(row, name):
    """Ns per pass. Complete files use elapsed time, small ones child CPU."""
    if row["subtract"]:
        return [(many[1] - one[1]) / row["passes"][name] for one, many in row["samples"][name]]
    return [process[0][0] / row["passes"][name] for process in row["samples"][name]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--json", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=24)
    args = parser.parse_args()
    if platform.system() != "Linux" or args.json.exists():
        parser.error("Use a fresh output file on Linux")
    run.orders(list(run.DRIVERS), args.rounds)
    lock.refuse_held_back()
    out = args.folder.resolve()
    prepare(out)
    result = timed(out, args.rounds)
    with args.json.open("x") as f:
        json.dump(result, f, indent=1)
        f.write("\n")
