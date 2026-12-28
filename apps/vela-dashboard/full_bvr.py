"""Validate the independent three-language, elapsed-time Blood BVR report."""
import hashlib
from itertools import permutations
import math
from pathlib import Path
from statistics import median

GOLDEN = Path(__file__).resolve().parents[2] / "bench/upstream/full/sums.tsv"
REVISION = "41b020de0f8213cccfbd1d538d937ca0eb4b9c1a"
LANGS = ("vela", "blood", "rust")


def leaders(report):
    """Compare unrounded times. Ties do not count as a lead."""
    return {name for name, row in report["cases"].items()
            if row["median_ns"]["vela"] < min(row["median_ns"][r] for r in ("rust", "blood"))}


def prepare_full(native, report):
    env, reference = report["environment"], native["environment"]
    if (env["hardware"] != reference["cpu"] or "macOS " + env["macos"] != reference["os"] or
            any(env[k] != reference[k] for k in (*LANGS, "clang"))):
        raise ValueError("Full BVR report uses a different CPU, OS or compiler")
    if (report["upstream_commit"] != REVISION or
            env["source_sha256"]["sums.tsv"] != hashlib.sha256(GOLDEN.read_bytes()).hexdigest()):
        raise ValueError("Full BVR report belongs to a different Blood revision or checksum set")
    rounds = report["orders_per_row"]
    if (report["metric"] != "median of per-process median elapsed ns" or
            report["strict_pass"] is not None or type(rounds) is not int or rounds not in (1, 6) or
            report["samples_per_process"] != 5):
        raise ValueError("Expected descriptive BVR wall times with five samples per process")

    expected = dict(line.split("\t") for line in GOLDEN.read_text().splitlines() if not line.startswith("#"))
    if len(expected) != 41 or not isinstance(report["cases"], dict) or expected.keys() != report["cases"].keys():
        raise ValueError("Expected all 41 distinct Blood BVR workloads")
    section = {"size": str(len(expected)), "rounds": str(rounds),
               "samples": str(report["samples_per_process"]), "revision": REVISION[:8]}
    for i, (name, checksum) in enumerate(expected.items()):
        case = report["cases"][name]
        samples = case["samples"]
        if case["checksum"] != checksum or len(samples) != rounds:
            raise ValueError(f"Incorrect BVR checksum or observation count for {name}")
        orders = {tuple(sample["order"]) for sample in samples}
        if len(orders) != rounds or not orders.issubset(permutations(LANGS)):
            raise ValueError(f"Incorrect BVR measurement order for {name}")
        for lang in LANGS:
            times = [s["wall_ns"][lang] for s in samples]
            if any(type(t) is not int or t <= 0 for t in times) or median(times) != case["median_ns"][lang]:
                raise ValueError(f"Invalid BVR wall times for {name} in {lang}")
        values = {lang: case["median_ns"][lang] / 1e6 for lang in LANGS}
        values["maximum"] = max(values.values())
        if not math.isfinite(values["maximum"]):
            raise ValueError(f"Nonfinite BVR median for {name}")
        section[str(i)] = {"name": name, **{k: f"{v:.4f}" if v >= 0.01 else f"{v:.4g}"
                                            for k, v in values.items()}}
    section["lowest"] = str(len(leaders(report)))
    return section


def prepare_checks(native, first, second, third, fourth):
    """Keep the original comparison intact and show an independent second pair."""
    rounds = [first, second, third, fourth]
    if len({r["time_utc"] for r in rounds}) != 4:
        raise ValueError("Expected four distinct BVR runs")
    if any(r["environment"] != first["environment"] or r["orders_per_row"] != 6 for r in rounds):
        raise ValueError("Expected matching BVR builds with all six measurement orders")
    sections = [prepare_full(native, r) for r in (third, fourth)]
    both = leaders(third) & leaders(fourth)
    all_four = leaders(first) & leaders(second) & both
    return {"third": sections[0], "fourth": sections[1], "size": sections[0]["size"],
            "led_checks": str(len(both)), "led_all": str(len(all_four))}
