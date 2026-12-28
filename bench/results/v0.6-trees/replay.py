"""Recompute the 21-module comparison against the archived 20-module compiler."""
from collections import Counter
import json
from pathlib import Path
from statistics import median
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from audit import SUITES, check, replay_cpu, replay_full
from check_stage import replay_compiler


def load(name):
    return json.loads((HERE / (name + ".json")).read_bytes())


def paired(name):
    runs = [load(name), load(name + "-repeat")]
    check(runs[0]["time_utc"] != runs[1]["time_utc"], name + " independent runs")
    field = "driver_sha256" if name == "compiler" else "environment"
    check(runs[0][field] == runs[1][field], name + " matched builds")
    return runs


def replay():
    reference = load("../v0.6-bootstrap/programs")
    baseline = load("../v0.6-bootstrap/compiler")["driver_sha256"]["stage1"]
    for run in paired("compiler"):
        replay_compiler(run, reference, "previous")
        check(run["driver_sha256"]["previous"] == baseline, "20-module driver")
        for case in run["cases"]:
            old, new = (median(s["results"][key]["cpu_ns"] for s in case["samples"])
                        for key in ("previous", "stage1"))
            print(case["source"], case["mode"], f"{new/old - 1:+.2%}")
    kernels = [replay_cpu(r, *SUITES[0][1:]) for r in paired("kernels")]
    check(kernels[0].keys() == kernels[1].keys(), "kernel pairs")
    print("Paired CPU verdicts", dict(Counter(
        (verdict, kernels[1][key]) for key, verdict in kernels[0].items())))
    sets = []
    for run in paired("full"):
        check(run["environment"]["assembly_sha256"] ==
              reference["assembly"]["bench/upstream/full/vela/main.vel"], "unchanged full output")
        leads = replay_full(run)
        print(len(leads), "elapsed leads. Remaining", sorted(set(run["cases"]) - leads))
        sets.append(leads)
    print("Led both times", len(set.intersection(*sets)))


if __name__ == "__main__":
    replay()
