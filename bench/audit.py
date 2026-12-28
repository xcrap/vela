#!/usr/bin/env python3
"""Replay CPU verdicts and the two 41-workload tables without running binaries."""
import argparse
from collections import Counter
import hashlib
from itertools import permutations
import json
from pathlib import Path
import random
from statistics import median

from run import LANGS, MARGIN, compare
from upstream.full.build import HERE, PINS, REV


# File, number of cases, paired samples per case, number of pairwise tests per case.
SUITES = (
    ("kernels", 13, 24, 2), ("upstream", 3, 24, 2), ("apps", 6, 30, 4),
    ("http", 1, 30, 4), ("structured", 1, 30, 4), ("tcp", 1, 30, 4),
    ("fanout", 1, 30, 4), ("web", 1, 24, 2), ("pool", 1, 24, 2),
)


def check(valid, field):
    if not valid:
        raise ValueError(f"inconsistent {field}")


def cpu_time(case, sample, lang):
    if "results" in sample:
        return sample["results"][lang]["cpu_ns"] / case.get("requests_per_batch", 1)
    calls = sample["calls"] if "calls" in sample else case["calls"]
    return sample["cpu_ns"][lang] / calls[lang]


def replay_cpu(report, count, rounds, targets):
    alpha = 0.05 / (count * targets)
    check(report["minimum_fraction"] == MARGIN == 0.03, "CPU margin")
    check(report["per_comparison_alpha"] == alpha, "sign test threshold")
    check(report["rounds"] == rounds and len(report["cases"]) == count, "suite size")
    rivals = LANGS[1:] + (("c", "php") if targets == 4 else ())
    verdicts = {}
    for name, case in report["cases"].items():
        check(set(case["vs"]) == set(rivals), f"{name} rivals")
        samples = case["samples"]
        check([s["round"] for s in samples] == list(range(rounds)), f"{name} rounds")
        times = {}
        for lang in ("vela", *rivals):
            values = [cpu_time(case, s, lang) for s in samples]
            check(min(values) > 0 and median(values) == case["cpu_ns"][lang]["median"],
                  f"{name} {lang} median")
            times[lang] = values
        for lang in rivals:
            actual = compare(times["vela"], times[lang], alpha)
            check(actual == case["vs"][lang], f"{name} vs {lang}")
            if lang in LANGS:
                verdicts[name, lang] = actual["verdict"]
    check(report["strict_pass"] is all(v == "win" for v in verdicts.values()), "strict gate")
    return verdicts


def replay_full(report):
    sums = (HERE / "sums.tsv").read_bytes()
    check(hashlib.sha256(sums).hexdigest() == PINS["sums.tsv"], "pinned sums")
    golden = dict(line.split("\t") for line in sums.decode().splitlines() if not line.startswith("#"))
    check(report["upstream_commit"] == REV, "Blood revision")
    check(len(golden) == 41 and golden.keys() == report["cases"].keys(), "workloads")
    orders = Counter(permutations(LANGS))
    check(report["orders_per_row"] == 6 and report["samples_per_process"] == 5, "sample plan")
    leads = set()
    for name, case in report["cases"].items():
        check(case["checksum"] == golden[name], f"{name} checksum")
        samples = case["samples"]
        check(Counter(tuple(s["order"]) for s in samples) == orders, f"{name} order")
        values = {lang: median(s["wall_ns"][lang] for s in samples) for lang in LANGS}
        check(min(values.values()) > 0 and values == case["median_ns"], f"{name} wall medians")
        if values["vela"] < min(values["blood"], values["rust"]):
            leads.add(name)
    return leads


def replay_jobs(report):
    check((report["jobs"], report["worker_limit"], report["pairs"], report["seed"]) ==
          (128, 4, 25, 44), "worker comparison plan")
    rng = random.Random(report["seed"])
    samples = report["samples"]
    modes = ("once", "pool")
    check([s["order"] for s in samples] == [rng.sample(modes, 2) for _ in range(25)],
          "worker order")
    times = {key: [s["wall_ns"][key] for s in samples] for key in modes}
    for key, values in times.items():
        check(min(values) > 0 and median(values) == report["median_wall_ns"][key],
              f"{key} wall median")
    faster = sum(a < b for a, b in zip(times["pool"], times["once"]))
    check(report["pool_faster_pairs"] == faster, "worker faster pairs")
    return faster


def replay_versions(report):
    names = ("textstat", "ledger", "manifest", "balance", "tokens", "expenses",
             "http", "http-patch", "tcp", "fanout")
    check(set(report["cases"]) == set(names), "application set")
    check(report["pairs"] == 40 and report["seed"] == 106, "version plan")
    rng = random.Random(report["seed"])
    keys = ["previous", "current"]
    verdicts = {}
    for name in names:
        case = report["cases"][name]
        samples = case["samples"]
        orders = [keys, keys[::-1]] * 20
        rng.shuffle(orders)
        check([s["order"] for s in samples] == orders, f"{name} version order")
        times = {k: [s["results"][k]["cpu_ns"] for s in samples] for k in keys}
        for key, values in times.items():
            check(min(values) > 0 and median(values) == case["median_cpu_ns"][key],
                  f"{name} {key} median")
        vs = compare(times["current"], times["previous"], 0.05 / len(names))
        check(vs["paired_faster"] == case["current_faster"], f"{name} version pairs")
        verdicts[name] = vs["verdict"]
    return verdicts


def replay_ports(report, full):
    check(report["versions"]["current"]["assembly_sha256"] ==
          full["environment"]["assembly_sha256"], "current assembly")
    check(report["pairs"] == 30 and report["samples_per_process"] == 5, "port plan")
    keys = ["earlier", "current"]
    rng = random.Random(report["seed"])
    for name, case in report["cases"].items():
        check(case["checksum"] == full["cases"][name]["checksum"], f"{name} checksum")
        orders = [keys, keys[::-1]] * 15
        rng.shuffle(orders)
        samples = case["samples"]
        check([s["order"] for s in samples] == orders, f"{name} port order")
        values = {key: [s["wall_ns"][key] for s in samples] for key in keys}
        for key in keys:
            check(min(values[key]) > 0 and median(values[key]) == case["median_ns"][key],
                  f"{name} {key} wall median")
        faster = sum(a < b for a, b in zip(values["current"], values["earlier"]))
        check(faster == case["current_faster"], f"{name} faster pairs")


def audit(folder):
    def load(name):
        return json.loads((folder / f"{name}.json").read_bytes())

    for name, *plan in SUITES:
        repeat = "repeat" if name == "kernels" else name + "-repeat"
        first, second = [replay_cpu(load(file), *plan) for file in (name, repeat)]
        check(first.keys() == second.keys(), f"{name} repeated case names")
        tally = Counter(v if second[k] == v else "changed" for k, v in first.items())
        print(name, " · ".join(f"{n} {kind}" for kind, n in sorted(tally.items())))
    first, second = [load(file) for file in ("full", "full-repeat")]
    check(first["environment"] == second["environment"], "full suite environment")
    leads = replay_full(first) & replay_full(second)
    print(f"Blood elapsed times · {len(leads)} of 41 repeated leads")
    print("Remaining workloads ·", ", ".join(sorted(first["cases"].keys() - leads)) or "none")
    if any((folder / f"full-{n}.json").exists() for n in (3, 4)):
        third, fourth = [load(file) for file in ("full-3", "full-4")]
        group = (first, second, third, fourth)
        check(len({r["time_utc"] for r in group}) == 4, "four distinct runs")
        check(all(r["environment"] == first["environment"] for r in group), "matching builds")
        extra = replay_full(third) & replay_full(fourth)
        print(f"Additional pair · {len(extra)} repeated leads · {len(leads & extra)} across all four")
    if (folder / "paired-ports.json").exists():
        ports = load("paired-ports")
        replay_ports(ports, first)
        print(f"Paired elapsed times · {len(ports['cases'])} Vela workloads checked")
    if (folder / "jobs.json").exists():
        print(f"Worker pool · faster in {replay_jobs(load('jobs'))} of 25 pairs")
    if (folder / "versions.json").exists():
        counts = Counter(replay_versions(load("versions")).values())
        print("Current vs previous Vela ·", " · ".join(f"{n} {k}" for k, n in sorted(counts.items())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    try:
        audit(parser.parse_args().folder)
    except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        parser.exit(1, f"Audit failed · {error}\n")
