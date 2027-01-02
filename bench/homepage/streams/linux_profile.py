"""Matched profiles of JSON structure and decimal rounding on Linux."""
import argparse
import json
from pathlib import Path
import re
from statistics import median

import run
from run import lock


def coefficients():
    # Consecutive positive normal values at exponent zero are 2^-52 apart.
    # An odd multiple of 2^-53 is the midpoint. The 60th digit decides
    # sides in the first array. The second keeps exact ties with e-59.
    for i in range(1024):
        odd = (1 << 53) + 2 * (i * 40503 % (1 << 24)) + 1
        yield odd * 5**53 * 10**6


def cases(out):
    original = (out / "citm_catalog.json").read_bytes()
    # Copy quoted spans intact, including escaped quotes and duplicate keys.
    compact = re.sub(rb'"(?:[^"\\]|\\.)*"|[ \n\t\r]+',
                     lambda m: m[0] if m[0].startswith(b'"') else b'', original)
    values = list(coefficients())

    def numbers(rows):
        return ("[" + ",".join(rows) + "]").encode()

    return {"citm_catalog.json": original, "compact.json": compact,
            "sides.json": numbers("1." + str(n + (1 if i % 2 else -1))[1:]
                                  for i, n in enumerate(values)),
            "ties.json": numbers(str(n) + "e-59" for n in values)}


def profile(out, rounds):
    drivers = {**run.DRIVERS, "vela": ["vela-checked"]}
    order = run.orders(list(drivers), rounds)
    docs = cases(out)
    for name in ("compact.json", "sides.json", "ties.json"):
        (out / name).write_bytes(docs[name])
    report = run.describe(out, drivers, rounds, docs)
    report["source_sha256"]["checked.vel"] = run.digest(out / "checked.vel")
    report.update(clock="elapsed ns, whole process", order=order)
    for name, raw in docs.items():
        passes = 12 if name in ("citm_catalog.json", "compact.json") else 8
        answer = run.expected(raw, passes)
        row = report["rows"][name] = dict(passes=passes, stdout=answer.decode(), bytes=len(raw), ns={}, refused={})
        cmds = {}
        for key, (exe, *rest) in drivers.items():
            command = [out / exe, *rest, out / name, str(passes)]
            try:
                run.execute(command, answer, False)
            except ValueError as e:
                if key == "vela":
                    raise
                row["refused"][key] = str(e).replace(str(out), "OUT")
                continue
            row["ns"][key] = []
            cmds[key] = command
        for turn in lock.turns(order):
            for key in turn:
                if key in cmds:
                    row["ns"][key].append(run.execute(cmds[key], answer, True))
        print(name, {k: round(median(v)/passes/1e6, 4) for k, v in row["ns"].items()},
              "incorrect", list(row["refused"]), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--json", type=Path, required=True)
    args = parser.parse_args()
    lock.refuse_held_back()
    with args.json.open("x") as f:
        json.dump(profile(args.folder.resolve(), 24), f, indent=1)
        f.write("\n")
