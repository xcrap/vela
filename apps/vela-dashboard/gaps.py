#!/usr/bin/env python3
"""Explain missing strict CPU wins in a repeated Vela benchmark snapshot."""
import argparse
import json
from pathlib import Path

from prepare import check_cpu_repeat, check_app_repeat, check_web_repeat, check_repeat


def explain(report, workload, rival):
    data = report["cases"][workload]["vs"][rival]
    won, lost = data["paired_faster"], data["paired_slower"]
    delta = data["vela_time_over_rival"] - 1
    reasons = []
    if data["vela_time_over_rival"] > 1 - report["minimum_fraction"]:
        reasons.append("margin")
    if won <= lost or data["sign_test_p"] > report["per_comparison_alpha"]:
        reasons.append("pairs")
    if (data["verdict"] == "win") != (not reasons):
        raise ValueError(f"{workload} vs {rival} has an inconsistent verdict")
    details = " + ".join(reasons) or "win"
    return f"{delta:+.2%} · {won}/{won + lost} · {details}"


def gaps(folder):
    for name in ("apps", "http", "structured", "tcp", "fanout", "web", "pool", "kernels", "upstream"):
        other = "repeat" if name == "kernels" else name + "-repeat"
        reports = [json.loads((folder / (key + ".json")).read_text()) for key in (name, other)]
        if name in ("web", "pool"):
            check_web_repeat(*reports)
        elif name == "upstream":
            check_repeat(*reports)
        elif name == "kernels":
            check_cpu_repeat(*reports)
        else:
            check_app_repeat(*reports)
        for key in ("minimum_fraction", "per_comparison_alpha"):
            if reports[0][key] != reports[1][key]:
                raise ValueError(f"{name} has different {key} in repeat")
        for workload in reports[0]["cases"]:
            for rival in ("blood", "rust"):
                cells = [explain(report, workload, rival) for report in reports]
                if not all(report["cases"][workload]["vs"][rival]["verdict"] == "win"
                           for report in reports):
                    yield f"| `{workload}` | {rival.title()} | {cells[0]} | {cells[1]} |"


def table(folder):
    rows = list(gaps(folder))
    if not rows:
        return "Every strict comparison won twice."
    return "\n".join(["| Workload | Rival | First run | Repeat |", "| --- | --- | --- | --- |", *rows])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    try:
        print(table(parser.parse_args().folder))
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))
