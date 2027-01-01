"""Balanced run orders, verdicts and audits for bench/io/harness.py.

The rule is the one in bench/run.py. A strict win needs a median CPU time at
least 3% lower than the rival's and a two-sided sign test on the paired rounds
that passes after dividing 0.05 by the number of comparisons in the run. A loss
is the reverse. A gap under 3% is a tie. Anything else is inconclusive."""
import importlib.util
import itertools
import json
from pathlib import Path
import statistics
import sys

BENCH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BENCH))
spec = importlib.util.spec_from_file_location("vela_bench_run", BENCH / "run.py")
rule = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rule)
MARGIN = rule.MARGIN
RULE = {"margin": MARGIN, "alpha": 0.05, "test": "two-sided paired sign test, divided by the family of comparisons"}
CLOCKS = {"cpu": "cpu_ns", "wall": "wall_ns"}
SPREAD, EFFICIENCY = 0.10, 0.20


def orders(names):
    """Every permutation up to three names, then a Williams design, in which each
    name takes each position, and follows each other name, equally often."""
    names = list(names)
    n = len(names)
    if n <= 3:
        return [list(p) for p in itertools.permutations(names)]
    base = [(j + 1) // 2 if j % 2 else -j // 2 for j in range(n)]
    turns = [[names[(i + j) % n] for j in base] for i in range(n)]
    return turns + [t[::-1] for t in turns] if n % 2 else turns


def pairs(names):
    """Every comparison a case makes, as (ours, theirs)."""
    old = [(n[:-4] + " new", n) for n in names if n.endswith(" old") and n[:-4] + " new" in names]
    if old:
        return old
    ours = [n for n in names if n.startswith("vela")]
    return [(a, b) for a in ours for b in names if b not in ours]


def median(samples, key):
    return statistics.median(s[key] for s in samples)


def decide(ours, theirs, alpha):
    result = rule.compare(ours, theirs, alpha)
    if result["verdict"] == "inconclusive" and abs(result["vela_time_over_rival"] - 1) < MARGIN:
        result["verdict"] = "tie"
    return result


def noise(row, cores):
    """Reasons to distrust a row. They never change a verdict or hide it."""
    found = []
    for name, samples in row["samples"].items():
        values = [s["cpu_ns"] for s in samples]
        if len(values) > 1:
            low, middle, high = statistics.quantiles(values, n=4, method="inclusive")
            if high - low > SPREAD * middle:
                found.append(f"{name} CPU quartiles span {100 * (high - low) / middle:.0f}% of the median")
        slow = sum(s.get("efficiency_core_ns", 0) for s in samples)
        if slow > EFFICIENCY * sum(values):
            found.append(f"{name} spent {100 * slow / sum(values):.0f}% of its time on efficiency cores")
    load = max([max(h["load"], h.get("load_after", 0)) for h in row["holds"]] + row.get("loads", []))
    if load > cores:
        found.append(f"load average reached {load:.0f} on {cores} cores")
    return found


def judge(row, family, cores):
    row["medians"] = {n: {k: median(v, c) for k, c in CLOCKS.items()} for n, v in row["samples"].items()}
    row["versus"] = []
    for ours, theirs in pairs(list(row["samples"])):
        a, b = row["samples"][ours], row["samples"][theirs]
        row["versus"].append({"ours": ours, "theirs": theirs, **{
            k: decide([s[c] for s in a], [s[c] for s in b], RULE["alpha"] / family) for k, c in CLOCKS.items()}})
    row["noise"] = noise(row, cores)
    values = list(row["answers"].values())
    row["answers_differ"] = any(v != values[0] for v in values)
    return row


def show(row, out=print):
    holds = row["holds"]
    out(f"{row['case']}   {len(row['order'])} rounds in {len(holds)} holds, load {median(holds, 'load'):.0f}, "
        f"lock held {median(holds, 'held_s'):.2f} s and awaited {median(holds, 'waited_s'):.1f} s per hold")
    for name in sorted(row["medians"], key=lambda n: row["medians"][n]["cpu"]):
        cpu, wall = row["medians"][name]["cpu"], row["medians"][name]["wall"]
        rate = f"{row['bytes'] / wall:7.2f} GB/s" if row["bytes"] else ""
        peak = median(row["samples"][name], "max_rss") / 1e6
        kind = "" if name in row["native"] else "  (tool or library)"
        out(f"  {name:22} cpu {cpu / 1e6:9.2f} ms  wall {wall / 1e6:9.2f} ms  peak {peak:7.1f} MB {rate}{kind}")
    for v in row["versus"]:
        out(f"    {v['ours']} / {v['theirs']}: " + ", ".join(
            f"{k} {v[k]['vela_time_over_rival']:.3f} {v[k]['verdict']}" for k in CLOCKS))
    if row["answers_differ"]:
        out(f"    answers differ by design: {row['answers']}")
    for note in row["noise"]:
        out(f"    noisy: {note}")
    sys.stdout.flush()


def combined(report):
    """Verdict per comparison over every pass. Passes that disagree prove nothing."""
    found = {}
    for row in report["rows"]:
        for v in row["versus"]:
            key = (row["area"], row["case"], v["ours"], v["theirs"])
            item = found.setdefault(key, {"native": v["theirs"] in row["native"], "noisy": False,
                                          **{k: [] for k in CLOCKS}})
            item["noisy"] |= bool(row["noise"])
            for k in CLOCKS:
                item[k].append(v[k])
    for item in found.values():
        for k in CLOCKS:
            kinds = {v["verdict"] for v in item[k]}
            item[k] = {"verdict": kinds.pop() if len(kinds) == 1 and len(item[k]) == report["passes"] else "unrepeated",
                       "ratios": [v["vela_time_over_rival"] for v in item[k]]}
    return found


def strict(report):
    native = [v for v in combined(report).values() if v["native"]]
    return bool(native) and all(v["cpu"]["verdict"] == "win" for v in native)


def summary(report, out=print):
    found = combined(report)
    label = "new / old" if report["paired"] else "Vela / rival"
    out(f"\n{label}, lower is better. {report['passes']} pass(es), {report['family']} comparisons.")
    for (area, case, ours, theirs), v in found.items():
        cells = "  ".join(f"{k} {'/'.join(f'{r:.2f}' for r in v[k]['ratios']):>9} {v[k]['verdict']:12}" for k in CLOCKS)
        out(f"  {area + ': ' + case:44.44} {ours + ' / ' + theirs:30.30} {cells}"
            f"{'' if v['native'] else ' tool'}{' noisy' if v['noisy'] else ''}")
    for native in (True, False):
        chosen = [v["cpu"]["verdict"] for v in found.values() if v["native"] == native]
        if chosen:
            out(("CPU against native programs: " if native else "CPU against tools and libraries: ") + ", ".join(
                f"{chosen.count(k)} {k}" for k in ("win", "tie", "loss", "inconclusive", "unrepeated") if k in chosen))
    if report["passes"] == 1 and not report["paired"]:
        out("One pass cannot establish a repeatable win. Use --repeat 2 before publishing.")
    rounds = min(len(s) for r in report["rows"] for s in r["samples"].values())
    if 2 / 2 ** rounds > RULE["alpha"] / report["family"]:
        out(f"{rounds} rounds cannot reach significance over {report['family']} comparisons. Use more rounds.")


def lowered(state):
    """What holds back a process in this state from harness.priority(), or ""."""
    wrong = [f"nice {state['nice']}"] if state.get("nice") else []
    if state.get("background"):
        wrong.append("the background state of taskpolicy -b")
    if state.get("qos") in ("utility", "background", "maintenance"):
        wrong.append(f"the {state['qos']} QoS class")
    if state.get("disk") in ("throttle", "utility", "standard"):
        wrong.append(f"the {state['disk']} disk policy")
    return " and ".join(wrong)


def replay(report):
    """Recompute everything a report claims. Returns the inconsistencies."""
    wrong = []
    seen = {}
    if report.get("schema") not in (3, 4, 5):
        return ["unknown report version"]
    if report["schema"] > 4 and not report["complete"]:
        wrong.append(f"the run stopped early, after {len(report['rows'])} of {report['planned'] or 'an unknown number of'} rows")
    elif report["schema"] > 4 and len(report["rows"]) + sum("case" in f for f in report["failures"]) != report["planned"]:
        wrong.append(f"{len(report['rows'])} rows do not add up to the {report['planned']} that were planned")
    if report["rule"] != RULE:
        wrong.append("the report used a different rule")
    if report["failures"]:
        wrong.append(f"{len(report['failures'])} cases failed while measuring")
    if report.get("scale") == "full" and lowered(report["host"].get("priority", {})):
        wrong.append(f"everything ran with {lowered(report['host']['priority'])}")
    for row in report["rows"]:
        name = f"{row['area']}: {row['case']}"
        names = list(row["samples"])
        sizes = {len(v) for v in row["samples"].values()}
        rounds = list(range(len(row["order"])))
        # Version 3 took the lock once per round and did not number the rounds.
        held = [i for h in row["holds"] for i in h["rounds"]] if report["schema"] > 3 else list(range(len(row["holds"])))
        if sizes != {len(rounds)} or held != rounds or len(rounds) < report["rounds"] or len(row.get("loads", rounds)) != len(rounds):
            wrong.append(f"{name} is missing samples")
            continue
        if len(rounds) > 1 and len(row["holds"]) < 2:
            wrong.append(f"{name} ran in a single hold of the lock")
        turns = orders(names)
        if row["order"] != turns * (len(row["order"]) // len(turns)):
            wrong.append(f"{name} ran in an unbalanced order")
        if any(s[c] <= 0 for v in row["samples"].values() for s in v for c in CLOCKS.values()):
            wrong.append(f"{name} has a clock reading that is not positive")
        if set(row["answers"]) != set(names) or set(row["programs"]) != set(names):
            wrong.append(f"{name} lacks an answer or a program hash")
        same = (row["programs"], row["inputs"])
        if seen.setdefault((row["area"], row["case"]), same) != same:
            wrong.append(f"{name} used other programs or inputs in a later pass")
        again = judge({k: v for k, v in row.items() if k not in ("medians", "versus", "noise", "answers_differ")},
                      report["family"], report["host"]["cores"])
        for key in ("medians", "versus", "noise", "answers_differ"):
            if json.loads(json.dumps(again[key])) != row[key]:
                wrong.append(f"{name} {key} do not follow from its samples")
    if report["family"] * report["passes"] < sum(len(r["versus"]) for r in report["rows"]):
        wrong.append("the report counts fewer comparisons than it makes")
    return wrong


def audit(paths):
    bad = 0
    for path in paths:
        report = json.loads(Path(path).read_text())
        wrong = replay(report)
        bad += bool(wrong)
        print(f"{path}: " + ("consistent" if not wrong else "; ".join(wrong)))
        if report.get("schema") in (3, 4):
            print("  this version does not record whether the run finished, so count its rows and passes")
        if "priority" not in report["host"]:
            print("  this version does not record its priority. If it was started with & from zsh, that was nice 5")
        for area in report.get("empty", []):
            print(f"  {area} had no cases, so this report says nothing about it")
        for tree in report.get("checkouts", []):
            if tree["modified"]:
                print(f"  measured with {len(tree['modified'])} uncommitted changes in {tree['path']}")
        if not wrong:
            summary(report)
    return 1 if bad else 0
