"""Audit the two native 0.8.0-rc.3 runs and reproduce the report tables."""
from pathlib import Path
import runpy
import sys

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parent / "v0.8-linux-rc2"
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
    assert x["vela"] == "vela 0.8.0-rc.2 (x86_64 Linux)"
    assert y["vela"] == "vela 0.8.0-rc.3 (x86_64 Linux)"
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
        assert not different, different
    elif suite == "apps":
        compiler = {"packages/vela/src/" + path for path in (
            "x86.rs", "x86/prelude.h", "main.rs", "lower/builtins.rs",
            "lower/network.rs", "lower/native_args.rs", "opt/loops.rs",
            "opt/periodic_stage.rs", "opt/periodic_seed.rs", "runtime/hex.c",
            "runtime/scan.c", "runtime/x86_bytes.h")}
        web_tests = {"packages/vela-web/test_" + name + ".py" for name in (
            "async_handlers", "guide_examples", "orm_async", "orm_search",
            "orm_search_batch", "orm_search_hosted", "orm_search_models",
            "orm_search_outbox", "slack_actions", "slack_bot", "slack_responses")}
        assert different == compiler | web_tests, different
    else:
        assert not different, different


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
    lines = summary + ["", "## Changes from the RC2 snapshot", "",
        "Each cell shows Vela’s two medians in milliseconds. These snapshots ran in separate "
        "sessions on a shared Cloud host. The strict tests compare languages within each run.", "",
        "| Workload | Clock | RC2 A / B | RC3 A / B |",
        "| --- | --- | ---: | ---: |"]
    for suite, name, clock in (
        ("full", "hex_decode", "Elapsed"), ("full", "arena_alloc_20k", "Elapsed"),
        ("full", "service_dispatch", "Elapsed"), ("full", "f64_parse_and_fmt", "Elapsed"),
        ("apps", "balance", "Child CPU"),
        ("full", "closure_hof_chain", "Elapsed"), ("full", "zstd_decompress", "Elapsed"),
        ("full", "u64_to_str", "Elapsed"), ("full", "utf8_validate_16mb", "Elapsed"),
        ("full", "particles", "Elapsed"), ("apps", "ledger", "Child CPU"),
        ("apps", "expenses", "Child CPU"), ("apps", "tokens", "Child CPU"),
        ("kernels", "remainder", "Thread CPU"),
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
