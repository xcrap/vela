#!/usr/bin/env python3
"""Replay the archived measurements and export the public benchmark tables."""
import argparse
import json
from pathlib import Path
import random
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "bench/results/v0.6-bootstrap"
OUTPUT = ROOT / "site/benchmarks/data.json"
sys.path.insert(0, str(ROOT / "bench"))
from audit import (SUITES, check, replay_cpu, replay_full, replay_version_case,
                   replay_versions, replay_web_versions)
from check_stage import replay_compiler
from run import LANGS, MARGIN


def load(name):
    return json.loads((SNAPSHOT / f"{name}.json").read_bytes())


def strict(reports):
    rows = {}
    for suite, *plan in SUITES:
        first = reports[suite]
        second = load("repeat" if suite == "kernels" else suite + "-repeat")
        check(first["time_utc"] != second["time_utc"], suite + " timestamps")
        check(first["environment"] == second["environment"], suite + " build settings")
        runs = (first, second)
        verdicts = [replay_cpu(run, *plan) for run in runs]
        check(verdicts[0].keys() == verdicts[1].keys(), suite + " workloads")
        rows[suite] = []
        for name in first["cases"]:
            times = [[run["cases"][name]["cpu_ns"][lang]["median"] / 1000 for lang in LANGS]
                     for run in runs]
            outcomes = [[v[name, lang] for lang in LANGS[1:]] for v in verdicts]
            rows[suite].append(dict(name=name, times=times, v=outcomes))
    return rows


def elapsed(programs):
    runs = [load(name) for name in ("full", "full-repeat", "full-3", "full-4")]
    check(len({r["time_utc"] for r in runs}) == len(runs), "distinct full-suite runs")
    check(all(r["environment"] == runs[0]["environment"] for r in runs), "worker build settings")
    source = "bench/upstream/full/vela/main.vel"
    check(runs[0]["environment"]["assembly_sha256"] == programs["assembly"][source],
          "full-suite assembly")
    leads = [replay_full(run) for run in runs]
    return [dict(name=name, leads=[name in winners for winners in leads],
                 times=[[run["cases"][name]["median_ns"][lang] / 1000 for lang in LANGS]
                        for run in runs])
            for name in runs[0]["cases"]]


def compiler(programs):
    projects = {"examples": "Islands", "packages": "Notebook", "bench": "Full suite"}
    seed, first, repeat = (load(key) for key in ("compiler", "previous", "previous-repeat"))
    check(first["driver_sha256"] == repeat["driver_sha256"], "matched reference builds")
    check(first["time_utc"] != repeat["time_utc"], "distinct compiler passes")
    rows = {}
    for label, run, baseline in (("previous", first, "previous"), ("repeat", repeat, "previous"),
                                 ("seed", seed, "seed")):
        replay_compiler(run, programs, baseline)
        check(seed["driver_sha256"]["stage1"] == run["driver_sha256"]["stage1"], "stage 1 driver")
        for case, reference in zip(run["cases"], seed["cases"]):
            check(case["output_sha256"] == reference["output_sha256"], "compiler output")
            project = projects[case["source"].split("/")[0]]
            title = f"{project} · {case['mode']}"
            old, new = [[s["results"][key]["cpu_ns"] for s in case["samples"]]
                        for key in (baseline, "stage1")]
            rows.setdefault(title, dict(name=title))[label] = dict(
                baselineMs=median(old) / 1e6, stage1Ms=median(new) / 1e6,
                faster=sum(b < a for a, b in zip(old, new)), pairs=len(old))
    return list(rows.values())


def versions(servers):
    apps, large, web, recheck = (load(key) for key in
                                 ("versions", "large", "web-versions", "web-recheck"))
    replay_versions(apps)
    check(large["seed"] == 634 and large["pairs"] == 40, "large export plan")
    export = large["cases"]["tokens-large"]
    replay_version_case("large export", export, random.Random(large["seed"]), large["pairs"], 0.05)
    check(export["binary_sha256"] == apps["cases"]["tokens"]["binary_sha256"], "token binaries")
    replay_web_versions(web, servers)
    replay_web_versions(recheck, servers, web)
    rows = []
    for report, prefix in ((apps, ""), (large, ""), (web, "Web · "), (recheck, "Web recheck · ")):
        cases = dict(report["cases"])
        if "expense_html" in report:
            cases["expense-html"] = report["expense_html"]
        for name, case in cases.items():
            hashes = case.get("binary_sha256") or report["binary_sha256"]
            cpu = case["median_cpu_ns"]
            rows.append(dict(name=prefix + name, workers=case.get("workers"),
                             previousMs=cpu["previous"] / 1e6, currentMs=cpu["current"] / 1e6,
                             faster=case["current_faster"], pairs=report["pairs"],
                             identical=hashes["previous"] == hashes["current"]))
    return rows


def followup(programs):
    # The newer compiler run has no app or Web samples. Keep it separate.
    recent = SNAPSHOT.with_name("v0.6-trees")
    previous = load("compiler")["driver_sha256"]["stage1"]
    keys = ("full", "kernels", "compiler")
    rows = []
    hashes = None
    for suffix in ("", "-repeat"):
        full, kernels, compiler_run = [
            json.loads((recent / f"{key}{suffix}.json").read_bytes()) for key in keys]
        winners = replay_full(full)
        check(full["environment"]["assembly_sha256"] ==
              programs["assembly"]["bench/upstream/full/vela/main.vel"], "unchanged worker")
        verdicts = replay_cpu(kernels, *SUITES[0][1:])
        replay_compiler(compiler_run, programs, "previous")
        current = compiler_run["driver_sha256"]
        check(current["previous"] == previous and (hashes is None or hashes == current),
              "matched compiler follow-up")
        hashes = current
        rows.append(dict(leads=len(winners), total=len(full["cases"]),
                         other=sorted(set(full["cases"]) - winners),
                         wins=list(verdicts.values()).count("win"), pairs=len(verdicts)))
    return dict(snapshot=recent.name, runs=rows)


def dashboard():
    programs = load("programs")
    reports = {key: load(key) for key, *_ in SUITES}
    environment = reports["kernels"]["environment"]
    cpu = strict(reports)
    apps = ("apps", "http", "structured", "tcp", "fanout")
    suites = {
        "Applications": [row for key in apps for row in cpu[key]],
        "Web": cpu["web"] + cpu["pool"],
        "Kernels": cpu["kernels"],
        "BVR CPU": cpu["upstream"],
        "Blood 41": elapsed(programs),
    }
    return dict(snapshot=SNAPSHOT.name, languages=LANGS, timeUnit="µs", minimumFraction=MARGIN,
                environment={k: environment[k] for k in ("cpu", "os", "architecture", *LANGS)},
                metrics={"Applications": "CPU per process", "Web": "Worker CPU per request",
                         "Kernels": "CPU per call", "BVR CPU": "CPU per call",
                         "Blood 41": "Elapsed time"},
                suites=suites, compiler=compiler(programs), followup=followup(programs),
                versions=versions([reports["web"], reports["pool"]]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report stale data without writing")
    args = parser.parse_args()
    data = json.dumps(dashboard(), ensure_ascii=False, allow_nan=False, separators=(",", ":")) + "\n"
    if OUTPUT.is_file() and OUTPUT.read_text(encoding="utf-8") == data:
        print("Benchmark data is current")
    elif args.check:
        raise SystemExit("Run python3 -B tools/benchmark_dashboard.py to refresh benchmark data")
    else:
        OUTPUT.parent.mkdir(parents=True, exist_ok=True)
        OUTPUT.write_text(data, encoding="utf-8")
        print(f"Updated {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
