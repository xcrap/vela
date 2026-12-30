"""Recompute the five-arm CLI medians and check the recorded orders and answers."""
from collections import Counter
import json
import math
from pathlib import Path
import statistics
import sys

TASKS = {
    "source": ("rg", "baseline"), "folder": ("rg", "baseline"),
    "regex": ("rg", "grep"), "column": ("gawk", "mawk"), "filter": ("jq", "jaq"),
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def replay(doc):
    checks = doc["checks"]
    require(doc["descriptive_wall_includes_process_start"] and doc["rounds"] == 20, "wrong protocol")
    require(checks["source"] == "supplied" and checks["scale"] == "full", "wrong input selection")
    require(not checks["build_errors"] and doc["rows"].keys() == TASKS.keys(), "missing task or build")
    for task, others in TASKS.items():
        row = doc["rows"][task]
        names = {"vela", "blood", "rust", *others}
        require(all(row[k].keys() == names for k in ("commands", "seconds", "median")), task)
        orders = row["order"]
        require(len(orders) == 20 and all(sorted(t) == sorted(names) for t in orders), task + " order")
        for column in zip(*orders):
            require(Counter(column) == Counter(dict.fromkeys(names, 4)), task + " positions")
        pairs = Counter(pair for t in orders for pair in zip(t, t[1:]))
        require(len(pairs) == 20 and set(pairs.values()) == {4}, task + " predecessors")
        for name in sorted(names):
            status = checks["rows"][task][name]
            require(status in ("ok", "ok (normalized order)"), task + " " + name)
            values = row["seconds"][name]
            require(len(values) == 20 and all(math.isfinite(x) and x > 0 for x in values), task + " samples")
            median = statistics.median(values)
            require(median == row["median"][name], task + " median")
            print(f"{task:7} {name:8} {1000 * median:9.3f} ms")


if __name__ == "__main__":
    path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name("wall.json")
    replay(json.loads(path.read_text()))
