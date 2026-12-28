"""Show one rival at a time without pooling CPU and elapsed-time results."""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median

from audit import SUITES, check, replay_bulk, replay_cpu, replay_full


def pair_label(a, b, rival):
    if a == b == "win":
        return "Vela"
    if a == b == "loss":
        return rival
    return "inconclusive" if a == b else "changed"


def elapsed_label(ratios, rival):
    # This is a sensitivity check on descriptive data, never a CPU verdict.
    if max(ratios) <= 0.97:
        return "Vela"
    if min(ratios) >= 1 / 0.97:
        return rival
    return "close or mixed"


def percent(ratio):
    value = 100 * (ratio - 1)
    if 0 < abs(value) < 0.005:
        return "within 0.005%"
    return f"{value:+.2f}%"


def wall_median(case, language):
    divisor = case.get("requests_per_batch", 1)
    times = [s["results"][language]["wall_ns"] / divisor for s in case["samples"]]
    result = median(times)
    check(min(times) > 0 and result == case["wall_ns"][language]["median"],
          f"{language} elapsed median")
    return result


def cpu_section(load, title, suites, rival, *, wall=False):
    print(f"\n## {title}\n")
    columns = ["Case", "CPU 1", "CPU 2", "Repeated CPU verdict"]
    if wall:
        columns += ["Wall 1", "Wall 2"]
    print("| " + " | ".join(columns) + " |")
    print("| " + " | ".join(["---"] * len(columns)) + " |")
    counts = Counter()
    for suite in suites:
        plan = ((4, 30, 4) if suite == "bulk" else
                next(args for name, *args in SUITES if name == suite))
        reports = [load(suite), load("repeat" if suite == "kernels" else suite + "-repeat")]
        verdicts = [replay_cpu(r, *plan) for r in reports]
        check(verdicts[0].keys() == verdicts[1].keys(), "repeat CPU workload names")
        for key in reports[0]["cases"]:
            cases = [r["cases"][key] for r in reports]
            label = pair_label(*(v[key, rival] for v in verdicts), rival.title())
            counts[label] += 1
            cpu = [percent(c["cpu_ns"]["vela"]["median"] / c["cpu_ns"][rival]["median"])
                   for c in cases]
            name = key
            if "workers" in cases[0]:
                workers = cases[0]["workers"]
                name = "1 worker" if workers == 1 else f"{workers} workers"
            row = [name, *cpu, label]
            if wall:
                row += [percent(wall_median(c, "vela") / wall_median(c, rival))
                        for c in cases]
            print("| " + " | ".join(row) + " |")
    print(f"\nVela won {counts['Vela']} of {sum(counts.values())} twice. "
          f"{rival.title()} won {counts[rival.title()]} twice. "
          f"{counts['inconclusive']} stayed inconclusive and {counts['changed']} changed verdict.")


def elapsed_section(load, rival):
    runs = [load(f) for f in ("full", "full-repeat", "full-3", "full-4")]
    check(len({r["time_utc"] for r in runs}) == 4, "distinct times")
    for run in runs:
        replay_full(run)
        check(run["environment"] == runs[0]["environment"], "matching builds")
    rows = {}
    for key in runs[0]["cases"]:
        times = [r["cases"][key]["median_ns"] for r in runs]
        rows[key] = [t["vela"] / t[rival] for t in times]
    leads = [sum(x < 1 for x in col) for col in zip(*rows.values())]
    lower = sum(max(r) < 1 for r in rows.values())
    higher = sum(min(r) > 1 for r in rows.values())
    name = rival.title()
    tally = Counter(elapsed_label(r, name) for r in rows.values())
    print("\n## All 41 pinned Blood workloads\n")
    print(f"Vela had the lower median on {', '.join(map(str, leads))} rows respectively. "
          f"Across all four runs Vela led on {lower}, {name} led on {higher} and "
          f"{len(rows) - lower - higher} had mixed ranks or ties.\n")
    print(f"Requiring at least 3% less elapsed time than the other program in **each** run leaves "
          f"{tally['Vela']} for Vela, {tally[name]} for {name} and "
          f"{tally['close or mixed']} close or mixed. This descriptive check uses no sign test. "
          "Each run includes all six language orders, with five calls per process.\n")
    print("| Case | Run 1 | Run 2 | Run 3 | Run 4 | 3% in all four |")
    print("| --- | ---: | ---: | ---: | ---: | --- |")
    for key, ratios in sorted(rows.items(), key=lambda item: median(item[1]), reverse=True):
        print(f"| `{key}` | " + " | ".join(map(percent, ratios))
              + f" | {elapsed_label(ratios, name)} |")


def build_costs(load, rival):
    print("\n## Build observations\n")
    print("Both compilers were already built. The first run supplies file sizes and the "
          "two runs supply the midpoint of the two build times. These observations exclude "
          "installed libraries. They say little about incremental builds or editor latency.\n")
    name = rival.title()
    print(f"| Case | Vela KiB | {name} KiB | Vela ms | {name} ms |")
    print("| --- | ---: | ---: | ---: | ---: |")
    for suite in ("apps", "http", "structured", "tcp", "fanout"):
        a, b = [load(s)["cases"] for s in (suite, suite + "-repeat")]
        for case in a:
            sizes, times = [], []
            for lang in ("vela", rival):
                builds = [r[case]["builds"][lang] for r in (a, b)]
                sizes.append(f"{builds[0]['executable_bytes'] / 1024:.1f}")
                times.append(f"{median(r['build_wall_ns'] for r in builds) / 1e6:.1f}")
            print("| " + " | ".join([case, *sizes, *times]) + " |")


def report(folder, rival):
    def load(name):
        return json.loads((folder / f"{name}.json").read_bytes())

    env = load("upstream")["environment"]
    print(f"# Vela versus {rival.title()}\n")
    print(f"{env['cpu']} · {env['os']} · {env[rival]}\n")
    print(f"Each percentage is Vela’s median time divided by {rival.title()}’s median "
          "time, minus one. Negative is faster for Vela. Strict CPU results require a CPU gap of at least "
          "3% relative to the rival and a corrected paired sign test. Both runs must agree. Elapsed time "
          "is descriptive. The suites overlap and have no combined score.")
    cpu_section(load, "Fresh processes", ("apps", "http", "structured", "tcp", "fanout"),
                rival, wall=True)
    cpu_section(load, "SQLite notebook server", ("web", "pool"), rival, wall=True)
    print("\nServer CPU includes all workers. Wall time per request is batch time divided "
          "by 64, a measure of throughput. These measurements do not show tail latency.")
    if (folder / "bulk.json").exists():
        replay_bulk(load("bulk"), load("bulk-repeat"))
        cpu_section(load, "Additional controlled inputs", ("bulk",), rival, wall=True)
        print("\nExpense labels give database page sizes in bytes. Every program started "
              "from a copy of the same empty database and imported 4,507 purchases plus "
              "100 updates. TCP labels give the total bytes in one random stream. The "
              "client socket settings differ. These tests are separate from the ten apps.")
    elapsed_section(load, rival)
    cpu_section(load, "Three Blood workloads with separate CPU measurements", ("upstream",), rival)
    cpu_section(load, "Vela kernels", ("kernels",), rival)
    build_costs(load, rival)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--rival", choices=("blood", "rust"), default="blood")
    args = parser.parse_args()
    report(args.folder, args.rival)
