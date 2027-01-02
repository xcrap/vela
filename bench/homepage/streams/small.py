"""Measure the cost of one small document in each language.

usage: small.py DIR [--build] [--values] [--also NAME=PROGRAM] [--json FILE]

DIR is a finished build.py directory. Each process reads one document many
times in a row, with its own number of passes for every program, so that it
runs for about 20 ms. A sample is the difference between that process and one
with a single pass, divided by the passes. Startup, reading the file and
printing cancel out.

Inside the loop every program starts a new parser state, validates the
document and its UTF-8, decodes all keys, strings and numbers, hashes the
decoded bytes and adds to the 13 totals that it prints at the end. Blood, Rust
and simdjson are the public drivers. vela-small is small.vel, whose loop does
the same. vela is the public program columns.vel, which keeps more totals for
each document and checks the encoding once per process.

--values measures documents that hold a single value instead. --also adds
another program of the directory, such as an earlier build of small.vel.
"""
import argparse
import json
import os
from pathlib import Path
import random
import statistics

import build
import run
from run import counters, lock

COMMANDS = {"vela-small": ["vela-small"], **run.DRIVERS}
KEYS = ("wall_ns", "cpu_ns", "cycles", "instructions")
CYCLES = 70_000_000
MOST = 4_000_000
MESSAGE = (r'{"id":48213,"user":"Maria Silva","text":"Meet at 9?\nBring \"notes\"","tags":["team","news"],'
           r'"read":false,"reply_to":null,"meta":{"lang":"pt","v":2}}')
ORDER = (r'{"event":"order.created","id":"ord_7Yk2pQ","time":"2027-01-01T09:30:05Z","customer":{"id":90412,"name":"João Lemos",'
         r'"email":"joao@example.com","address":{"street":"Rua do Ouro 12, 3\u00ba","city":"Lisboa","zip":"1100-060","country":"PT"}},'
         r'"items":[{"sku":"BK-1042","title":"The \"Quiet\" Garden","qty":1,"cents":1890},'
         r'{"sku":"PN-7","title":"Pencil, 2B \/ soft","qty":12,"cents":60},{"sku":"NB-33","title":"Caderno A5","qty":3,"cents":450}],'
         r'"notes":"Leave at the door.\nRing twice.","total_cents":3960,"paid":true,"coupon":null,'
         r'"shipping":{"method":"bike","eta_minutes":45,"fragile":false},"retries":0}')


def decimals(size):
    """Return an array of decimals with four places, at most size bytes long."""
    numbers = random.Random(size)
    text = "[" + "%.4f" % numbers.uniform(10, 90)
    while len(text) + 9 <= size:
        text += ",%.4f" % numbers.uniform(10, 90)
    return text + "]"


DOCUMENTS = {
    "small-empty.json": "[]",
    "small-decimal.json": "[0.1]",
    "small-exponent.json": "[6.02214076e23]",
    "small-point.json": '{"lat":52.520008,"lon":13.404954}',
    "small-eight.json": "[-46.846,-38.720,-75.570,-25.837,12.170,56.738,48.646,31.886]",
    "small-message.json": MESSAGE,
    "small-order.json": ORDER,
    "small-800.json": decimals(800),
    "small-3200.json": decimals(3200),
}

VALUES = {"value-true.json": "true", "value-integer.json": "48213", "value-decimal.json": "0.1", "value-string.json": '"ok"'}


def write(out):
    for name, text in {**DOCUMENTS, **VALUES}.items():
        (out / name).write_bytes(text.encode())


def calibrate(command, path):
    """Return a number of passes that takes about CYCLES."""
    def cycles(passes):
        return run.execute([*command, path, str(passes)], run.expected(path.read_bytes(), passes), True)["cycles"]

    one, passes = cycles(1), 500
    while True:
        spent = cycles(passes + 1) - one
        if spent > CYCLES / 10 or passes >= MOST:
            return max(1, min(MOST, int(CYCLES * passes / max(spent, 1))))
        passes *= 8


def sample(command, path, passes, wants):
    """Return the cost of one pass without the cost of the process."""
    one, many = (run.execute([*command, path, str(n)], want, True) for n, want in zip((1, passes + 1), wants))
    return {key: (many[key] - one[key]) / passes for key in KEYS}


def measure(report, out, files, turns, save):
    """Fill the rows of a report, saved after every step from the second turn on."""
    names = list(report["commands"])
    commands = {name: [str(out / exe), *args] for name, (exe, *args) in report["commands"].items()}
    rows = report["rows"] = {file: {"bytes": (out / file).stat().st_size, "passes": {}} for file in files}
    for file, name in lock.turns([(file, name) for file in files for name in names]):
        rows[file]["passes"][name] = calibrate(commands[name], out / file)
    wants = {file: {name: [run.expected((out / file).read_bytes(), n) for n in (1, passes + 1)]
                    for name, passes in row["passes"].items()} for file, row in rows.items()}
    report["order"] = run.schedule(names, turns)
    samples = {file: {name: {key: [] for key in KEYS} for name in names} for file in files}
    loads, starts = {file: [] for file in files}, {file: [] for file in files}
    for turn, file in lock.turns([(turn, file) for turn in range(turns) for file in files]):
        loads[file].append(os.getloadavg()[0])
        starts[file].append(run.now())
        for name in report["order"][turn]:
            found = sample(commands[name], out / file, rows[file]["passes"][name], wants[file][name])
            for key, value in found.items():
                samples[file][name][key].append(value)
        if turn:
            for f in files:
                rows[f].update(run.summary(samples[f], loads[f], starts[f]))
            report["lock_waited_s"] = lock.waited
            save.write_text(json.dumps(report, indent=1) + "\n")
    for file, row in rows.items():
        print(f"{file}, {row['bytes']} bytes, load {min(row['load_1m']):.0f} to {max(row['load_1m']):.0f}")
        for name, m in row["median"].items():
            print(f"  {name:12} {m['cpu_ns']:8.1f} ns CPU {m['cycles']:8.0f} cycles, lowest {row['minimum'][name]['cycles']:8.0f}"
                  f" {m['instructions']:8.0f} instructions, {row['passes'][name]} passes", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--build", action="store_true", help="build small.vel")
    ap.add_argument("--values", action="store_true", help="use documents that hold a single value")
    ap.add_argument("--also", default="", metavar="NAME=PROGRAM", help="another program of the directory")
    ap.add_argument("--json", type=Path, help="measure and write a report")
    ap.add_argument("--repeat", type=int, default=24)
    args = ap.parse_args()
    if not build.APPLE:
        ap.error("this comparison reads the process counters of Apple Silicon")
    if args.json and (args.json.exists() or args.repeat < 2):
        ap.error("use a fresh report path and at least two turns")
    if args.json:
        lock.refuse_held_back()
    directory = args.out.resolve()
    if args.build:
        build.build_vela(directory, build.HERE / "small.vel", "vela-small")
    write(directory)
    documents, programs = VALUES if args.values else DOCUMENTS, dict(COMMANDS)
    if args.also:
        name, program = args.also.split("=", 1)
        programs[name] = [program]
    for file in documents:
        for passes in (1, 2, 7):
            want = run.expected((directory / file).read_bytes(), passes)
            for exe, *options in programs.values():
                run.execute([directory / exe, *options, directory / file, str(passes)], want, False)
        print(file, (directory / file).stat().st_size, "bytes, checked", *programs, flush=True)
    if args.json:
        measure(run.describe(directory, programs, args.repeat, documents), directory, list(documents), args.repeat, args.json)
