"""Recompute the compiler, application and worker comparisons from local reports."""
from collections import Counter
import json
from pathlib import Path
import random
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from audit import (SUITES, check, replay_cpu, replay_full, replay_version_case,
                   replay_versions, replay_web_versions)
from check_stage import replay_compiler


def load(name):
    return json.loads((HERE / (name + ".json")).read_bytes())


def compiler():
    programs = load("programs")
    first = load("compiler")
    replay_compiler(first, programs)
    refs = [load(name) for name in ("previous", "previous-repeat")]
    check(refs[0]["driver_sha256"] == refs[1]["driver_sha256"], "matched reference builds")
    check(refs[0]["time_utc"] != refs[1]["time_utc"], "distinct compiler passes")
    for run in refs:
        replay_compiler(run, programs, "previous")
        check(first["driver_sha256"]["stage1"] == run["driver_sha256"]["stage1"],
              "identical candidate driver")
        for a, b in zip(first["cases"], run["cases"]):
            check(a["output_sha256"] == b["output_sha256"], "identical output")
    for name, run in (("seed", first), ("previous", refs[0]), ("previous", refs[1])):
        for case in run["cases"]:
            cpu = [median(row["results"][key]["cpu_ns"] for row in case["samples"])
                   for key in (name, "stage1")]
            print(f"{case['mode']} {case['source']} CPU vs {name} {cpu[1]/cpu[0]-1:+.2%}")


def runtime():
    for suite, *plan in SUITES:
        a = load(suite)
        b = load("repeat" if suite == "kernels" else suite + "-repeat")
        check(a["time_utc"] != b["time_utc"], suite + " timestamps")
        check(a["environment"] == b["environment"], suite + " build settings")
        first, second = [replay_cpu(r, *plan) for r in (a, b)]
        check(first.keys() == second.keys(), suite + " workloads")
        print(suite, dict(Counter((first[k], second[k]) for k in first)))
    runs = [load(f) for f in ("full", "full-repeat", "full-3", "full-4")]
    check(len({r["time_utc"] for r in runs}) == 4, "distinct full-suite passes")
    check(all(r["environment"] == runs[0]["environment"] for r in runs), "worker build settings")
    source = "bench/upstream/full/vela/main.vel"
    check(runs[0]["environment"]["assembly_sha256"] == load("programs")["assembly"][source],
          "runtime assembly matches stage 1")
    leads = [replay_full(r) for r in runs]
    print("Elapsed leads", [len(s) for s in leads], "all four", len(set.intersection(*leads)))
    print("Applications vs previous", replay_versions(load("versions")))
    large = load("large")
    check(large["seed"] == 634 and large["pairs"] == 40, "large export plan")
    replay_version_case("large export", large["cases"]["tokens-large"], random.Random(634), 40, 0.05)
    servers = [load("web"), load("pool")]
    original = load("web-versions")
    replay_web_versions(original, servers)
    replay_web_versions(load("web-recheck"), servers, original)


if __name__ == "__main__":
    compiler()
    runtime()
