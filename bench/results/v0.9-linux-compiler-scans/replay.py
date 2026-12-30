"""Recompute paired CPU ratios or extract one uncommitted checkpoint diff."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import sys


HERE = Path(__file__).resolve().parent


def check(ok, label):
    if not ok:
        raise ValueError(f"inconsistent {label}")


def cases(report):
    if "cases" in report:
        for name, row in report["cases"].items():
            check(len(row["cpu_ns"]) == report["pairs"], name)
            yield name, row["cpu_ns"], row["binary_sha256"]
    else:
        check(report["checksums"].keys() == report["cpu_ns"].keys(), "worker rows")
        for name, samples in report["cpu_ns"].items():
            yield name, samples, report["builds"]


def summary(name, samples, hashes):
    check(len(samples) >= 2 and len(samples) % 2 == 0, name)
    check(all(len(s) == 2 and all(type(t) == int and t > 0 for t in s) for s in samples), name)
    ratio = median(y / x for x, y in samples)
    before, after = [median(column) / 1e6 for column in zip(*samples)]
    faster = sum(y < x for x, y in samples)
    ties = sum(y == x for x, y in samples)
    control = " (identical)" if hashes[0] == hashes[1] else ""
    return f"| `{name}`{control} | {ratio:.4f} | {before:.3f} | {after:.3f} | {faster}/{len(samples)} | {ties} |"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--patch", choices=("r4", "r5"))
    args = parser.parse_args()
    builds = json.loads((HERE / "checkpoints.json").read_text())
    for name in ("r4", "r5"):
        diff = builds[name]["diff"]
        digest = hashlib.sha256(diff.encode()).hexdigest()
        check(builds[name]["revision"].endswith("+" + digest), name)
    if args.patch:
        sys.stdout.write(builds[args.patch]["diff"])
        return

    print("# Paired Vela-only CPU results")
    fixtures = {}
    selected = {}
    for path in sorted((HERE / "raw").glob("*.json")):
        report = json.loads(path.read_text())
        old, new, _ = path.stem.split("-")
        stages = [builds[old], builds[new]]
        check(report["revisions"] == [s["revision"] for s in stages], path)
        print(f"\n[{path.stem}](raw/{path.name})\n")
        print("| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |")
        print("| --- | ---: | ---: | ---: | ---: | ---: |")
        for name, samples, hashes in cases(report):
            if "cases" in report:
                binary = name
                row = report["cases"][name]
                reference = row["input_sha256"], row["output"]
            else:
                binary = "vx"
                reference = report["golden"], report["checksums"][name]
            check(fixtures.setdefault(name, reference) == reference, f"{name} inputs and answers")
            check(hashes == [s["binaries"][binary] for s in stages], path)
            print(summary(name, samples, hashes))
            if (old, new) == ("base", "ship"):
                # Both sessions use fresh processes after one warm-up per build.
                protocol = [report[k] for k in ("cpus", "order", "process", "warmup")]
                runs = selected.setdefault(name, {})
                check(len(samples) not in runs, f"{name} duplicate session")
                runs[len(samples)] = samples, hashes, protocol

    print("\n## Selected build across both sessions\n")
    print("| Workload | Median paired ratio | Before ms | After ms | Faster pairs | Ties |")
    print("| --- | ---: | ---: | ---: | ---: | ---: |")
    for name in ("particles", "vec_sum_i64", "alloc_churn_mixed", "nbody", "tokens"):
        first, hashes, method = selected[name][10]
        repeat, second_hashes, second_method = selected[name][20]
        check((hashes, method) == (second_hashes, second_method), f"{name} protocol")
        print(summary(name, first + repeat, hashes))


if __name__ == "__main__":
    main()
