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


def replay_cpu(report, count, rounds, targets, *, family=None):
    check(family is None or family >= count, "CPU comparison family")
    alpha = 0.05 / ((count if family is None else family) * targets)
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


def missed_leads(reports):
    check(len(reports) == 4 and len({r["time_utc"] for r in reports}) == 4, "four distinct runs")
    check(all(r["environment"] == reports[0]["environment"] for r in reports), "matching builds")
    wins = set.intersection(*(replay_full(r) for r in reports))
    return reports[0]["cases"].keys() - wins


def replay_recheck(report, reports):
    check(report["upstream_commit"] == REV and report["strict_pass"] is None, "elapsed recheck")
    check(report["environment"] == reports[0]["environment"], "recheck environment")
    check(report["orders_per_row"] == 30 and report["samples_per_process"] == 5, "recheck plan")
    check(report["cases"].keys() == missed_leads(reports), "missed workloads")
    orders = Counter({order: 5 for order in permutations(LANGS)})
    for name, case in report["cases"].items():
        check(case["checksum"] == reports[0]["cases"][name]["checksum"], f"{name} checksum")
        samples = case["samples"]
        check(Counter(tuple(r["order"]) for r in samples) == orders, f"{name} order")
        for row in samples:
            check(set(row["wall_ns"]) == set(LANGS) and min(row["wall_ns"].values()) > 0,
                  f"{name} times")
        times = {lang: median(r["wall_ns"][lang] for r in samples) for lang in LANGS}
        check(times == case["median_ns"], f"{name} wall medians")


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


def replay_version_case(name, case, rng, pairs, alpha):
    keys = ["previous", "current"]
    samples = case["samples"]
    orders = [keys, keys[::-1]] * (pairs // 2)
    rng.shuffle(orders)
    check([s["order"] for s in samples] == orders, f"{name} version order")
    times = {k: [s["results"][k]["cpu_ns"] for s in samples] for k in keys}
    for key, values in times.items():
        check(min(values) > 0 and median(values) == case["median_cpu_ns"][key],
              f"{name} {key} median")
    vs = compare(times["current"], times["previous"], alpha)
    check(vs["paired_faster"] == case["current_faster"], f"{name} version pairs")
    return vs


def replay_stability(report, versions, names=("manifest", "fanout")):
    check(set(report["cases"]) == set(names) and report["seed"] == 938 and report["pairs"] == 160,
          "stability plan")
    rng = random.Random(report["seed"])
    for name in names:
        case = report["cases"][name]
        check(case["binary_sha256"] == versions["cases"][name]["binary_sha256"],
              f"{name} stability binaries")
        replay_version_case(name, case, rng, 160, 0.05 / len(names))


def replay_versions(report):
    names = ("textstat", "ledger", "manifest", "balance", "tokens", "expenses",
             "http", "http-patch", "tcp", "fanout")
    check(set(report["cases"]) == set(names), "application set")
    check(report["pairs"] == 40 and report["seed"] == 106, "version plan")
    rng = random.Random(report["seed"])
    verdicts = {}
    cases = [(name, report["cases"][name]) for name in names]
    if "expense_html" in report:
        cases.append(("expense-html", report["expense_html"]))
    for name, case in cases:
        vs = replay_version_case(name, case, rng, 40, 0.05 / len(names))
        # Supplemental HTML rendering has no Blood or Rust counterpart.
        # Audit its samples separately from the ten fixed app comparisons.
        if name in names:
            verdicts[name] = vs["verdict"]
    return verdicts


def replay_large_tokens(first, repeat, versions):
    """The extra fixture uses the same correction as all six CLI apps."""
    name = "tokens-large"
    langs = (*LANGS, "c", "php")
    forward = [[langs[(i + j) % 5] for j in (0, 1, 4, 2, 3)] for i in range(5)]
    orders = (forward + [row[::-1] for row in forward]) * 3
    for report in (first, repeat):
        check(set(report["cases"]) == {name}, "large token workload")
        replay_cpu(report, 1, 30, 4, family=6)
        case = report["cases"][name]
        check([s["order"] for s in case["samples"]] == orders, "large token order")
        check(case["output"].startswith("models 30000\n"), "large token count")
        for field in ("input_bytes", "input_sha256", "output"):
            check(case[field] == first["cases"][name][field], f"large token {field}")
    check(versions["seed"] == 634 and versions["pairs"] == 40 and
          set(versions["cases"]) == {name}, "large token version plan")
    replay_version_case(name, versions["cases"][name], random.Random(634), 40, 0.05 / 10)


def replay_bulk(first, repeat):
    names = ("expenses-4096", "expenses-16384", "tcp-131089", "tcp-12582985")
    langs = (*LANGS, "c", "php")
    for report in (first, repeat):
        check(report["seed"] == 68531 and tuple(report["cases"]) == names, "bulk plan")
        replay_cpu(report, 4, 30, 4)
        for key in names:
            case = report["cases"][key]
            check(case["input_sha256"] == first["cases"][key]["input_sha256"] and
                  case["output"] == first["cases"][key]["output"], f"{key} input or output")
            is_db = key.startswith("expenses")
            size = int(key.split("-")[1])
            if is_db:
                check(case["page_bytes"] == size and
                      case["input_sha256"] == report["cases"][names[0]]["input_sha256"] and
                      case["template_sha256"] == first["cases"][key]["template_sha256"],
                      f"{key} layout")
            else:
                check(case["input_bytes"] == size, f"{key} length")
            for i, sample in enumerate(case["samples"]):
                order = [langs[(i + j) % 5] for j in (0, 1, 4, 2, 3)]
                check(sample["order"] == (order if i % 10 < 5 else order[::-1]),
                      f"{key} measurement order")
                if is_db:
                    for lang in langs:
                        used = sample["results"][lang]["database_bytes"]
                        check(used > 0 and used % size == 0, f"{key} database size")
            for lang in langs:
                wall = [s["results"][lang]["wall_ns"] for s in case["samples"]]
                check(min(wall) > 0 and median(wall) == case["wall_ns"][lang]["median"],
                      f"{key} elapsed median")


def replay_web_versions(report, servers, original=None):
    seed, pairs = (607, 40) if original is None else (608, 160)
    check(report["seed"] == seed and report["pairs"] == pairs, "web version plan")
    if original is not None:
        check(report["assembly_sha256"] == original["assembly_sha256"], "web recheck assembly")
        check(report.get("binary_sha256") == original.get("binary_sha256"), "web recheck binaries")
    if "binary_sha256" in report:
        hashes = report["binary_sha256"]
        check(set(hashes) == {"previous", "current"} and
              all(len(h) == 64 and set(h) <= set("0123456789abcdef") for h in hashes.values()),
              "web version binaries")
    check(set(report["cases"]) == {"1", "4"}, "web version workers")
    rng = random.Random(report["seed"])
    keys = ["previous", "current"]
    for workers, server in zip((1, 4), servers):
        case = report["cases"][str(workers)]
        reference = next(iter(server["cases"].values()))
        check(report["assembly_sha256"]["current"] ==
              reference["builds"]["vela"]["vela_assembly_sha256"], "web version assembly")
        for field in ("output_sha256", "fixture_rows", "workers", "requests_per_batch",
                      "warmup_per_client", "preflight_cases"):
            check(case[field] == reference[field], f"web version {field}")
        orders = [keys, keys[::-1]] * (pairs // 2)
        rng.shuffle(orders)
        samples = case["samples"]
        check([s["order"] for s in samples] == orders, "web version order")
        values = {k: [] for k in keys}
        for sample in samples:
            for k in keys:
                result = sample["results"][k]
                times = result["worker_cpu_ns"]
                check(len(times) == workers and min(times) >= 0 and
                      sum(times) == result["cpu_ns"] > 0, "web version CPU")
                values[k].append(result["cpu_ns"] / case["requests_per_batch"])
        for key in keys:
            check(median(values[key]) == case["median_cpu_ns"][key], "web version median")
        wins = sum(b < a for a, b in zip(values["previous"], values["current"]))
        check(wins == case["current_faster"], "web version faster pairs")


def replay_ports(report, full):
    check(report["versions"]["current"]["assembly_sha256"] ==
          full["environment"]["assembly_sha256"], "current assembly")
    check(report["pairs"] == 30 and report["samples_per_process"] == 5 and
          report["seed"] == 606, "port plan")
    check(bool(report["cases"]) and report["cases"].keys() <= full["cases"].keys(),
          "port workloads")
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


def replay_identity(report, folder):
    """Check that the two kernel builds line up with the archived timings."""
    cases = report["cases"]
    changed = []
    for name, case in cases.items():
        same = case["before_sha256"] == case["after_sha256"]
        check(same == case["byte_identical"], f"{name} assembly equality")
        if not same:
            changed.append(name)
        check(all(case.get("matches_archived_assembly", {}).values()), f"{name} assembly")
    check(report["archived_reference_matches"] and report["changed"] == changed and
          report["compared"] == len(cases) and report["byte_identical"] == len(cases) - len(changed),
          "assembly counts")
    check(changed == ["bench/kernels.vel"], "unchanged non-kernel programs")
    kernel = cases["bench/kernels.vel"]
    for phase, base in (("before", folder / "before-signed"), ("after", folder)):
        for name in ("kernels", "repeat"):
            data = (base / f"{name}.json").read_bytes()
            measurements = json.loads(data)
            check(measurements["environment"]["vela_assembly_sha256"] == kernel[phase + "_sha256"],
                  f"{phase} kernel assembly")
            if phase == "before":
                replay_cpu(measurements, 13, 24, 2)
            if name == "kernels":
                extra = json.loads((base / "extra.json").read_bytes())
                check(extra["environment"]["input_sha256"] == hashlib.sha256(data).hexdigest(),
                      f"{phase} replay inputs")


def repeated_cpu(first, second):
    # One row may miss against both rivals. Count that workload only once.
    names = {name for name, _ in first}
    missed = sorted({name for (name, rival), value in first.items()
                     if value != "win" or second[name, rival] != "win"})
    tally = Counter(v if second[k] == v else "changed" for k, v in first.items())
    pairs = ", ".join(f"{n} {kind}" for kind, n in sorted(tally.items()))
    rows = f"{len(names) - len(missed)}/{len(names)} beat both twice"
    return f"{rows} · comparisons {pairs}" + (" · missed " + ", ".join(missed) if missed else "")


def audit(folder):
    def load(name):
        return json.loads((folder / f"{name}.json").read_bytes())

    if (folder / "identity.json").exists():
        replay_identity(load("identity"), folder)
        print("Kernel revision · both sets of timings and assembly hashes matched")
    for name, *plan in SUITES:
        repeat = "repeat" if name == "kernels" else name + "-repeat"
        first, second = [replay_cpu(load(file), *plan) for file in (name, repeat)]
        check(first.keys() == second.keys(), f"{name} repeated case names")
        print(name, repeated_cpu(first, second))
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
    if (folder / "elapsed-recheck.json").exists():
        report = load("elapsed-recheck")
        replay_recheck(report, [first, second, load("full-3"), load("full-4")])
        print(f"Elapsed recheck · 30 additional rounds for each of {len(report['cases'])} workloads")
    large = ("large-tokens", "large-tokens-repeat", "large-versions")
    if any((folder / f"{name}.json").exists() for name in large):
        a, b, versions = (load(name) for name in large)
        replay_large_tokens(a, b, versions)
        check(versions["cases"]["tokens-large"]["binary_sha256"] ==
              load("versions")["cases"]["tokens"]["binary_sha256"], "large token binaries")
        print("30,000-row token export · two five-language runs and 40 Vela pairs")
    if (folder / "paired-ports.json").exists():
        ports = load("paired-ports")
        replay_ports(ports, first)
        print(f"Paired elapsed times · {len(ports['cases'])} Vela workloads checked")
    for name, row in [("utf8-versions", "utf8_validate_16mb"), ("join-versions", "str_join")]:
        if (folder / f"{name}.json").exists():
            extra = load(name)
            check(set(extra["cases"]) == {row}, f"{row} follow-up workload")
            replay_ports(extra, first)
            ports = load("paired-ports")
            for label in ("earlier", "current"):
                check(extra["versions"][label]["assembly_sha256"] ==
                      ports["versions"][label]["assembly_sha256"], f"{row} follow-up assembly")
            print(f"{row} follow-up · 30 additional pairs with matching assembly")
    if (folder / "jobs.json").exists():
        print(f"Worker pool · faster in {replay_jobs(load('jobs'))} of 25 pairs")
    if (folder / "web-versions.json").exists():
        replay_web_versions(load("web-versions"), [load("web"), load("pool")])
        print("Paired notebook workers · 40 pairs each with 1 and 4 workers")
    if (folder / "web-recheck.json").exists():
        replay_web_versions(load("web-recheck"), [load("web"), load("pool")], load("web-versions"))
        print("Paired notebook recheck · 160 extra pairs per configuration with matching assembly")
    if any((folder / f"{n}.json").exists() for n in ("bulk", "bulk-repeat")):
        replay_bulk(load("bulk"), load("bulk-repeat"))
        print("Controlled inputs · two page sizes and two TCP sizes, repeated")
    if (folder / "bulk-pairs.json").exists():
        replay_stability(load("bulk-pairs"), load("versions"), ("expenses", "tcp"))
        print("Expenses and TCP · 160 extra pairs each with identical binaries to the first run")
    if (folder / "stability.json").exists():
        replay_stability(load("stability"), load("versions"))
        print("Manifest and fanout · 160 extra pairs each with identical binaries to the first run")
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
