"""Compare Vela builds on fifteen unmodified workloads from the 41-row suite."""
import argparse
import json
import os
from pathlib import Path
import re
import resource
import statistics
import sys

HERE = Path(__file__).resolve().parent
BENCH = HERE.parents[2]
# Use the checked-out compiler, fixture paths and build scripts for each worker.
sys.path.insert(0, str(Path.cwd() if "--build" in sys.argv else BENCH.parent))
from bench.upstream.full.build import build_vela, compiler_info, setup, sha
from bench.upstream.full.run import run_one


ROWS = ("bitset_and", "service_dispatch", "closure_hof_chain", "fails_propagate", "u64_to_str", "str_to_u64",
        "wire_varint_codec", "alloc_churn_mixed", "arena_alloc_20k", "nested_map_vec_mut",
        "json_parse", "nbody",
        "str_push", "str_join", "str_split_lines")
SCHEDULE = [("before", "after"), ("after", "before")] * 6
REPORTS = {"before": BENCH / "results/v0.9-linux-lifetimes/full.json", "after": HERE.parent / "full.json"}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def build(path):
    path.mkdir()
    setup()
    metadata = build_vela(path) | compiler_info()
    (path / "env.json").write_text(json.dumps(metadata, indent=2))


def collect(before, after, arena):
    golden = setup()
    programs = {"before": before, "after": after}
    data = {"builds": {}, "order": SCHEDULE * (8 if arena else 1), "cases": {}}
    data["cpus"] = sorted(os.sched_getaffinity(0))
    if arena:
        data["cpu"], = data["cpus"]
        data["process_us"] = []
    workloads = ("arena_alloc_20k",) if arena else ROWS
    for arm, folder in programs.items():
        metadata = json.loads((folder / "env.json").read_bytes())
        require(sha(folder / "program.s") == metadata["assembly_sha256"], arm + " listing")
        data["builds"][arm] = {"environment": metadata, "sha256": sha(folder / "vx")}
        for name in workloads:
            run_one(folder, "vela", name, golden[name], check=True)
    for name in workloads:
        samples, faults, process = [], [], []
        for order in data["order"]:
            times, counts, cpu_us = {}, {}, {}
            for k in order:
                # The child reports its own elapsed time. The outer
                # counter includes startup, input setup and all passes.
                start = resource.getrusage(resource.RUSAGE_CHILDREN)
                times[k] = run_one(programs[k], "vela", name, golden[name])
                end = resource.getrusage(resource.RUSAGE_CHILDREN)
                counts[k] = end.ru_minflt - start.ru_minflt
                seconds = (end.ru_utime - start.ru_utime) + (end.ru_stime - start.ru_stime)
                cpu_us[k] = round(seconds * 1e6)
            process.append(cpu_us)
            samples.append(times)
            faults.append(counts)
        row = {"checksum": golden[name], "samples": samples, "minor_faults": faults}
        if arena:
            data["process_us"] = process
        else:
            row["process_us"] = process
        data["cases"][name] = row
    return data


def replay(data, arena=False):
    workloads = ("arena_alloc_20k",) if arena else ROWS
    schedule = SCHEDULE * (8 if arena else 1)
    require(list(map(tuple, data["order"])) == schedule, "order")
    require(data["builds"]["before"]["sha256"] != data["builds"]["after"]["sha256"], "identical workers")
    require(tuple(data["cases"]) == workloads, "workloads")
    require(data["builds"].keys() == REPORTS.keys(), "builds")
    for arm, path in REPORTS.items():
        full = json.loads(path.read_bytes())
        require(re.fullmatch(r"[a-f0-9]{64}", data["builds"][arm]["sha256"]), arm + " executable hash")
        require(data["builds"][arm]["sha256"] == full["environment"]["binary_sha256"]["vx"],
                arm + " executable does not match the full comparison")
        env = data["builds"][arm]["environment"]
        require(env["vela_driver"] == "self-hosted" and env["vela_tools_sha256"], "compiler")
        metadata = {"assembly_sha256", "formatter", "blake3_c", "blake3_provider", "zstd", "vela_driver",
                    "vela_tools_sha256", "runtime_flags", "cc_flags", "cc", "cxx", "sha256_provider"}
        require(env == {k: full["environment"][k] for k in metadata},
                arm + " build does not match the full comparison")
        require(full["samples_per_process"] == 5, "samples per process")
        for key in workloads:
            require(data["cases"][key]["checksum"] == full["cases"][key]["checksum"], key)
    cpus = data["cpus"]
    require(cpus and all(type(c) is int and c >= 0 for c in cpus) and cpus == sorted(set(cpus)), "affinity")
    if arena:
        require(type(data["cpu"]) is int and [data["cpu"]] == cpus, "arena CPU")
    print("workload,before_ms,after_ms,change,quicker_pairs")
    for name, row in data["cases"].items():
        process = data["process_us"] if arena else row["process_us"]
        require(len(process) == len(schedule), name + " process count")
        for sample, order in zip(process, schedule):
            require(tuple(sample) == order and all(type(t) is int and t > 0 for t in sample.values()),
                    name + " process CPU time")
        times = row["samples"]
        faults = row["minor_faults"]
        require(len(times) == len(faults) == len(schedule), name)
        for sample, order in zip(faults, schedule):
            require(tuple(sample) == order and all(type(n) is int and n >= 0 for n in sample.values()),
                    name + " minor faults")
        for sample, order in zip(times, schedule):
            require(tuple(sample) == order and all(type(t) is int and t > 0 for t in sample.values()), name)
        a, b = [statistics.median(s[k] for s in times) / 1e6 for k in ("before", "after")]
        wins = sum(s["after"] < s["before"] for s in times)
        print(f"{name},{a:.4f},{b:.4f},{b/a - 1:+.1%},{wins}/{len(times)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--build", type=Path, help="build the current checkout's worker in a new directory")
    action.add_argument("--run", type=Path, nargs=3, metavar=("BEFORE", "AFTER", "OUTPUT"))
    action.add_argument("--replay", type=Path, default=HERE / "paired.json")
    parser.add_argument("--arena-only", action="store_true",
                        help="compare 96 pairs on one CPU and record whole-process CPU time")
    args = parser.parse_args()
    if args.build:
        return build(args.build.resolve())
    if args.run:
        before, after, path = args.run
        require(not path.exists(), "use a fresh report path")
        data = collect(before.resolve(), after.resolve(), args.arena_only)
        replay(data, args.arena_only)
        with path.open("x") as f:
            json.dump(data, f, indent=2)
            f.write("\n")
    else:
        replay(json.loads(args.replay.read_bytes()), args.arena_only)


if __name__ == "__main__":
    main()
