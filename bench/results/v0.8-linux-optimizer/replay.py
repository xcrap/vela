"""Recompute the Linux x86-64 optimizer tables from balanced native runs."""
from collections import Counter
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parent / "v0.8-linux-x86_64"
sys.path.insert(0, str(HERE.parents[1]))
from replay_native import LANGS, replay, summarize

SUITES = {"kernels": "Strict kernel CPU", "apps": "Strict app CPU", "full": "Descriptive elapsed"}
OLD = {"kernels": ["seed-kernels", "stage2-kernels"], "apps": ["stage2-apps", "stage2-apps-repeat"],
       "full": ["seed-full", "stage2-full"]}


def load(folder, name):
    return json.loads((folder / (name + ".json")).read_bytes())


def read_pair(folder, names):
    pair = [load(folder, name) for name in names]
    # Check all samples, corrected thresholds, answers, iteration counts,
    # worker identity and distinct run timestamps before summarizing the pair.
    with redirect_stdout(io.StringIO()):
        summarize(pair)
    return pair


def median(row, lang):
    return (row["median_ns"][lang] if "median_ns" in row else row["cpu_ns"][lang]["median"]) / 1e6


def compare_inputs(suite, before, now):
    assert before["cases"].keys() == now["cases"].keys()
    for name in now["cases"]:
        a, b = before["cases"][name], now["cases"][name]
        if suite == "kernels":
            for key in ("seed", "steps", "result_u64"):
                assert [s[key] for s in a["samples"]] == [s[key] for s in b["samples"]]
        elif suite == "apps":
            for key in ("input_sha256", "input_bytes", "output"):
                assert a[key] == b[key], (name, key)
            for lang in LANGS[1:]:
                assert a["builds"][lang]["sha256"] == b["builds"][lang]["sha256"], (name, lang)
        else:
            assert a["checksum"] == b["checksum"]
    x, y = before["environment"], now["environment"]
    for field in ("os", "architecture", "rust", "blood", "cc", "clang"):
        assert x[field] == y[field], field
    if suite == "full":
        assert before["upstream_commit"] == now["upstream_commit"]
        for worker in ("rs", "bvr"):
            assert x["binary_sha256"][worker] == y["binary_sha256"][worker]
    # The compiler changed, along with three scalar test files. All
    # workload sources, the shared driver and the timer must still match.
    a, b = x["source_sha256"], y["source_sha256"]
    different = {p for p in set(a) | set(b) if a.get(p) != b.get(p)}
    if suite == "apps":
        assert all(p.startswith("packages/vela/src/") for p in different), different
    elif suite == "full":
        assert different <= {"port_library.py", "test_data.py", "test_wire.py"}, different
    else:
        assert not different, different


def ahead(verdicts, case, goal):
    return all(verdicts[case, lang] == goal for lang in LANGS[1:])


def table(pair, suite):
    cpu = suite != "full"
    statuses = ("win", "inconclusive", "loss") if cpu else ("lead", "tie", "behind")
    results = [replay(r)[1] for r in pair]
    cases = pair[0]["cases"]
    wins = [{n for n in cases if ahead(v, n, statuses[0])} for v in results]
    summary = []
    for i, current in enumerate(results):
        cells = []
        for lang in LANGS[1:]:
            totals = Counter(current[name, lang] for name in cases)
            cells.append(" / ".join(str(totals[key]) for key in statuses))
        name = f"{suite}-{'ab'[i]}.json"
        summary.append(f"| {SUITES[suite]} [{'AB'[i]}]({name}) | {cells[0]} | {cells[1]} | "
                       f"{len(wins[i])}/{len(cases)} | {len(wins[0] & wins[1])}/{len(cases)} |")
    lines = [f"## {SUITES[suite]}", ""]
    if cpu:
        lines += ["Each verdict includes its paired sign-test p-value. Times are medians in milliseconds.",
                  "The per-comparison threshold is " + ("0.05/26." if suite == "kernels" else "0.05/24."), ""]
    else:
        lines += ["Elapsed times are medians in milliseconds. Lower, equal and higher compare Vela with "
                  "the indicated rival using unrounded medians.", ""]
    lines += ["| Workload | Run | Vela | Blood | Rust | vs Blood | vs Rust |",
              "| --- | --- | ---: | ---: | ---: | --- | --- |"]
    for n in cases:
        for i, report in enumerate(pair):
            row = report["cases"][n]
            cells = [f"`{n}`" if not i else "", "AB"[i]]
            cells += [f"{median(row, lang):.5f}" for lang in LANGS]
            for lang in LANGS[1:]:
                result = results[i][n, lang]
                if cpu:
                    cells.append(f"{result} · {row['vs'][lang]['sign_test_p']:.3g}")
                else:
                    cells.append({"lead": "lower", "tie": "equal", "behind": "higher"}[result])
            lines.append("| " + " | ".join(cells) + " |")
    return summary, lines + [""]


def tables():
    old, new = {}, {}
    summary = ["| Suite and samples | vs Blood | vs Rust | Ahead of both | Ahead in both runs |",
               "| --- | ---: | ---: | ---: | ---: |"]
    details = []
    for suite in SUITES:
        old[suite] = read_pair(BASELINE, OLD[suite])
        new[suite] = read_pair(HERE, [suite + "-a", suite + "-b"])
        compare_inputs(suite, old[suite][0], new[suite][0])
        overview, body = table(new[suite], suite)
        summary.extend(overview)
        details.extend(body)
    lines = summary + ["", "## Changes from the earlier Linux snapshot", "",
        "Each cell shows Vela’s two run medians in milliseconds. The two builds were measured "
        "in separate sessions. Cloud scheduling and machine load can affect the measurements. "
        "The strict verdicts compare languages within a run.", "",
        "| Workload | Clock | Earlier A / B | Current A / B |",
        "| --- | --- | ---: | ---: |"]
    for suite, name, clock in (
        ("full", "utf8_validate_16mb", "Elapsed"), ("full", "particles", "Elapsed"),
        ("apps", "ledger", "Child CPU"), ("kernels", "remainder", "Thread CPU"),
        ("kernels", "hailstone", "Thread CPU"), ("kernels", "smooth", "Thread CPU"),
        ("kernels", "structs", "Thread CPU")):
        cells = [f"`{name}`", clock]
        for reports in (old, new):
            cells.append(" / ".join(f"{median(r['cases'][name], 'vela'):.4f}" for r in reports[suite]))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines + [""] + details)


if __name__ == "__main__":
    if not __debug__:
        sys.exit("Run replay with Python assertions enabled")
    output = tables()
    if sys.argv[1:] == ["--check"]:
        if output not in (HERE / "README.md").read_text():
            sys.exit("Archived tables differ from replay")
        print("Verified both runs of each suite and every archived table.")
    elif sys.argv[1:]:
        sys.exit("Usage: replay.py [--check]")
    else:
        print(output, end="")
