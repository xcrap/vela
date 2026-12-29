"""Audit the two native 0.8.0-rc.1 runs and reproduce the report tables."""
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parent / "v0.8-linux-optimizer"
# Use the same sign tests, clocks, input comparisons and table format as
# the preceding snapshot. Each snapshot retains its own original reports.
previous = runpy.run_path(str(BASELINE / "replay.py"))
read_pair = previous["read_pair"]
compare_inputs = previous["compare_inputs"]
median = previous["median"]
table = previous["table"]


def tables():
    old, new = {}, {}
    summary = ["| Suite and samples | vs Blood | vs Rust | Ahead of both | Ahead in both runs |",
               "| --- | ---: | ---: | ---: | ---: |"]
    details = []
    for suite in ("kernels", "apps", "full"):
        names = [suite + "-a", suite + "-b"]
        old[suite] = read_pair(BASELINE, names)
        new[suite] = read_pair(HERE, names)
        for before, current in zip(old[suite], new[suite]):
            compare_inputs(suite, before, current)
            env = current["environment"]
            assert env["vela"] == "vela 0.8.0-rc.1 (x86_64 Linux)"
            if suite == "full":
                assert before["environment"]["source_sha256"] == env["source_sha256"]
        overview, body = table(new[suite], suite)
        summary.extend(overview)
        details.extend(body)
    lines = summary + ["", "## Changes from the 39-module snapshot", "",
        "Each cell shows Vela’s two medians in milliseconds. These snapshots ran in separate "
        "sessions on a shared Cloud host. The strict tests compare languages within each run.", "",
        "| Workload | Clock | Earlier A / B | Candidate A / B |",
        "| --- | --- | ---: | ---: |"]
    for suite, name, clock in (
        ("full", "bytes_eq", "Elapsed"), ("full", "bytes_find_any", "Elapsed"),
        ("full", "u64_to_str", "Elapsed"), ("full", "utf8_validate_16mb", "Elapsed"),
        ("full", "particles", "Elapsed"), ("apps", "ledger", "Child CPU"),
        ("apps", "expenses", "Child CPU"), ("kernels", "remainder", "Thread CPU"),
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
