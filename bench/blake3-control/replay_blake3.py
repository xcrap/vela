"""Check the BLAKE3 diagnostic without launching the native workers."""
from collections import Counter
import json
from hashlib import sha256
from pathlib import Path
from statistics import median
import random
import sys


def check(ok, message):
    if not ok:
        raise ValueError(message)


def verify(path, suite):
    data = json.loads(path.read_bytes())
    cases = {"blood", "vela", "rust", "c0", "c8", "c16", "c64", "c128"}
    expected = dict(line.split("\t") for line in (suite / "sums.tsv").read_text().splitlines() if not line.startswith("#"))
    check(data["row"] == "blake3_16mb" and data["checksum"] == expected["blake3_16mb"], "pinned output")
    check(data["offsets"] == {f"c{o}": o for o in (0, 8, 16, 64, 128)}, "offsets")
    check(data["rounds_per_phase"] == len(data["rounds"]) == 16 and data["calls_per_process"] == 5, "sample plan")
    check(data["seed"] == 13061 and set(data["medians"]) == cases, "worker plan")
    rng = random.Random(data["seed"])
    order = ["vela", "rust", "blood", *data["offsets"]]
    groups = []
    for _ in range(2):
        names = rng.sample(order, len(order))
        for i in rng.sample(range(len(names)), len(names)):
            groups.append((names[i:] + names[:i], rng.sample(["clock", "counters"], 2)))
    for group, (order, phases) in zip(data["rounds"], groups):
        check(group["order"] == order and group["phases"] == phases, "balanced launch order")
        for phase in phases:
            check(set(group["samples"][phase]) == cases, "workers")
            for name in cases:
                row = group["samples"][phase][name]
                check(row["median_ns"] > 0, "wall time")
                if name in data["offsets"]:
                    times = row["wall_ns"]
                    check(len(times) == 5 and min(times) > 0 and median(times) == row["median_ns"], "control samples")
                if phase == "clock":
                    check(row["process_cpu_ns"] == row["process_user_ns"] + row["process_system_ns"] > 0, "CPU totals")
                    check(row["process_wall_ns"] > 0, "process duration")
    for slot in range(len(cases)):
        check(Counter(g["order"][slot] for g in data["rounds"]) == Counter({k: 2 for k in cases}), "slot balance")
    fields = ("median_ns", "process_cpu_ns", "process_wall_ns", "instructions", "cycles")
    for case in cases:
        for field in fields:
            phase = "counters" if field in ("instructions", "cycles") else "clock"
            times = [g["samples"][phase][case][field] for g in data["rounds"]]
            result = None if None in times else median(times)
            check(data["medians"][case][field] == result, (case, field))
    env = data["environment"]
    for name in ("blake3_control.c", "blake3_control.py"):
        check(sha256(Path(__file__).with_name(name).read_bytes()).hexdigest() == env["source_sha256"][name], name)
    check(all(env["pilot_sha256"][f] == h for f, h in env["object_sha256"].items()), "object identity")
    print("BLAKE3 diagnostics passed. Checked 256 process records and all medians.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]), Path("bench/upstream/full"))
