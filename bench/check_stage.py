"""Replay a compiler and worker snapshot from its raw samples. Runs no timers."""
import argparse
from collections import Counter
from itertools import permutations
import json
import random
from pathlib import Path
from statistics import median

from audit import SUITES, check, replay_cpu, replay_full, replay_web_versions
from compiler_stages import ORDER_SEED, ROUNDS, SOURCES
from run import compare

# One family per pass, two previous builds and two server sizes.
PAIR_ALPHA = 0.05 / 4
BASELINES = (("web-versions", "web-recheck"), ("web-last", "web-last-recheck"))


def paired(case, metric="cpu_ns"):
    def values(version):
        return [s["results"][version][metric] / case["requests_per_batch"] for s in case["samples"]]

    old, new = values("previous"), values("current")
    return dict(previous=median(old), current=median(new), **compare(new, old, PAIR_ALPHA))


def replay_compiler(report, programs, baseline="seed"):
    rng = random.Random(ORDER_SEED)
    hashes = report["driver_sha256"]
    stages = set(hashes) - {baseline}
    check(baseline in hashes and stages in ({"stage1"}, {"stage2"}), "compiler stage")
    stage = stages.pop()
    drivers = [baseline, stage]
    check(report["rounds"] == ROUNDS and report["order_seed"] == ORDER_SEED,
          "compiler comparison plan")
    check(hashes[baseline] != hashes[stage], "distinct compiler builds")
    check([(case["source"], case["mode"]) for case in report["cases"]] ==
          [(source, mode) for source in SOURCES for mode in ("check", "asm")],
          "compiler workloads")
    for case in report["cases"]:
        if case["mode"] == "asm":
            check(case["output_sha256"] == programs["assembly"][case["source"]],
                  "compiled output")
        orders = [drivers, drivers[::-1]] * (ROUNDS // 2)
        rng.shuffle(orders)
        check([s["order"] for s in case["samples"]] == orders, "compiler order")
        for sample in case["samples"]:
            check(sample["results"].keys() == hashes.keys(), "compiler sample drivers")
            check(all(sample["results"][driver][clock] > 0
                      for driver in drivers for clock in ("cpu_ns", "wall_ns")), "compiler times")
    return stage


def replay_compiler_runs(load):
    data = load("compiler")
    programs = load("programs")
    stage = replay_compiler(data, programs)
    first = load("previous")
    again = load("previous-repeat")
    for test in (first, again):
        check(replay_compiler(test, programs, "previous") == stage, "same compiler stage")
        check([c["output_sha256"] for c in test["cases"]] ==
              [c["output_sha256"] for c in data["cases"]], "same compiler inputs and outputs")
    check(first["time_utc"] != again["time_utc"], "distinct compiler runs")
    check(first["driver_sha256"]["previous"] == again["driver_sha256"]["previous"],
          "same previous compiler")
    # The candidate was rebuilt between the two historical comparisons.
    check(data["driver_sha256"][stage] == again["driver_sha256"][stage],
          "same rebuilt compiler")


def replay_updates(load):
    replay_compiler_runs(load)
    full, focus = load("full"), load("focus")
    extra = load("full-extra")
    check(full["environment"] == extra["environment"], "extra build")
    check(len({full["time_utc"], extra["time_utc"], load("full-repeat")["time_utc"]}) == 3,
          "distinct full runs")
    print("Extra elapsed-time pass", len(replay_full(extra)), "of 41")
    paired, repeat = load("paired"), load("paired-repeat")
    check(paired["environment"] == repeat["environment"] and
          paired["time_utc"] != repeat["time_utc"], "distinct final provider runs")
    check(paired["environment"]["assembly_sha256"] == full["environment"]["assembly_sha256"],
          "unchanged Vela assembly")
    check(paired["environment"]["blake3_provider"] ==
          "1.8.9 (C, paired NEON x4, single thread)", "paired provider")
    a, b = replay_full(paired), replay_full(repeat)
    print("Final provider leads", len(a), len(b), "both", len(a & b), "of 41")
    replay_probes(full, focus, load("codec"))
    replay_probes(paired, load("paired-focus"), load("paired-codec"))
    for group in load("pilots")["groups"]:
        times = group["wall_ns"]
        rng = random.Random(group["seed"])
        check(group["checksum"] == full["cases"][group["row"]]["checksum"], "pilot checksum")
        check(group["orders"] == [rng.sample(list(times), len(times)) for _ in times["base"]],
              "pilot orders")
        for key, values in times.items():
            check(len(values) == len(group["orders"]) and min(values) > 0 and
                  median(values) == group["median_ns"][key], "pilot median")
    print("Paired compiler builds, 24-order comparisons and codec probes passed")


def replay_probes(full, focus, codec):
    from codec_costs import summarize
    check(focus["environment"] == full["environment"] and
          focus["upstream_commit"] == full["upstream_commit"], "focused build")
    names = ("vela", "blood", "rust", "previous")
    check(focus["samples_per_process"] == 5 and focus["order_seed"] == 617, "focus plan")
    check(set(focus["binary_sha256"]) == set(names) and
          len(set(focus["binary_sha256"].values())) == 4, "four distinct executables")
    rng = random.Random(focus["order_seed"])
    check(set(focus["cases"]) == {"arena_alloc_20k", "blake3_16mb", "zstd_decompress"},
          "requested rows")
    for name, case in focus["cases"].items():
        orders = list(permutations(names))
        rng.shuffle(orders)
        samples = case["samples"]
        check([tuple(s["order"]) for s in samples] == orders, name + " order")
        check(case["checksum"] == full["cases"][name]["checksum"], name + " checksum")
        for lang in names:
            times = [s["wall_ns"][lang] for s in samples]
            check(min(times) > 0 and median(times) == case["median_ns"][lang], name + " elapsed")
    check(codec["environment"]["assembly_sha256"] == full["environment"]["assembly_sha256"],
          "instrumented assembly")
    check(set(codec["cases"]) == {"blake3_16mb", "zstd_decompress"}, "codec rows")
    for name, case in codec["cases"].items():
        samples = case["samples"]
        check(len(samples) == 12 and all(len(s) == 5 for s in samples), "codec plan")
        check(case["checksum"] == full["cases"][name]["checksum"] and
              summarize(samples) == case["medians"], "codec measurements")



def audit(folder, *, compiler_update=False):
    def load(name):
        return json.loads((folder / (name + ".json")).read_bytes())

    if compiler_update:
        replay_updates(load)
    else:
        replay_compiler(load("compiler"), load("programs"))
    baselines = () if compiler_update else BASELINES
    previous = {}
    leads = []
    for suffix in ("", "-repeat"):
        totals = Counter()
        servers = []
        for name, count, rounds, targets in SUITES:
            if name == "upstream":
                continue
            key = "repeat" if name == "kernels" and suffix else name + suffix
            report = load(key)
            totals.update(replay_cpu(report, count, rounds, targets).values())
            if name in ("web", "pool"):
                servers.append(report)
            if suffix:
                check(report["environment"] == previous[name]["environment"], key + " environment")
                check(report["time_utc"] != previous[name]["time_utc"], key + " timestamp")
            previous[name] = report
        print("Strict CPU comparisons", dict(totals))
        table = load("full" + suffix)
        leads.append(replay_full(table))
        if suffix:
            check(table["environment"] == previous["full"]["environment"], "full environment")
            check(table["time_utc"] != previous["full"]["time_utc"], "full timestamp")
        previous["full"] = table
        print("Original provider leads" if compiler_update else "First on elapsed time", len(leads[-1]), "of 41")
        for first, second in baselines:
            name = second if suffix else first
            report = load(name)
            replay_web_versions(report, servers, previous.get(first))
            previous[name] = report
            for workers, case in report["cases"].items():
                result = paired(case)
                print(name, workers, "worker CPU", result["verdict"],
                      f"{result['previous']/1000:.2f} to {result['current']/1000:.2f} µs",
                      f"({result['paired_faster']}/{len(case['samples'])} faster)")
    if baselines:
        check(len({previous[first]["binary_sha256"]["current"] for first, _ in BASELINES}) == 1,
              "worker executable across baselines")
        check(len({previous[first]["binary_sha256"]["previous"] for first, _ in BASELINES}) == 2,
              "distinct worker baselines")
    source = "bench/upstream/full/vela/main.vel"
    check(load("programs")["assembly"][source] == previous["full"]["environment"]["assembly_sha256"],
          "rebuilt compiler full-suite assembly")
    print("Original provider leads in both passes" if compiler_update else "First in both passes",
          len(set.intersection(*leads)), "of 41")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--compiler-update", action="store_true",
                        help="audit paired compilers and focused workloads for the 17-module snapshot")
    args = parser.parse_args()
    audit(args.folder, compiler_update=args.compiler_update)
