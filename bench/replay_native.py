#!/usr/bin/env python3
"""Replay native reports from the same three-language suite."""
import argparse
from collections import Counter
from itertools import permutations
import json
from pathlib import Path

from audit import check, replay_cpu, replay_full
from run import KERNELS, LANGS, PREFLIGHT, stats
from upstream.full.build import REV


# Counts include each app's full fixture. Keep the plan independent of
# the runner so dropping an edge case or reducing the input is visible.
APPS = dict(textstat=11, ledger=18, manifest=14, balance=10, tokens=14, expenses=17)
EXTRA = {"tokens-large": 14, "tcp": 13, "fanout": 13, "http": 8, "http-patch": 9}
STEPS = dict(zip(KERNELS, (8_000_000, 4_000_000, 1_000_000, 2_000_000,
                           50_000, 3_000_000, 2_000_000, 2_000_000, 1_000_000,
                           1_000_000, 2_000_000, 50_000, 1_048_576)))


def positive(value):
    return type(value) is int and value > 0


def check_metrics(name, case, apps):
    samples = case["samples"]
    if apps:
        check(case["preflight_cases"] == (APPS | EXTRA)[name], f"{name} preflight")
        check(set(case["builds"]) == set(LANGS), f"{name} builds")
        for sample in samples:
            check(set(sample["results"]) == set(LANGS), f"{name} workers")
        metrics = ("cpu_ns", "wall_ns", "peak_rss_bytes")
    else:
        # The pilot can pick different batch sizes per language and build,
        # but the same sizes must be used for every round of this workload.
        calls = samples[0]["calls"]
        check(set(calls) == set(LANGS) and all(positive(n) and n <= 65536 for n in calls.values()),
              f"{name} batches")
        for i, sample in enumerate(samples):
            check(sample["calls"] == calls and "results" not in sample, f"{name} batches")
            check(sample["steps"] == STEPS[name] + (i*11 + 1) % 64 and
                  sample["seed"] == 0x82ad92c7 + (i+1) * 0x100008007, f"{name} inputs")
        lengths = [s["steps"] for s in samples]
        check((case["min_steps"], case["max_steps"]) == (min(lengths), max(lengths)), f"{name} range")
        metrics = ("cpu_ns", "wall_ns")
    for metric in metrics:
        for lang in LANGS:
            raw = [s["results"][lang][metric] if apps else s[metric][lang] for s in samples]
            check(all(map(positive, raw)), f"{name} {lang} {metric} samples")
            values = raw if apps else [v / calls[lang] for v in raw]
            check(stats(values) == case[metric][lang], f"{name} {lang} {metric} summary")


def upstream(report):
    workers = (*LANGS, "c")
    checksums = dict(line.split() for line in Path(__file__).with_name("upstream").joinpath(
        "sums.tsv").read_text().splitlines())
    check(report["upstream_commit"] == REV and report["checksums"] == checksums, "upstream pin")
    check(set(report["cases"]) == set(checksums) and report["preflight_cases"] == 48, "upstream rows")
    check(report["clocks"] == {"native": "thread CPU"}, "upstream clock")
    for name, case in report["cases"].items():
        check(case["result_u64"] == checksums[name] and case["steps"] == 4_000_000, f"{name} input")
        calls = case["calls"]
        check(set(calls) == set(workers) and all(positive(n) and n <= 65536 for n in calls.values()),
              f"{name} batches")
        check(Counter(tuple(s["order"]) for s in case["samples"]) == Counter(permutations(workers)),
              f"{name} order")
        for clock in ("cpu_ns", "wall_ns"):
            for lang in workers:
                raw = [s[clock][lang] for s in case["samples"]]
                check(all(map(positive, raw)), f"{name} {lang} {clock}")
                check(stats([v / calls[lang] for v in raw]) == case[clock][lang],
                      f"{name} {lang} {clock} summary")
    return "upstream", replay_cpu(report, 3, 24, 2)


def replay(report):
    env = report["environment"]
    linux = env["architecture"] == "x86_64" and env["os"].startswith("Linux")
    darwin = (env["architecture"] == "arm64" and env["os"].startswith("macOS ")
              and env.get("vela_driver") == "self-hosted"
              and set(env.get("vela_tools_sha256", {})) == {"vela-core", "vela-bundle", "vela-optimize"}
              and ("checksums" in report or report.get("primary_clock") == "cpu_ns")
              and isinstance(report["strict_pass"], bool))
    check(linux or darwin, "host")
    cases = report["cases"]
    if report["strict_pass"] is None:
        check(report["metric"] == "median of per-process median elapsed ns", "elapsed clock")
        replay_full(report)
        verdicts = {}
        for name, case in cases.items():
            for sample in case["samples"]:
                times = sample["wall_ns"]
                check(set(times) == set(LANGS) and all(map(positive, times.values())), f"{name} times")
            medians = case["median_ns"]
            for lang in LANGS[1:]:
                a, b = medians["vela"], medians[lang]
                verdicts[name, lang] = "lead" if a < b else "tie" if a == b else "behind"
        return "elapsed", verdicts

    if "checksums" in report:
        return upstream(report)
    if report["primary_clock"] == "cpu_ns":
        check(set(cases) == set(KERNELS) and report["preflight_cases"] == PREFLIGHT, "kernels")
        kind, rounds, family = "kernels", 24, len(KERNELS)
    else:
        if report["primary_clock"] == "posix_child_process_cpu_ns":
            check(set(cases) in (set(APPS), {"tokens-large"}), "process clock suite")
            for case in cases.values():
                for sample in case["samples"]:
                    for result in sample["results"].values():
                        other = result["wait4_cpu_ns"]
                        check(type(other) is int and other >= 0, "wait4 observation")
        else:
            check(report["primary_clock"] == "child_user_plus_system_cpu_ns", "application clock")
        single = len(cases) == 1 and next(iter(cases)) in EXTRA
        check((set(cases) == set(APPS) or single) and tuple(report["languages"]) == LANGS
              and tuple(report["strict_languages"]) == LANGS[1:], "applications")
        # Two measured rivals per app, retaining the 6 x 4 correction.
        kind = next(iter(cases)) if single else "apps"
        rounds = 30
        family = len(APPS) * 2 if kind in ("apps", "tokens-large") else 2
    expected = Counter({p: rounds // 6 for p in permutations(LANGS)})
    for name, case in cases.items():
        check(Counter(tuple(s["order"]) for s in case["samples"]) == expected, f"{name} order")
        check_metrics(name, case, kind != "kernels")
    return kind, replay_cpu(report, len(cases), rounds, 2, family=family)


def summarize(reports):
    check(len({r["time_utc"] for r in reports}) == len(reports), "distinct runs")
    check(all(r.get("primary_clock") == reports[0].get("primary_clock") for r in reports), "matching clocks")
    check(all(r["environment"] == reports[0]["environment"] for r in reports), "matching builds")
    kind, first = replay(reports[0])
    results = [first]
    for report in reports[1:]:
        current, verdicts = replay(report)
        check(current == kind and first.keys() == verdicts.keys(), "matching suites")
        if kind == "apps" or kind in EXTRA:
            for name in report["cases"]:
                for key in ("input_sha256", "input_bytes", "output"):
                    check(report["cases"][name][key] == reports[0]["cases"][name][key],
                          f"{name} {key}")
                for lang in LANGS:
                    check(report["cases"][name]["builds"][lang]["sha256"] ==
                          reports[0]["cases"][name]["builds"][lang]["sha256"],
                          f"{name} {lang} binary")
        if kind == "kernels":
            for name in KERNELS:
                answers = lambda r: [s["result_u64"] for s in r["cases"][name]["samples"]]
                check(answers(report) == answers(reports[0]), f"{name} answers")
        results.append(verdicts)
    print("Descriptive elapsed medians" if kind == "elapsed" else f"{kind} strict CPU verdicts")
    print("Workload                 vs Blood                      vs Rust")
    for name in reports[0]["cases"]:
        cells = [" / ".join(r[name, lang] for r in results) for lang in LANGS[1:]]
        print(f"{name:<24} {cells[0]:<29} {cells[1]}")
    goal = "lead" if kind == "elapsed" else "win"
    matched = sum(all(r[name, lang] == goal for r in results for lang in LANGS[1:])
                  for name in reports[0]["cases"])
    print(f"{matched}/{len(reports[0]['cases'])} with a {goal} over both rivals in all {len(results)} run(s)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", type=Path, nargs="+")
    try:
        summarize([json.loads(p.read_bytes()) for p in parser.parse_args().reports])
    except (OSError, KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        parser.exit(1, f"Replay failed · {error}\n")
