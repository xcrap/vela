"""Audit the two native 0.8.0-rc.2 runs and reproduce the report tables."""
import json
from pathlib import Path
import random
import runpy
import sys

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parent / "v0.8-linux-rc1"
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
    assert x["vela"] == "vela 0.8.0-rc.1 (x86_64 Linux)"
    assert y["vela"] == "vela 0.8.0-rc.2 (x86_64 Linux)"
    derived = {"vela", "source_sha256", "binary_sha256", "assembly_sha256", "vela_assembly_sha256", "zstd"}
    assert x.keys() == y.keys()
    for field in x.keys() - derived:
        assert x[field] == y[field], field
    a, b = x["source_sha256"], y["source_sha256"]
    different = {p for p in set(a) | set(b) if a.get(p) != b.get(p)}
    if suite == "full":
        assert before["upstream_commit"] == now["upstream_commit"]
        assert x["zstd"] == "system libzstd 1.5.7"
        assert y["zstd"] == "1.6.0 (zstd-sys, stock x86-64 decoder with assembly)"
        for worker in ("rs", "bvr"):
            assert x["binary_sha256"][worker] == y["binary_sha256"][worker]
        assert different == {"test_zstd.py", "build.py", "zstd_build.py"}, different
    elif suite == "apps":
        assert different == {"packages/vela/src/" + path for path in (
            "x86.rs", "main.rs", "lower/ownership.rs", "lower/ownership_stage.rs",
            "lower/result_stage.rs")} | {"packages/vela-json/src/" + path for path in (
                "layout.h", "tokens.h", "rows.h")}, different
    else:
        assert not different, different


def paired(old, new, *, clone=False):
    from audit import replay_version_case
    path = "paired-clone.json" if clone else "paired.json"
    report = json.loads((HERE / path).read_bytes())
    assert report["pairs"] == 160 and report["seed"] == 938
    assert list(report["cases"]) == ["tokens", "expenses"]
    assert report["platform"] == new["environment"]["os"]
    rng = random.Random(report["seed"])
    rows = ["### Separate checkout diagnostic" if clone else "## Alternating RC1 and RC2", "",
            "Each app ran 160 pairs in a balanced shuffled order on CPU 2. "
            "One warm-up per version was excluded. Child CPU medians include startup. "
            "These two diagnostics use the 3% margin and 0.05/2 sign-test correction. "
            f"[Raw pairs]({path})", "",
            "| Workload | RC1 ms | RC2 ms | Faster pairs for RC2 | p-value | RC2 verdict |",
            "| --- | ---: | ---: | ---: | ---: | --- |"]
    for name, case in report["cases"].items():
        for label, other in [("previous", old), ("current", new)]:
            assert report["versions"][label] == other["environment"]["vela"]
            expected = other["cases"][name]["builds"]["vela"]["sha256"]
            if clone and label == "previous" and name == "tokens":
                # Reproduced by compiling from a separate clone. Only the absolute
                # source prefix in bounds diagnostics differed in generated assembly.
                expected = "a091473171cf1a70437db39dc4fa91471862b073154b64f807cceaefe86b07b7"
            assert case["binary_sha256"][label] == expected
        result = replay_version_case(name, case, rng, 160, 0.05 / 2)
        m = case["median_cpu_ns"]
        rows.append(f"| {name} | {m['previous']/1e6:.5f} | {m['current']/1e6:.5f} | "
                    f"{case['current_faster']}/160 | {result['sign_test_p']:.4g} | {result['verdict']} |")
    if clone:
        rows += ["", "In the first diagnostic, RC1 read Tokens from another checkout. Its binary "
                 "embedded a different absolute path in bounds diagnostics. Both binaries were "
                 "reproduced. The assembly matched after changing only that path prefix. "
                 "The comparison above uses identical source paths and matches the archived "
                 "three-language app binaries for both versions."]
    return rows + [""]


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
    lines = summary + ["", "## Changes from the RC1 snapshot", "",
        "Each cell shows Vela’s two medians in milliseconds. These snapshots ran in separate "
        "sessions on a shared Cloud host. The strict tests compare languages within each run.", "",
        "| Workload | Clock | RC1 A / B | RC2 A / B |",
        "| --- | --- | ---: | ---: |"]
    for suite, name, clock in (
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
    apps = old["apps"][0], new["apps"][0]
    return "\n".join(lines + [""] + paired(*apps) + paired(*apps, clone=True) + details)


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
