"""Judge two independent Apple Silicon stream reports.

A strict win needs a CPU-time median at least 3% below the rival, a repeatable
lead over paired turns, and the same result in both runs. This is the rule of
bench/run.py with its sign test. Cycles are judged the same way and reported
beside CPU time, because other work on the Mac changes clock speed and core
choice. Everything else is a tie or a loss and is printed as such.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import sys

BENCH = Path(__file__).resolve().parents[2]
CLOCKS = {"cpu_ns": ("CPU ms", 1e-6), "cycles": ("cycles (M)", 1e-6)}


def native():
    """Load bench/run.py. Its name collides with the runner beside this file."""
    sys.path.append(str(BENCH))
    spec = importlib.util.spec_from_file_location("native_run", BENCH / "run.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def judge(reports, compare, clock="cpu_ns", ours="vela", rivals=None, factors=None):
    """Return {file: {rival: {verdict, ratios, runs}}} for two reports.

    Name the rivals for a report with controls, which holds more programs than
    belong in one comparison. The factors scale the times of a rival, for one
    whose fastest known build was not the one measured.
    """
    first, second = reports
    for key in ("binaries_sha256", "inputs_sha256", "commands"):
        if first[key] != second[key]:
            raise ValueError(f"the reports differ in {key}")
    if first["rows"].keys() != second["rows"].keys() or first == second:
        raise ValueError("use two separate runs over the same files")
    rivals = rivals or [name for name in first["commands"] if name != ours]
    pairs = sum(rival in row["counters"] for row in first["rows"].values() if ours in row["counters"] for rival in rivals)
    result = {}
    for name in first["rows"]:
        rows = [r["rows"][name] for r in reports]
        cells = result[name] = {}
        for rival in rivals:
            if rival not in rows[0]["counters"]:
                continue
            if any(ours not in row["counters"] for row in rows):
                cells[rival] = {"verdict": "loss", "reason": rows[0]["unsupported"][ours]}
                continue
            factor = (factors or {}).get(rival, 1)
            runs = [compare(row["counters"][ours][clock], [n * factor for n in row["counters"][rival][clock]], 0.05 / pairs)
                    for row in rows]
            found = {r["verdict"] for r in runs}
            cells[rival] = {"verdict": found.pop() if len(found) == 1 else "inconclusive",
                            "ratios": [r["vela_time_over_rival"] for r in runs], "runs": runs}
    return result


def table(reports, results, clock, ours="vela"):
    title, scale = CLOCKS[clock]
    names = list(reports[0]["commands"])
    rivals = [n for n in names if n != ours]
    yield (f"| File, {title} | " + " | ".join(names) + " | " +
           " | ".join(f"{ours} / {r}" for r in rivals) + " |")
    yield "| --- |" + " ---: |" * len(names) + " --- |" * len(rivals)
    for file, cells in results.items():
        rows = [r["rows"][file] for r in reports]
        out = []
        for name in names:
            out.append(" / ".join(f"{row['median'][name][clock] * scale:.1f}" for row in rows)
                       if name in rows[0]["median"] else rows[0]["unsupported"][name])
        for rival in rivals:
            cell = cells[rival]
            ratios = ", ".join(f"{r:.3f}" for r in cell.get("ratios", []))
            out.append(f"{cell['verdict']} {ratios}".strip())
        yield f"| {file} | " + " | ".join(out) + " |"


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("reports", type=Path, nargs=2)
    ap.add_argument("--ours", default="vela", help="program to judge, for reports with controls")
    ap.add_argument("--strict", action="store_true", help="exit 2 unless every CPU comparison is a win")
    args = ap.parse_args()
    data = [json.loads(p.read_text()) for p in args.reports]
    wins = {}
    for clock in CLOCKS:
        found = judge(data, native().compare, clock, args.ours)
        print("\n".join(table(data, found, clock, args.ours)))
        verdicts = [c["verdict"] for cells in found.values() for c in cells.values()]
        wins[clock] = all(v == "win" for v in verdicts)
        print(f"\n{CLOCKS[clock][0]}: " +
              ", ".join(f"{verdicts.count(v)} {v}" for v in ("win", "loss", "inconclusive")) + "\n")
    print("Strict result", "PASS" if wins["cpu_ns"] else "FAIL")
    sys.exit(2 if args.strict and not wins["cpu_ns"] else 0)
