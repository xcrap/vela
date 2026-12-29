"""Audit the two native 0.8.0-rc.6 runs and reproduce the report tables."""
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parent / "v0.8-linux-rc5"
# Use the same sign tests, clocks, input comparisons and table format as
# the preceding snapshot. Each snapshot retains its own original reports.
previous = runpy.run_path(str(HERE.parent / "v0.8-linux-optimizer/replay.py"))
read_pair = previous["read_pair"]
median = previous["median"]
table = previous["table"]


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
            for lang in ('blood', 'rust'):
                assert a["builds"][lang]["sha256"] == b["builds"][lang]["sha256"], (name, lang)
        else:
            assert a["checksum"] == b["checksum"]
    x, y = before["environment"], now["environment"]
    assert x["vela"] == "vela 0.8.0-rc.5 (x86_64 Linux)"
    assert y["vela"] == "vela 0.8.0-rc.6 (x86_64 Linux)"
    derived = {"vela", "source_sha256", "binary_sha256", "assembly_sha256", "vela_assembly_sha256"}
    assert x.keys() == y.keys()
    for field in x.keys() - derived:
        assert x[field] == y[field], field
    a, b = x["source_sha256"], y["source_sha256"]
    different = {p for p in set(a) | set(b) if a.get(p) != b.get(p)}
    if suite == "full":
        assert before["upstream_commit"] == now["upstream_commit"]
        assert y["zstd"] == "1.6.0 (zstd-sys, stock x86-64 decoder with assembly)"
        for worker in ("rs", "bvr"):
            assert x["binary_sha256"][worker] == y["binary_sha256"][worker]
        assert different == {"native/decimal.hpp", "test_decimal.cpp"}, different
    elif suite == "apps":
        compiler = {"packages/vela/src/" + path for path in (
            "lower/expr_catalog.rs", "lower/expr_stage.rs", "main.rs", "opt.rs", "x86.rs",
            "opt/bitsets.rs", "opt/collection_stage.rs", "opt/dictionaries.rs", "opt/vectors.rs")}
        web = {"packages/vela-web/test_" + path + ".py" for path in (
            "auth_shared", "guide_examples", "orm_destroy", "orm_hybrid", "orm_search_models",
            "orm_search_query", "orm_semantic", "redis_cluster", "route_models",
            "slack_actions", "slack_bot", "slack_jobs")}
        assert different == compiler | web, different
    else:
        assert not different, different


def upstream_table():
    from collections import Counter
    from itertools import permutations
    from statistics import median as middle
    import json
    from audit import replay_cpu
    from run import stats

    langs = ("vela", "blood", "rust", "c")
    checksums = dict(line.split() for line in (HERE.parents[1] / "upstream/sums.tsv").read_text().splitlines())
    rows = ["", "## Strict upstream CPU", "",
            "Median thread CPU time per call in milliseconds. C is a supplemental reference.", "",
            "| Row | Run | Vela | Blood | Rust | C | vs Blood | vs Rust |",
            "| --- | --- | ---: | ---: | ---: | ---: | --- | --- |"]
    a, b = [json.loads((HERE / f"upstream-{run}.json").read_bytes()) for run in "ab"]
    assert a["environment"] == b["environment"] and a["time_utc"] != b["time_utc"]
    assert a["environment"]["vela"] == "vela 0.8.0-rc.6 (x86_64 Linux)"
    assert a["clocks"] == b["clocks"] == {"native": "thread CPU"}
    for report, tag in ((a, "A"), (b, "B")):
        assert report["upstream_commit"] == "41b020de0f8213cccfbd1d538d937ca0eb4b9c1a"
        assert report["preflight_cases"] == 48 and report["checksums"] == checksums
        assert report["cases"].keys() == checksums.keys()
        scores = replay_cpu(report, 3, 24, 2)
        for key, row in report["cases"].items():
            assert row["steps"] == 4_000_000 and row["result_u64"] == checksums[key]
            samples, calls = row["samples"], row["calls"]
            assert set(calls) == set(langs) and all(0 < n <= 65536 for n in calls.values())
            assert Counter(tuple(s["order"]) for s in samples) == Counter(permutations(langs))
            for clock in ("cpu_ns", "wall_ns"):
                for lang in langs:
                    samples_ns = [s[clock][lang] / calls[lang] for s in samples]
                    assert min(samples_ns) > 0 and middle(samples_ns) == row[clock][lang]["median"]
                    assert stats(samples_ns) == row[clock][lang]
            cells = [f"`{key}`", tag, *(f"{median(row, lang):.4f}" for lang in langs)]
            rows.append("| " + " | ".join(cells + [scores[key, lang] for lang in langs[1:3]]) + " |")
    return rows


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
        overview, body = table(new[suite], suite)
        summary.extend(overview)
        details.extend(body)
    lines = summary + ["", "## Changes from the RC5 snapshot", "",
        "Each cell shows Vela’s two medians in milliseconds. These snapshots ran in separate "
        "sessions on a shared Cloud host. The strict tests compare languages within each run.", "",
        "| Workload | Clock | RC5 A / B | RC6 A / B |",
        "| --- | --- | ---: | ---: |"]
    for suite, name, clock in (
        ("full", "bitset_and", "Elapsed"), ("kernels", "remainder", "Thread CPU"),
        ("full", "bytes_eq", "Elapsed"), ("full", "sha256_16mb", "Elapsed"),
        ("full", "hex_decode", "Elapsed"), ("full", "arena_alloc_20k", "Elapsed"),
        ("full", "service_dispatch", "Elapsed"), ("full", "f64_parse_and_fmt", "Elapsed"),
        ("apps", "balance", "Child CPU"),
        ("full", "closure_hof_chain", "Elapsed"), ("full", "zstd_decompress", "Elapsed"),
        ("full", "u64_to_str", "Elapsed"), ("full", "utf8_validate_16mb", "Elapsed"),
        ("full", "particles", "Elapsed"), ("apps", "ledger", "Child CPU"),
        ("apps", "expenses", "Child CPU"), ("apps", "tokens", "Child CPU"),
        ("kernels", "hailstone", "Thread CPU"), ("kernels", "smooth", "Thread CPU"),
        ("kernels", "structs", "Thread CPU")):
        cells = [f"`{name}`", clock]
        for reports in (old, new):
            cells.append(" / ".join(f"{median(r['cases'][name], 'vela'):.4f}" for r in reports[suite]))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines + [""] + details + upstream_table())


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
