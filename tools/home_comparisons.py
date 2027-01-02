#!/usr/bin/env python3
"""Build the public and native head-to-head charts from the recorded samples."""
import argparse
import json
import sys
from html import escape
from hashlib import sha256
from itertools import permutations
from math import isfinite
from pathlib import Path
from statistics import median


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from bench.homepage import paired as trials, run as commands_run
from tools import home_json

REPORTS = ROOT / "bench/results/v0.9-linux-churn"
CURRENT = REPORTS.with_name("v0.9-linux-decimals")
PRIOR = ROOT / "bench/results/v0.9-linux-lifetimes"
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


def commands(sample):
    report = sample(CLI)
    require(report["checks"]["scale"] == "full" and report["checks"]["source"] == "supplied", "CLI inputs")
    require(report["descriptive_wall_includes_process_start"] and report["rounds"] == 20, "CLI protocol")
    require(not report["checks"]["build_errors"], "CLI workers")
    data = report["rows"]

    def task(key, title, detail, *other):
        row = data[key]
        names = {language for language, _ in LANGS + list(other)}
        names.update({"filter": ("jq", "jaq"), "column": ("gawk", "mawk")}.get(key, ()))
        require(all(set(row[field]) == names for field in ("commands", "seconds", "median")), key)
        cycle = commands_run.orders_for(row["commands"])
        require(row["order"] == [list(cycle[i % len(cycle)]) for i in range(20)], key)
        for name in row["seconds"]:
            status = report["checks"]["rows"][key][name]
            require(status in ("ok", "ok (normalized order)") and len(row["seconds"][name]) == 20, key)
        return comparison(title, detail, times(LANGS + list(other), row["seconds"], row["median"], 1000))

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


STREAMS = [("gsoc-2018", "GSoC 2018"), ("canada", "Canada"), ("citm_catalog", "CITM catalog")]
RUNTIME = {
    "bitset_and": "Bitset intersection",
    "service_dispatch": "Service dispatch",
    "closure_hof_chain": "Filter and fold",
    "fails_propagate": "Error propagation",
    "u64_to_str": "Format integers",
    "str_to_u64": "Parse integers",
    "wire_varint_codec": "Varint codec",
    "nbody": "N-body",
    "alloc_churn_mixed": "Mixed allocations",
    "arena_alloc_20k": "20,000 arena records",
    "nested_map_vec_mut": "Nested collections",
    "json_parse": "JSON events",
    "str_push": "Append text",
    "str_join": "Join strings",
    "str_split_lines": "Split lines",
}


def streams(sample):
    primary = sample(JSON)
    require(primary["rounds"] == 12, "stream orders")
    require(set(primary["commands"]) == {"vela", "blood", "rust", "simdjson"}, "stream workers")
    cycle = commands_run.orders_for(primary["commands"])
    require(primary["order"] == [list(turn) for turn in cycle] * 3, "stream schedule")
    data = primary["rows"]
    rows = []
    for key, title in STREAMS:
        row = data[key + ".json"]
        n = row["passes"]
        require(n == (30 if key == "citm_catalog" else 20), key)
        rows.append(comparison(title, f"{row['bytes']:,} bytes · {n} passes per process",
                               times(LANGS + [("simdjson", "simdjson")], row["ns"], row["median_ns"], 1e-6 / n)))
        require(set(row["ns"]) == set(primary["commands"]) == set(row["median_ns"]), key)
        require(all(len(s) == 12 for s in row["ns"].values()), key)
    return group("json", "JSON", "Stream JSON.",
                 "Time per full pass includes a share of startup and file loading. We check all 13 counters for each reader. "
                 "Vela processes runs of numbers, strings and object fields together. It checks UTF-8 once per process. Other readers check each pass. Blood uses Pull, Rust uses serde_json "
                 "and simdjson reuses its On Demand parser.", JSON, rows)


def media(sample):
    data = sample(MEDIA)["cases"]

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
        return comparison(title, detail, series)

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


def sizes(sample):
    data = sample(SIZE)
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


def native_medians(case, rotations=1):
    languages = [lang for lang, _ in LANGS]
    points = case["samples"]
    require(sorted(tuple(p["order"]) for p in points) == sorted(list(permutations(languages)) * rotations),
            "native orders")
    samples = {lang: [p["wall_ns"][lang] for p in points] for lang in languages}
    require(all(type(t) is int for series in samples.values() for t in series), "native clock")
    return [s["value"] for s in times(LANGS, samples, case["median_ns"], 1e-6)]


def native_changes(path="runtime/paired.json", workloads=RUNTIME, before=PRIOR, after=REPORTS):
    runs = read(path)
    order = [["before", "after"], ["after", "before"]] * 6
    require(runs["order"] == order, path)
    require(runs["cases"].keys() == workloads.keys(), path)
    reports = {arm: json.loads((folder / "full.json").read_bytes())
               for arm, folder in (("before", before), ("after", after))}
    for arm, full in reports.items():
        env = runs["builds"][arm]["environment"]
        require(full["samples_per_process"] == 5 and env["vela_driver"] == "self-hosted", arm)
        require(runs["builds"][arm]["sha256"] == full["environment"]["binary_sha256"]["vx"], arm)
        for key in ("assembly_sha256", "vela_tools_sha256"):
            require(env[key] == full["environment"][key], key)
        for key in workloads:
            require(runs["cases"][key]["checksum"] == full["cases"][key]["checksum"], key)
    rows = []
    for key, title in workloads.items():
        samples = runs["cases"][key]["samples"]
        require([list(s) for s in samples] == order, key)
        require(all(type(t) is int and t > 0 for sample in samples for t in sample.values()), key)
        pair = paired(path, [s["before"] for s in samples], [s["after"] for s in samples], 1e-6)
        # Cross-language medians come from the separate 41-workload run.
        pair["rivals"] = native_medians(reports["after"]["cases"][key])
        rows.append((title, pair))
    return rows


def median_bars(values, digits):
    maximum = max(values) or 1
    return ''.join(f'<td><{tag} style="--extent:{100 * value / maximum:.2f}%">'
                   f'{value:,.{digits}f}</{tag}></td>'
                   for tag, value in zip(("span", "strong"), values, strict=True))


def arena_table(base):
    trial = read("runtime/arena.json")
    earlier = read("runtime/pinned.json")
    name = "arena_alloc_20k"
    require(trial["builds"] == earlier["builds"], "arena builds")
    case = trial["cases"][name]
    require(case["checksum"] == earlier["cases"][name]["checksum"], "arena checksum")
    order = ("before", "after")
    schedule = [list(order), list(reversed(order))] * 48
    require(trial["order"] == schedule and type(trial["cpu"]) is int and trial["cpu"] >= 0,
            "arena schedule")
    out = ['<details class="rivals" id="array-reuse"><summary>Explore array reuse over 96 pairs</summary>',
           '<p>Each pass fills 20,000 records in one array and reads back all 80,000 words. '
           'We alternated the two Vela versions on one logical CPU. Each process reports '
           'the median elapsed time of five passes. CPU and minor fault counts include all '
           'five passes and process startup. Yellow marks the newer build. Compare bars within a row.</p>',
           '<div class="rival-scroll" tabindex="0" role="region" aria-label="Array reuse on one CPU">'
           '<table><thead><tr><th scope="col">Metric</th><th scope="col">Before</th>'
           '<th scope="col">After</th><th scope="col">Lower after</th></tr></thead><tbody>']
    for label, rows, unit in (("Elapsed ms / pass", case["samples"], 1e6),
                              ("CPU ms / process", trial["process_us"], 1e3),
                              ("Faults / process", case["minor_faults"], 1)):
        require(len(rows) == len(schedule), "arena pairs")
        for row, keys in zip(rows, schedule):
            require(list(row) == keys and all(type(t) is int and t >= (0 if unit == 1 else 1)
                                              for t in row.values()), "arena sample")
        data = [median(row[key] for row in rows) / unit for key in order]
        lower = sum(row["after"] < row["before"] for row in rows)
        out.append(f'<tr><th scope="row">{label}</th>{median_bars(data, 1 if unit == 1 else 4)}'
                   f'<td>{lower} / {len(rows)}</td></tr>')
    out.append('</tbody></table></div>')
    out.append(f'<a href="{base}runtime/arena.json" class="label">Array samples ↗</a></details>')
    return "\n".join(out)



def isolated_packets(builds, answers):
    trial = read("runtime/packets.json")
    for worker, expected in zip(trial["builds"], builds, strict=True):
        require(worker["obj"] == expected["obj"], "isolated kernel object")
    require(len(trial["samples"]) == 100, "isolated sample count")
    pairs = []
    for i, sample in enumerate(trial["samples"]):
        session, offset = divmod(i, 25)
        require(sample["session"] == session and sample["round"] == offset - 1 and
                sample["first"] == (session + offset - 1) % 2, "isolated order")
        if offset == 0:
            require(sample["calls"] == 1, "isolated warm-up")
            continue
        require(sample["calls"] == 3 and sample["result_u64"] == answers[offset - 1], "isolated answer")
        pair = sample["cpu_ns"]
        require(len(pair) == 2 and all(type(t) in (float, int) and isfinite(t) and t > 0 for t in pair),
                "isolated CPU time")
        pairs.append(pair)
    return [median(column) / 1e6 for column in zip(*pairs)]


def packet_table(base):
    data = read("runtime/interleaved.json")
    reports = [json.loads((folder / "kernels.json").read_bytes()) for folder in (PRIOR / "counter", REPORTS)]
    for build, report in zip(data["builds"], reports, strict=True):
        env = report["environment"]
        require(build["compiler"]["vela_tools_sha256"] == env["vela_tools_sha256"] and
                build["assembly"] == env["vela_assembly_sha256"], "packet build")
    results = [s["result_u64"] for s in reports[1]["cases"]["packets"]["samples"]]
    require(len(results) == 24, "packet answers")
    old, new = isolated_packets(data["builds"], results)
    out = ['<details class="rivals faults" id="packet-reuse"><summary>Explore packet buffer reuse</summary>',
           '<p>The packet tests compare 3d3ed28 with 2459f8c. Both builds processed the same packets in batches of one, two or seven calls. '
           'The light mix builds strings and counts keys. The heavy mix repeats both and adds byte histograms and rolling windows. '
           'Each cell shows a median across 24 pairs after warm-up. The timer and minor fault counter '
           'cover only the packet calls. Yellow marks the newer build. Compare bars within each pair of columns.</p>',
           f'<p>In a <a href="{base}runtime/README.md#packets">separate test of 96 pairs</a> without other work, '
           f'the median changed from {old:.3f} to {new:.3f} ms per call.</p>',
           '<div class="rival-scroll" tabindex="0" role="region" aria-label="Packet batch comparison">'
           '<table><thead><tr><th scope="col">Batch</th>'
           '<th scope="colgroup" colspan="2">CPU ms / call</th>'
           '<th scope="colgroup" colspan="2">Faults / batch</th></tr>'
           '<tr><th scope="col">Calls</th>' + '<th scope="col">Before</th><th scope="col">After</th>' * 2 +
           '</tr></thead><tbody>']
    order = ("before", "after")
    conditions = ((batch, level) for batch in (1, 2, 7) for level in range(3))
    for case, (batch, mixed) in zip(data["cases"], conditions, strict=True):
        require(case["batch"] == batch and type(case["mixed"]) is int and case["mixed"] == mixed, "packet scenario")
        rows = case["samples"][1:]
        require(len(rows) == 24, "packet pairs")
        for i, row in enumerate(rows):
            require(tuple(row) == (order[::-1] if i % 2 else order), "packet order")
            for sample in row.values():
                require(sample["result"] == results[i] and type(sample["packet_ns"]) is int and
                        0 < sample["packet_ns"] <= sample["total_ns"] and
                        type(sample["faults"]) is int and sample["faults"] >= 0, "packet sample")
        label = ("Packets only", "Light mix", "Heavy mix")[mixed]
        out.append(f'<tr><th scope="row">{batch} · {label}</th>')
        for metric, scale, digits in (("packet_ns", batch * 1e6, 3), ("faults", 1, 1)):
            values = [median(r[arm][metric] for r in rows) / scale for arm in order]
            out.append(median_bars(values, digits))
        out.append('</tr>')
    out.append('</tbody></table></div>')
    out.append(f'<a href="{base}runtime/interleaved.json" class="label">Packet samples ↗</a></details>')
    return "\n".join(out)



def process_table(*, cpu):
    trials = [read(f"runtime/{name}.json") for name in ("paired", "pinned")]
    order = [["before", "after"], ["after", "before"]] * 6
    require(trials[0]["builds"] == trials[1]["builds"], "process counter builds")
    require(len(trials[1]["cpus"]) == 1 and trials[1]["cpus"][0] in trials[0]["cpus"], "pinned CPU")
    if cpu:
        metric, unit, digits = "process_us", "CPU ms", 3
        title = "Compare whole-process CPU time"
        note = ("Each value includes startup, input preparation, all five passes and shutdown. "
                "The operating system counts user and system CPU time for the whole process.")
        anchor = "process-cpu"
    else:
        metric, unit, digits = "minor_faults", "Faults", 1
        title = "Compare minor page faults"
        note = ("A minor fault can occur when a program first touches a page of memory. "
                "Counts cover the entire process, including input setup and all five passes.")
        anchor = "page-faults"
    out = [f'<details class="rivals faults" id="{anchor}"><summary>{title}</summary>',
           f'<p>{note} Bars show the median across 12 processes. Yellow identifies the new build. '
           'Each row has its own scale.</p>',
           f'<div class="rival-scroll" tabindex="0" role="region" aria-label="{unit} per process">'
           '<table><thead><tr><th scope="col">Workload</th>'
           '<th scope="colgroup" colspan="2">Usual scheduling</th>'
           '<th scope="colgroup" colspan="2">One CPU</th></tr>'
           f'<tr><th scope="col">{unit}</th>' + '<th scope="col">Before</th><th scope="col">After</th>' * 2 +
           '</tr></thead><tbody>']
    for key, name in RUNTIME.items():
        values = []
        for run in trials:
            counts = run["cases"][key].get(metric)
            require(isinstance(counts, list) and [list(row) for row in counts] == order, key)
            require(all(type(n) is int and n >= (1 if cpu else 0) for row in counts for n in row.values()), key)
            values.extend(median(row[arm] for row in counts) / (1000 if cpu else 1)
                          for arm in ("before", "after"))
        out.append(f'<tr><th scope="row">{escape(name)}</th>')
        for tag, value in zip(("span", "strong") * 2, values, strict=True):
            out.append(f'<td><{tag} style="--extent:{100 * value/(max(values) or 1):.2f}%">'
                       f'{value:,.{digits}f}</{tag}></td>')
        out.append('</tr>')
    out.append('</tbody></table></div></details>')
    return "\n".join(out)


LATEST = {"alloc_churn_mixed": "Mixed allocations", "nbody": "N-body", "json_parse": "JSON events"}


def latest_changes():
    return native_changes("arrays/paired.json", LATEST, REPORTS / "speed", REPORTS / "arrays")


def nbody_table(base):
    full = read("arrays/full.json")
    repeat = read("arrays/repeat.json")
    require(repeat["full_sha256"] == sha256((REPORTS / "arrays/full.json").read_bytes()).hexdigest(),
            "repeat source")
    require(full["samples_per_process"] == 5 and read("arrays/paired.json")["cpus"] == [repeat["cpu"]],
            "same CPU for both repeats")
    rows = []
    for key, title in LATEST.items():
        normal, pinned = [report["cases"][key] for report in (full, repeat)]
        require(normal["checksum"] == pinned["checksum"], key)
        rows.extend([(title + " · full", {"rivals": native_medians(normal)}),
                     (title + " · pinned", {"rivals": native_medians(pinned, rotations=2)})])
    runs = read("fold/versions.json")
    keys = ("previous", "counted", "folded")
    builds = [json.loads((PRIOR / "full.json").read_bytes()), read("full.json"), read("fold/full.json")]
    for key, build in zip(keys, builds, strict=True):
        require(build["environment"]["binary_sha256"]["vx"] == runs["sha256"][key], key)
        require(build["cases"]["nbody"]["checksum"] == runs["checksum"], key)
    samples = runs["wall_ns"]
    require([tuple(row) for row in samples] == list(permutations(keys)) * 3, "N-body orders")
    require(all(type(v) is int and v > 0 for row in samples for v in row.values()), "N-body samples")
    a, b, c = [median(row[key] for row in samples) / 1e6 for key in keys]
    lower = sum(row["folded"] < row["previous"] for row in samples)
    note = (f'In an <a href="{base}fold/README.md#n-body">earlier comparison</a> on one CPU, '
            f'Vela took {a:.2f} ms before the changes, {b:.2f} ms with counted loops and {c:.2f} ms '
            f'with load folding. The third build beat the first in {lower} of 18 rounds.</p>'
            "<p>The table compares the latest build with Blood and Rust. N-body uses five bodies, two million steps and ten pair interactions per step. "
            "Each worker reports its median elapsed time in milliseconds across five passes. "
            f'The <a href="{base}arrays/full.json">full run</a> rotated all six worker orders once. '
            f'The <a href="{base}arrays/repeat.json">one-CPU run</a> rotated them twice. '
            f'A separate <a href="{base}runtime/README.md#n-body-state-check">state check</a> '
            'matched all 252 words before and after optimization. ')
    return rival_table(rows, title="Allocation, N-body and JSON on two schedules", note=note, anchor=' id="nbody"')


def rival_table(rows, *, title="Compare with Blood and Rust", anchor="",
                note="Median elapsed milliseconds from the three-language comparison. "):
    out = [f'<details class="rivals"{anchor}><summary>{title}</summary>',
           f'<p>{note}'
           'Yellow marks the lowest median. Each bar uses the longest time in its row as the scale.</p>',
           '<div class="rival-scroll" tabindex="0" role="region" aria-label="Rival timings">'
           '<table><thead><tr><th scope="col">Workload</th>'
           '<th scope="col">Vela</th><th scope="col">Blood</th><th scope="col">Rust</th>'
           '</tr></thead><tbody>']
    for name, pair in rows:
        values = pair["rivals"]
        out.append(f'<tr><th scope="row">{escape(name)}</th>')
        for value in values:
            best = value == min(values)
            tag = "strong" if best else "span"
            out.append(f'<td><{tag} style="--extent:{100 * value/max(values):.2f}%">'
                       f'{value:,.3f}</{tag}></td>')
        out.append('</tr>')
    out.append('</tbody></table></div></details>')
    return "\n".join(out)


def run_summary(pairs, scale, rounds=12):
    require(len(pairs) == rounds, "pair count")
    for a, b in pairs:
        require(type(a) is int and type(b) is int and a > 0 and b > 0, "elapsed time")
    a, b = [median(column) for column in zip(*pairs)]
    change = 100 * (b / a - 1)
    label = f"{change:+.1f}%".replace("-", "−") if abs(change) >= 0.05 else "≈ 0%"
    count = sum(x > y for x, y in pairs)
    ticks = []
    for i, (x, y) in enumerate(pairs, 1):
        state = "quicker" if x > y else "slower" if x < y else "equal"
        ticks.append(f'<i class="{state}" title="Pair {i} · {x * scale:.3f} → {y * scale:.3f} ms"></i>')
    return (f'<span class="repetition"><b>{label}</b>'
            f'<span class="stripes" aria-hidden="true">{"".join(ticks)}</span>'
            f'<span>{count} / {rounds}</span></span>')


def repeat_rows(group):
    order = [["before", "after"], ["after", "before"]] * 6
    if group == "memory":
        original = read("runtime/paired.json")
        again = read("runtime/pinned.json")
        require(again["builds"] == original["builds"] and again["order"] == original["order"] == order,
                "same runtime workers and order")
        require(again["cases"].keys() == original["cases"].keys() == RUNTIME.keys(), "runtime inputs")
        for key, title in RUNTIME.items():
            first, second = [doc["cases"][key] for doc in (original, again)]
            require(first["checksum"] == second["checksum"], key)
            runs = []
            for row in (first, second):
                require([list(p) for p in row["samples"]] == order, key)
                runs.append(run_summary([(p["before"], p["after"]) for p in row["samples"]], 1e-6))
            yield title, *runs
    else:
        parsing = [read(PAIRS), read("media/pinned.json")]
        for report in parsing:
            trials.replay(report, PRIOR, REPORTS)
            require(report["rounds"] == 8, "eight decimal and filter trials")
        for key, title in [("canada", "Map coordinates"), ("decimals", "Long decimals"), ("filter", "JSON filter")]:
            runs = []
            for report in parsing:
                times = report["rows"][key]["seconds"]
                pairs = [(round(x * 1e9), round(y * 1e9))
                         for x, y in zip(times["before"], times["after"], strict=True)]
                runs.append(run_summary(pairs, 1e-6, rounds=8))
            yield title, *runs
        original = read("streams/paired.json")
        again = read("streams/clocks.json")
        require(sha256((REPORTS / "streams/paired.json").read_bytes()).hexdigest() == again["paired_sha256"],
                "same stream workers and inputs")
        require(original["order"] == order, "stream order")
        require(again["samples"].keys() == original["rows"].keys(), "stream inputs")
        for key, title in STREAMS:
            name = key + ".json"
            row = original["rows"][name]
            sample = again["samples"][name]
            require([list(p) for p in sample] == order, key)
            scale = 1e-6 / row["passes"]
            first = list(zip(row["ns"]["before"], row["ns"]["after"], strict=True))
            second = [(p["before"]["elapsed_ns"], p["after"]["elapsed_ns"]) for p in sample]
            yield title, run_summary(first, scale), run_summary(second, scale)


def repeat_chart(group, base):
    scope = "runtime workloads" if group == "memory" else "parsing workloads"
    sources = ([("Runtime", "runtime/pinned.json")] if group == "memory" else
               [("Decimals and filter", "media/pinned.json"), ("JSON streams", "streams/clocks.json")])
    out = [f'<details class="rivals rerun"><summary>Check the repeat · {scope}</summary>',
           '<p>We ran both Vela builds again on one logical CPU. Each strip shows the pairs in order. '
           'Yellow marks a quicker new build, black a slower one. The percentage compares elapsed medians. '
           'The count shows how often the new build took less time.</p>',
           '<div class="trial-head label"><span>Workload</span><span>First run</span><span>One CPU</span></div>']
    for name, first, second in repeat_rows(group):
        out.append(f'<div class="trial"><h4>{escape(name)}</h4><div><small>First run</small>{first}</div>'
                   f'<div><small>One CPU</small>{second}</div></div>')
    for title, path in sources:
        out.append(f'<a href="{base}{path}" class="label">{title} samples ↗</a>')
    out.append('</details>')
    return "\n".join(out)


def led_twice(full, repeat):
    return all(ns["vela"] < min(ns["blood"], ns["rust"]) for ns in (full, repeat))


def trailed_twice(full, repeat):
    return all(ns["vela"] > max(ns["blood"], ns["rust"]) for ns in (full, repeat))


def native_score(cases):
    """Count strict ordering of elapsed medians. A tie earns neither side a lead."""
    out = ['<ul class="native-score" aria-label="Workloads where Vela took less time">']
    for label, rivals in (("Ahead of Blood", ("blood",)), ("Ahead of Rust", ("rust",)),
                          ("Ahead of both", ("blood", "rust"))):
        leads = sum(all(ns["vela"] < ns[rival] for rival in rivals)
                    for ns in (case["median_ns"] for case in cases.values()))
        out.append(f'<li><span>{label}</span><b>{leads} / {len(cases)}</b>'
                   f'<i aria-hidden="true" style="--score:{leads / len(cases):.6%};'
                   f'--tick:{1 / len(cases):.6%}"></i></li>')
    return "".join(out) + "</ul>"


def native_table(full, repeat):
    """Use only the three implementations timed in the same schedule."""
    report = json.loads(full)
    require(report["samples_per_process"] == 5 and len(report["cases"]) == 41, "full suite")
    require(sha256(full).hexdigest() == repeat["full_sha256"], "repeat source")
    workloads = {
        "hex_encode", "hex_decode", "str_push", "str_join", "bytes_push", "vec_push",
        "vec_push_pop", "arena_alloc_20k", "alloc_churn_mixed", "nbody", "json_parse",
        "interner_100k", "map_str_insert", "map_count_words", "map_insert_u64",
        "nested_map_vec_mut", "hashmap", "vec_sort_str", "vec_sort_u64",
        "wire_varint_codec", "diff_10k", "ast_enum_fold", "fails_propagate",
        "zstd_decompress", "f64_parse_and_fmt",
    }
    require(repeat["cases"].keys() == workloads <= report["cases"].keys(), "repeat suite")
    leads = []
    losses = []
    for key, case in repeat["cases"].items():
        first = report["cases"][key]
        require(case["checksum"] == first["checksum"], key)
        if led_twice(first["median_ns"], case["median_ns"]):
            leads.append(key)
        elif trailed_twice(first["median_ns"], case["median_ns"]):
            losses.append(key)

    def names(title, keys):
        if not keys:
            return ""
        items = " · ".join(f"<code>{escape(key)}</code>" for key in keys)
        return f'<p><strong>{title} ({len(keys)})</strong><br>{items}</p>'

    return "\n".join([
        native_score(report["cases"]),
        '<div class="rivals" id="speed">',
        elapsed_table(report["cases"], 1, "All 41 elapsed medians in milliseconds", leads, losses),
        '</div>',
        '<details class="rivals" id="repeat"><summary>Repeat on one CPU · '
        f'{len(workloads)} workloads · {len(leads)} led twice · {len(losses)} trailed twice</summary>',
        '<p>We ran the same three programs in each order twice on one logical CPU. '
        'These lists show where Vela’s median was lower or higher than both rivals '
        'in the full run and again in the repeat.</p>',
        names("Led twice", leads),
        names("Trailed twice", losses),
        '<p>The gap compares Vela with the faster rival in the repeat. '
        'Select a workload to see its time in the full run.</p>',
        elapsed_table(repeat["cases"], 2, "One CPU elapsed medians in milliseconds"),
        '</details>',
    ])


def elapsed_table(cases, rotations, caption, repeated_leads=(), repeated_losses=()):
    """Rank each schedule independently against the faster rival on each row."""
    rankings = []
    for name, case in cases.items():
        values = native_medians(case, rotations)
        ns = case["median_ns"]
        gap = ns["vela"] / min(ns["blood"], ns["rust"]) - 1
        rankings.append((gap, name, values))
    # Preserve the old section fragments as links to the relevant workloads.
    targets = {"bytes_find_any": "search", "alloc_churn_mixed": "memory", "arena_alloc_20k": "array-reuse",
               "f64_parse_and_fmt": "parsing"}
    out = [f'<div class="rival-scroll" tabindex="0" role="region" aria-label="{caption}">',
           '<table><thead><tr><th scope="col">Workload</th>'
           '<th scope="col">Vela</th><th scope="col">Blood</th><th scope="col">Rust</th>'
           '<th scope="col">Vela gap</th></tr></thead><tbody>']
    for gap, name, values in sorted(rankings, reverse=True):
        result = "behind" if gap > 0 else "ahead" if gap < 0 else "tied"
        anchor = escape(targets.get(name, name))
        if rotations == 1:
            confirmed = ' data-led-twice' if name in repeated_leads else ''
            if name in repeated_losses:
                confirmed = ' data-trailed-twice'
            ns = cases[name]["median_ns"]
            slower = "".join(f' data-behind-{rival}="{ns["vela"] / ns[rival] - 1}"'
                             for rival in ("blood", "rust") if ns["vela"] > ns[rival])
            row = f'<tr id="{anchor}" data-result="{result}"{slower}{confirmed}>'
            title = escape(name)
        else:
            row = '<tr>'
            title = f'<a href="#{anchor}">{escape(name)}</a>'
        out.append(f'{row}<th scope="row">{title}</th>')
        for value in values:
            tag = "strong" if value == min(values) else "span"
            out.append(f'<td><{tag} style="--extent:{100 * value/max(values):.2f}%">'
                       f'{value:,.4f}</{tag}></td>')
        delta = f"{abs(gap):.1%}" if abs(gap) >= .0005 else "&lt;0.1%"
        sign = "+" if gap > 0 else "−"
        label = sign + delta if gap else "Equal"
        out.append(f'<td>{label}</td></tr>')
    out.append('</tbody></table></div>')
    return "\n".join(out)


def with_results(html, current=CURRENT):
    start, end = "<!-- measured streams -->", "<!-- end measured streams -->"
    require(html.count(start) == html.count(end) == 1, "JSON stream markers")
    stream_data = [json.loads((current / "public/streams" / name).read_bytes())
                   for name in ("wall.json", "numbers-wall.json", "extended-wall.json")]
    stream_repeat = [json.loads((current / "public/streams" / name).read_bytes())
                     for name in ("primary-second.json", "numbers-second.json", "extended-second.json")]
    html = html[:html.index(start)+len(start)] + "\n" + home_json.stream_table(stream_data, stream_repeat) + "\n" + html[html.index(end):]
    start, end = "<!-- measured writing -->", "<!-- end measured writing -->"
    require(html.count(start) == html.count(end) == 1, "JSON output markers")
    costs = home_json.table(json.loads((current / "public/streams/expanded.json").read_bytes()),
                            json.loads((current / "public/streams/expanded-longer.json").read_bytes()))
    html = html[:html.index(start)+len(start)] + "\n" + costs + "\n" + html[html.index(end):]
    start, end = "<!-- measured builds -->", "<!-- end measured builds -->"
    require(html.count(start) == html.count(end) == 1, "measurement markers")
    table = native_table((current / "full.json").read_bytes(),
                         json.loads((current / "repeat.json").read_bytes()))
    return html[:html.index(start)+len(start)] + "\n" + table + "\n" + html[html.index(end):]


def render(current=CURRENT / "public"):
    def sample(path):
        return json.loads((current / path).read_bytes())

    groups = [*commands(sample), streams(sample), *media(sample), sizes(sample)]
    require([len(g["rows"]) for g in groups] == [3, 4, 3, 4, 2, 2, 3], "category coverage")
    return json.dumps(groups, indent=2, allow_nan=False, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = render()
    page = SITE.with_name("index.html")
    html = with_results(page.read_text())
    if args.check:
        if SITE.read_text() != output or page.read_text() != html:
            raise SystemExit("Stale comparison board, run tools/home_comparisons.py")
    else:
        SITE.write_text(output)
        page.write_text(html)
