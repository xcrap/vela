#!/usr/bin/env python3
"""Make a compact dashboard input from an unmodified Vela kernel report."""
import argparse
from collections import Counter
import datetime
import hashlib
import json
import math
from pathlib import Path

from full_bvr import leaders, prepare_checks, prepare_full

TITLES = {
    "fib": "Fibonacci", "lcg": "Linear recurrence", "remainder": "Changing divisor",
    "hailstone": "Hailstone", "strings": "UTF-8 formatting", "structs": "Struct updates",
    "heap": "Heap histogram", "modules": "Imported fees", "signed": "Signed motion",
    "smooth": "Float smoothing", "window": "Rolling sum", "counts": "Dictionary counts",
    "web_notes": "1 worker · 1 client", "web_notes_4": "4 workers · 4 clients",
    "packets": "Checked packets",
    "vec_sum_i64": "Vector sum", "u64_to_str": "Unsigned decimal", "vec_index_write": "Indexed writes",
    "textstat": "Text statistics", "ledger": "Ledger", "manifest": "JSON manifest",
    "balance": "SQLite balance", "tokens": "Tokens", "expenses": "Expenses",
    "http": "HTTP GET", "http-patch": "HTTP PATCH", "tcp": "Binary TCP", "fanout": "Four TCP streams",
}


def durations(case, languages):
    times = {lang: case["cpu_ns"][lang]["median"] / 1e6 for lang in languages}
    if any(not math.isfinite(value) or value <= 0 for value in times.values()):
        raise ValueError("Expected finite positive medians")
    times["maximum"] = max(times.values())
    return {lang: f"{v:.3f}" if v >= 0.01 else f"{v:.3g}" for lang, v in times.items()}


def comparison(native, reports, languages=("vela", "blood", "rust", "c", "php")):
    rows = {}
    checked = 0
    for report in reports:
        if any(native["environment"][key] != report["environment"][key]
               for key in ("cpu", "architecture", "vela", "blood", "rust")):
            raise ValueError("Supplement uses a different CPU or compiler")
        if report["rounds"] != reports[0]["rounds"] or report["rounds"] <= 0:
            raise ValueError("Expected matching, nonzero round counts")
        if rows.keys() & report["cases"].keys():
            raise ValueError("Duplicate comparison workload")
        rows.update(report["cases"])
        if "preflight_cases" in report:
            checked += report["preflight_cases"]
        else:
            checked += sum(row["preflight_cases"] for row in report["cases"].values())
    section = {"size": str(len(rows)), "rounds": str(reports[0]["rounds"]), "checked": str(checked)}
    outcomes = Counter()
    for i, (name, case) in enumerate(rows.items()):
        row = durations(case, languages)
        row["name"] = TITLES.get(name, name)
        for rival in ("blood", "rust"):
            result = case["vs"][rival]["verdict"]
            if result not in ("win", "loss", "inconclusive"):
                raise ValueError(f"Unknown verdict for {name} vs {rival}")
            row["vs_" + rival] = result
            outcomes[result] += 1
        section[str(i)] = row
    section["comparisons"] = str(2 * len(rows))
    for verdict in ("win", "loss", "inconclusive"):
        section[verdict] = str(outcomes[verdict])
    return section


def web_section(native, single, pool):
    if single["environment"] != pool["environment"]:
        raise ValueError("Web worker and pool use different builds")
    fingerprint = None
    for report, name, count in [(single, "web_notes", 1), (pool, "web_notes_4", 4)]:
        if set(report["cases"]) != {name} or not report["primary_clock"].startswith("server process"):
            raise ValueError("Expected the two server CPU reports")
        case = report["cases"][name]
        if (case["workers"], case["concurrent_clients"]) != (count, count):
            raise ValueError("Wrong number of workers or clients")
        current = tuple(case[k] for k in ("requests_per_batch", "fixture_rows",
                                          "database_sha256", "output_sha256", "output_bytes"))
        if fingerprint is not None and current != fingerprint:
            raise ValueError("Web worker and pool used different data")
        fingerprint = current
    return comparison(native, [single, pool], ("vela", "blood", "rust"))


def check_cpu_repeat(first, second):
    if first["time_utc"] == second["time_utc"]:
        raise ValueError("Provide two distinct CPU runs")
    for key in ("environment", "primary_clock", "rounds", "minimum_fraction", "per_comparison_alpha"):
        if first[key] != second[key]:
            raise ValueError(f"Different CPU {key} in repeat")
    if first["cases"].keys() != second["cases"].keys():
        raise ValueError("Different CPU workloads in repeat")


def wins(reports):
    return {(name, rival) for report in reports for name, case in report["cases"].items()
            for rival in ("blood", "rust") if case["vs"][rival]["verdict"] == "win"}


def check_web_repeat(first, second):
    check_cpu_repeat(first, second)
    for name, case in first["cases"].items():
        for key in ("requests_per_batch", "fixture_rows", "database_sha256", "output_sha256",
                    "output_bytes", "workers", "concurrent_clients", "warmup_per_client", "preflight_cases"):
            if case[key] != second["cases"][name][key]:
                raise ValueError(f"Different {name} {key} in repeat")


def check_app_repeat(first, second):
    check_cpu_repeat(first, second)
    for name, case in first["cases"].items():
        fields = ["input_sha256", "input_bytes", "preflight_cases", "output"]
        if name == "http-patch":
            fields.extend(("request_method", "request_bytes", "request_sha256"))
        elif name == "fanout" or "streams" in case or "streams" in second["cases"][name]:
            fields.extend(("streams", "bytes_per_stream"))
        for key in fields:
            if case[key] != second["cases"][name][key]:
                raise ValueError(f"Different {name} {key} in repeat")


def check_repeat(first, second):
    if first["time_utc"] == second["time_utc"]:
        raise ValueError("Provide two distinct BVR runs")
    if first["cases"].keys() != second["cases"].keys():
        raise ValueError("Different BVR workloads in repeat")
    for key in ("upstream_commit", "checksums", "rounds", "minimum_fraction", "per_comparison_alpha"):
        if first[key] != second[key]:
            raise ValueError(f"Different BVR {key} in repeat")
    for key in ("source_sha256", "vela_assembly_sha256"):
        if first["environment"][key] != second["environment"][key]:
            raise ValueError("BVR repeat belongs to a different build")


def summarize(report, replay=None):
    if report["primary_clock"] != "cpu_ns" or not report["cases"]:
        raise ValueError("Expected a nonempty kernel report with thread CPU timings")
    env = report["environment"]
    stamp = datetime.datetime.fromisoformat(report["time_utc"].replace("Z", "+00:00"))
    summary = {
        "stamp": stamp.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d · %H:%M UTC"),
        "system": f"{env['cpu']} · {env['os']} · {env['architecture']}",
        "versions": "  /  ".join(env[lang] for lang in ("vela", "blood", "rust")),
        "rounds": str(report["rounds"]),
        "checked": str(report["preflight_cases"]),
        "margin": f"{report['minimum_fraction']:.1%}",
        "alpha": f"{report['per_comparison_alpha']:.6g}",
        "size": str(len(report["cases"])),
    }
    outcomes = Counter()
    if replay:
        if set(replay["cases"]) != set(report["cases"]):
            raise ValueError("Replay workloads must match the native report")
        summary["replay"] = {"rounds": str(replay["rounds"]),
                             "tools": replay["environment"]["clang"] + " / PHP " + replay["environment"]["php"]}
    for i, (name, case) in enumerate(report["cases"].items()):
        row = {"name": TITLES.get(name, name)}
        row.update(durations(case, ("vela", "blood", "rust")))
        if replay:
            replay_row = durations(replay["cases"][name], ("vela", "c", "php"))
            replay_row["name"] = row["name"]
            summary["replay"][str(i)] = replay_row
        for rival in ("blood", "rust"):
            verdict = case["vs"][rival]["verdict"]
            if verdict not in ("win", "loss", "inconclusive"):
                raise ValueError(f"Unknown verdict for {name} vs {rival}")
            outcomes[verdict] += 1
            row["vs_" + rival] = verdict
        summary[str(i)] = row
    summary["comparisons"] = str(2 * len(report["cases"]))
    for verdict in ("win", "loss", "inconclusive"):
        summary[verdict] = str(outcomes[verdict])
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("--web", nargs=2, type=Path, metavar=("SINGLE", "POOL"),
                        help="matched native notebook with one worker and four workers")
    parser.add_argument("--web-repeat", nargs=2, type=Path, metavar=("SINGLE", "POOL"),
                        help="second run of both server comparisons")
    parser.add_argument("--kernel-repeat", type=Path, help="second run of these kernels")
    parser.add_argument("--replay", type=Path, help="supplemental C and PHP report from bench/extra.py")
    parser.add_argument("--upstream", type=Path, help="Blood BVR report from bench/upstream/run.py")
    parser.add_argument("--upstream-repeat", type=Path, help="second run of the same BVR build")
    parser.add_argument("--full", type=Path, help="all 41 descriptive Blood BVR wall-time rows")
    parser.add_argument("--full-repeat", type=Path, help="second run of all 41 Blood rows")
    parser.add_argument("--full-checks", type=Path, nargs=2, metavar=("THIRD", "FOURTH"),
                        help="additional pair of complete 41-workload runs")
    parser.add_argument("--apps", nargs="+", type=Path, metavar="REPORT", help="CLI, HTTP GET and optional TCP, fanout and HTTP PATCH comparisons")
    parser.add_argument("--apps-repeat", nargs="+", type=Path, metavar="REPORT",
                        help="second run of the same CLI, HTTP GET and optional TCP, fanout and HTTP PATCH comparisons")
    args = parser.parse_args()
    if args.web_repeat and not args.web:
        parser.error("--web-repeat needs the first --web reports")
    if args.full_repeat and not args.full:
        parser.error("--full-repeat needs the first --full report")
    if args.full_checks and not args.full_repeat:
        parser.error("--full-checks needs --full and --full-repeat")
    if args.apps_repeat and not args.apps:
        parser.error("--apps-repeat needs the first --apps reports")
    if args.apps and len(args.apps) not in (2, 3, 4, 5):
        parser.error("--apps needs CLI and HTTP GET reports, optionally followed by TCP, fanout and HTTP PATCH")
    if args.apps_repeat and len(args.apps_repeat) != len(args.apps):
        parser.error("provide a repeat for every application report")
    if args.upstream_repeat and not args.upstream:
        parser.error("--upstream-repeat needs the first --upstream report")
    try:
        native = args.report.read_bytes()
        replay = None
        if args.replay:
            replay = json.loads(args.replay.read_bytes())
            if replay["environment"]["input_sha256"] != hashlib.sha256(native).hexdigest():
                raise ValueError("Replay belongs to another native report")
        report = json.loads(native)
        data = summarize(report, replay)
        if args.web:
            workers = [json.loads(path.read_bytes()) for path in args.web]
            data["web"] = web_section(report, *workers)
            if args.web_repeat:
                again = [json.loads(path.read_bytes()) for path in args.web_repeat]
                for first, second in zip(workers, again):
                    check_web_repeat(first, second)
                data["web_repeat"] = web_section(report, *again)
        if args.kernel_repeat:
            again = json.loads(args.kernel_repeat.read_bytes())
            check_cpu_repeat(report, again)
            data["kernel_repeat"] = summarize(again)
        if args.upstream:
            bvr = json.loads(args.upstream.read_bytes())
            if set(bvr["cases"]) != {"vec_sum_i64", "u64_to_str", "vec_index_write"}:
                raise ValueError("Expected the three Blood BVR workloads")
            data["upstream"] = comparison(report, [bvr])
            if args.upstream_repeat:
                repeat = json.loads(args.upstream_repeat.read_bytes())
                check_repeat(bvr, repeat)
                data["repeat"] = comparison(report, [repeat])
        if args.full:
            full = json.loads(args.full.read_bytes())
            if args.upstream and full["upstream_commit"] != bvr["upstream_commit"]:
                raise ValueError("BVR reports use different Blood revisions")
            data["full"] = prepare_full(report, full)
            if args.full_repeat:
                second = json.loads(args.full_repeat.read_bytes())
                if (second["time_utc"] == full["time_utc"] or second["environment"] != full["environment"]
                        or second["orders_per_row"] != full["orders_per_row"]):
                    raise ValueError("Expected distinct full BVR runs with matching builds and orders")
                data["full_repeat"] = prepare_full(report, second)
                data["full"]["led_twice"] = str(len(leaders(full) & leaders(second)))
                if args.full_checks:
                    checks = [json.loads(p.read_bytes()) for p in args.full_checks]
                    data["full_checks"] = prepare_checks(report, full, second, *checks)
        if args.apps:
            apps = [json.loads(p.read_bytes()) for p in args.apps]
            data["apps"] = comparison(report, apps)
            if args.apps_repeat:
                again = [json.loads(p.read_bytes()) for p in args.apps_repeat]
                for first, second in zip(apps, again):
                    check_app_repeat(first, second)
                data["apps_repeat"] = comparison(report, again)
                data["apps"]["won_twice"] = str(len(wins(apps) & wins(again)))
    except (OSError, KeyError, TypeError, ValueError, OverflowError) as error:
        parser.error(f"Cannot prepare {args.report}: {error}")
    print(json.dumps(data, ensure_ascii=False, indent=2))
