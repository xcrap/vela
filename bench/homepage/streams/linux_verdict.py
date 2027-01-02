"""Audit paired Linux JSON reports and print the three rival verdicts."""
import argparse
import json
from math import comb, isfinite
from pathlib import Path
from statistics import median

import run
from linux_streams import cost


RIVALS = ("blood", "rust", "simdjson")


def compare(vela, rival):
    """Apply the 3% margin, a two-sided paired sign test and a spread check."""
    if len(vela) != len(rival) or not vela:
        raise ValueError("unmatched sample counts")
    if min(vela + rival) <= 0:
        return "noise"
    v, r = median(vela), median(rival)
    ratios = [a / b for a, b in zip(vela, rival)]
    mid = median(ratios)
    mad = median(abs(x - mid) for x in ratios)
    lower = sum(a < b for a, b in zip(vela, rival))
    higher = sum(a > b for a, b in zip(vela, rival))
    n = lower + higher
    p = 2 * sum(comb(n, k) for k in range(min(lower, higher) + 1)) / 2**n
    if p >= .05 or abs(v / r - 1) <= mad:
        return "noise"
    if 100 * v <= 97 * r and lower > higher:
        return "win"
    if 100 * r <= 97 * v and higher > lower:
        return "loss"
    return "close"


def both(first, second):
    if first == second:
        return first
    return "noise" if "noise" in (first, second) else "split"


def series(report, key, name):
    row = report["rows"][key]
    if "samples" in row:
        if row["subtract"] != int(key.startswith("small-")):
            raise ValueError("unexpected subtraction protocol")
        samples = cost(row, name)
    else:
        samples = [ns / row["passes"] for ns in row["ns"][name]]
        if "median_ns" in row and median(row["ns"][name]) != row["median_ns"][name]:
            raise ValueError("invalid median")
    if len(samples) != report["rounds"] or not all(isfinite(x) for x in samples):
        raise ValueError("invalid samples")
    return samples


def table(first, second):
    for key in ("commands", "revision", "binaries_sha256", "source_sha256", "inputs_sha256",
                "clock", "order", "rounds", "tools"):
        if first[key] != second[key]:
            raise ValueError(f"{key} changed between runs")
    names = ["vela", *RIVALS]
    if list(first["commands"]) != names or first["order"] != run.orders(names, first["rounds"]):
        raise ValueError("unexpected worker rotation")
    if first["rows"].keys() != second["rows"].keys():
        raise ValueError("different documents")
    for key, row in first["rows"].items():
        other = second["rows"][key]
        if (row.get("stdout") != other.get("stdout") or row["bytes"] != other["bytes"]
                or (not row.get("subtract") and row["passes"] != other["passes"])):
            raise ValueError(f"{key} changed between runs")
        if row.get("refused") or other.get("refused"):
            raise ValueError(f"unmatched answers on {key}")
        runs = [{name: series(data, key, name) for name in names} for data in (first, second)]
        short = row.get("subtract")
        scale = 1 if short else 1e6
        medians = [" / ".join(f"{median(r[k])/scale:.{1 if short else 4}f}" for r in runs) for k in names]
        verdicts = [both(*(compare(r["vela"], r[k]) for r in runs)) for k in RIVALS]
        yield [key, "ns" if short else "ms", *medians, *verdicts]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("first", type=Path)
    parser.add_argument("second", type=Path)
    args = parser.parse_args()
    for data in table(json.loads(args.first.read_bytes()), json.loads(args.second.read_bytes())):
        print("| " + " | ".join(data) + " |")
