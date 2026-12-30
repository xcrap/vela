#!/usr/bin/env python3
"""Build the 21 published comparisons from this checkout's raw samples."""
import argparse
import json
import sys
from math import isfinite
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bench.homepage import paired as trials

REPORTS = ROOT / "bench/results/v0.9-linux-decimal"
PRIOR = ROOT / "bench/results/v0.9-linux-homepage"
PAIRS = "paired.json"
SITE = ROOT / "site/benchmarks/lab.json"
CLI = "search/wall.json"
JSON = "streams/wall.json"
MEDIA = "media/results.json"
SIZE = "size/sizes.json"


def read(path):
    return json.loads((REPORTS / path).read_bytes())


def require(ok, label):
    if not ok:
        raise ValueError(f"Bad measurement in {label}")


def times(keys, samples, medians, scale, adapters=False):
    data = []
    for key, label in keys:
        observations = samples[key]
        require(len(observations) >= 4 and all(isfinite(x) and x > 0 for x in observations), key)
        require(median(observations) == medians[key], key)
        if adapters and key in ("vela", "rust"):
            label += " adapter"
        data.append(dict(label=label, value=medians[key] * scale, samples=[x * scale for x in observations]))
    return data


def paired(path, before, after, scale):
    require(len(before) == len(after) > 0 and all(isfinite(x) and x > 0 for x in before + after), path)
    return dict(report=path, before=median(before)*scale, after=median(after)*scale, rounds=len(after),
                improved=sum(new < old for old, new in zip(before, after)))


def comparison(name, detail, series):
    return dict(name=name, detail=detail, series=series)


def group(key, label, title, description, report, rows):
    return dict(id=key, label=label, title=title, description=description, report=report,
                unit="bytes" if key == "size" else "milliseconds", rows=rows)


LANGS = [("vela", "Vela"), ("blood", "Blood"), ("rust", "Rust")]


def commands(changes):
    report = read(CLI)
    require(report["checks"]["scale"] == "full" and report["checks"]["source"] == "supplied", "CLI inputs")
    data = report["rows"]

    def task(key, title, detail, *other):
        row = data[key]
        for name in row["seconds"]:
            status = report["checks"]["rows"][key][name]
            require(status in ("ok", "ok (normalized order)") and len(row["seconds"][name]) == 20, key)
        result = comparison(title, detail, times(LANGS + list(other), row["seconds"], row["median"], 1000))
        if key == "filter":
            result["paired"] = changes[key]
        if key in ("source", "folder"):
            result["paired"] = paired(CLI, row["seconds"]["baseline"], row["seconds"]["vela"], 1000)
        return result

    rg = ("rg", "ripgrep")
    yield group("grep", "Grep", "Search files.",
                "One worker per command. Each run reads the files and writes the matches or counts. "
                "The Vela and Rust programs accept a limited set of expressions. The other tools are general purpose.",
                CLI, [
                    task("regex", "Log pattern", "50 MB of service logs · 28,166 matching lines", rg, ("grep", "GNU grep")),
                    task("source", "Source code", "Find “pub fn” in 2,315 compiler files and print line numbers.", rg),
                    task("folder", "Whole folder", "Count matching lines per file across 10,000 files.", rg),
                ])
    tools = []
    for key, name, detail, rivals in [
            ("filter", "JSON filter", "Select IDs with status ≥ 500 from 100,000 events.", ("jq", "jaq")),
            ("column", "Column sum", "Add the third column across 500,000 TSV rows.", ("gawk", "mawk"))]:
        tools.extend(task(key, f"{name} · {tool}", detail, (tool, tool)) for tool in rivals)
    yield group("tools", "Tools", "Process records.",
                "Two tasks, each compared with two command-line tools. The Vela and Rust programs implement the "
                "specific operations. Blood runs bjq and bawk2. The stopwatch includes file access and output.", CLI, tools)


def streams():
    primary = read(JSON)
    comparison_file = "streams/paired.json"
    previous = read(comparison_file)
    require(primary["binaries_sha256"]["vela"] == previous["binaries_sha256"]["after"], "Vela binary")
    data = primary["rows"]
    rows = []
    for key, title in [("gsoc-2018", "GSoC 2018"), ("canada", "Canada"), ("citm_catalog", "CITM catalog")]:
        row = data[key + ".json"]
        n = row["passes"]
        require(n == (30 if key == "citm_catalog" else 20), key)
        rows.append(comparison(title, f"{row['bytes']:,} bytes · {n} passes per process",
                               times(LANGS + [("simdjson", "simdjson")], row["ns"], row["median_ns"], 1e-6 / n)))
        pair = previous["rows"][key + ".json"]
        require(pair["passes"] == n and pair["stdout"] == row["stdout"], key)
        require(all(len(s) == 12 for run in (row, pair) for s in run["ns"].values()), key)
        rows[-1]["paired"] = paired(comparison_file, pair["ns"]["before"], pair["ns"]["after"], 1e-6 / n)
    return group("json", "JSON", "Stream JSON.",
                 "Time per full pass, including a share of startup and file loading. Every reader checks all keys, strings "
                 "and numbers against the same 13 counters. Blood uses Pull, Rust uses serde_json and simdjson reuses "
                 "its On Demand parser.", JSON, rows)


def media(changes):
    data = read(MEDIA)["cases"]

    def task(key, title, detail, library, iterations=1):
        row = data[key]
        require(row["iterations"] == iterations, key)
        for sample in row["samples"]:
            require({k: r["answer"] for k, r in sample["results"].items()} == row["answers"], key)
        if key.startswith("zlib-"):
            answers = row["answers"]
            detail = (f"Output of {answers['vela'][1]:,} bytes with libdeflate and "
                      f"{answers['blood'][1]:,} bytes with Blood.")
        names = LANGS + [("library", library)]
        samples = {k: [r["results"][k]["elapsed_ns"] for r in row["samples"]] for k, _ in names}
        series = times(names, samples, row["median_ns"], 1e-6 / iterations, adapters=library != "fast_float")
        result = comparison(title, detail, series)
        if key in ("canada", "decimals"):
            result["paired"] = changes[key]
        return result

    yield group("zlib", "Zlib", "Compress files.",
                "Time per pass over 12 Silesia files, 211,938,580 bytes in total. Vela and Rust call libdeflate through "
                "native adapters. Blood uses its own implementation. Compressed sizes vary. All streams were decoded "
                "and checked against the originals.", MEDIA,
                [task("zlib-" + level, "Level " + level, "", "libdeflate") for level in "169"] +
                [task("inflate", "Decompress", "Three passes over the same level 6 libdeflate files per process.",
                      "libdeflate", 3)])
    yield group("floats", "Floats", "Read decimals.",
                "Time to convert a file to double precision. Vela uses its compiler’s decimal reader. We checked every Vela value against Python before timing. Each run "
                "checks the count, sum and XOR of the resulting bit patterns.", MEDIA, [
                    task("canada", "Map coordinates", "111,126 values from Canada", "fast_float"),
                    task("decimals", "Long decimals", "500,000 hard rounding cases", "fast_float"),
                ])
    yield group("images", "Images", "Decode pixels.",
                "Time per image across ten decodes per process, including pixel checks. Vela and Rust use the named "
                "libraries. Blood uses its own decoders. All four outputs matched byte for byte.", MEDIA, [
                    task("jpeg", "JPEG", "3,840 × 2,160 · quality 85", "libjpeg-turbo", 10),
                    task("webp", "Lossless WebP", "3,840 × 2,160 · VP8L", "libwebp", 10),
                ])


def sizes():
    data = read(SIZE)
    require(len(data["fixtures"]) == 6, "Wasm fixtures")
    rows = []
    for key, title, description in [
            ("speed", "Speed", "Release builds optimized for speed"),
            ("size", "Size", "Release builds optimized for size"),
            ("oz", "Size + wasm-opt", "Size builds processed with Binaryen 132 at −Oz")]:
        series = []
        for lang, label in LANGS:
            entry = data["rows"][key][lang]
            require(0 < entry["gzip"] < entry["bytes"] and len(entry["sha256"]) == 64, key)
            series.append(dict(label="Vela + Rust" if lang == "vela" else label,
                               value=entry["gzip"], raw=entry["bytes"]))
        rows.append(comparison(title, description, series))
    return group("size", "Size", "Ship WebAssembly.",
                 "One module, six checked workloads, zero host imports. Vela’s scalar Wasm code links a Rust provider "
                 "for memory, pattern matching, JSON decoding and hash libraries. Both parts count toward its size.",
                 SIZE, rows)


def render():
    report = read(PAIRS)
    trials.replay(report, PRIOR, REPORTS)
    changes = {name: paired(PAIRS, row["seconds"]["before"], row["seconds"]["after"], 1000)
               for name, row in report["rows"].items()}
    baseline = json.loads((PRIOR / JSON).read_bytes())
    require(read("streams/paired.json")["binaries_sha256"]["before"] == baseline["binaries_sha256"]["vela"],
            "previous stream reader")
    baseline = json.loads((PRIOR / CLI).read_bytes())
    require(read(CLI)["checks"]["binaries_sha256"]["baseline"] == baseline["checks"]["binaries_sha256"]["vela-cli"],
            "previous CLI")
    groups = [*commands(changes), streams(), *media(changes), sizes()]
    require([len(g["rows"]) for g in groups] == [3, 4, 3, 4, 2, 2, 3], "category coverage")
    return json.dumps(groups, indent=2, allow_nan=False, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = render()
    if args.check:
        if SITE.read_text() != output:
            raise SystemExit("Stale comparison board, run tools/home_comparisons.py")
    else:
        SITE.write_text(output)
