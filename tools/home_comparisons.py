#!/usr/bin/env python3
"""Build the 21 published comparisons from this checkout's raw samples."""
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
from bench.homepage import paired as trials

REPORTS = ROOT / "bench/results/v0.9-linux-churn"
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


def commands(changes, sample=read):
    report = sample(CLI)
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


def streams(sample=read):
    primary = sample(JSON)
    comparison_file = "streams/paired.json"
    previous = sample(comparison_file)
    require(primary["binaries_sha256"]["vela"] == previous["binaries_sha256"]["after"], "Vela binary")
    data = primary["rows"]
    rows = []
    for key, title in STREAMS:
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


def media(changes, sample=read):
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


def sizes(sample=read):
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


def build_table(groups):
    by_id = {group["id"]: group["rows"] for group in groups}
    def pairs(key):
        rows = []
        for r in by_id[key]:
            if "paired" in r:
                competitors = r["series"][:3]
                require([s["label"] for s in competitors] == [label for _, label in LANGS], key)
                rows.append((r["name"], dict(r["paired"], rivals=[s["value"] for s in competitors])))
        return rows

    # jq and jaq share the same two Vela executables and samples.
    filters = pairs("tools")
    require(len(filters) == 2 and filters[0][1] == filters[1][1], "shared filter")
    base = f"https://github.com/xcrap/vela/blob/main/bench/results/{REPORTS.name}/"
    sections = [
        ("speed", "Latest", latest_changes(),
         f'Twelve pairs per workload on one CPU. We alternated <a href="{base}arrays/README.md#two-vela-builds">'
         'the two builds</a> and checked the answers on every run. Compare all three languages below or '
         f'see <a href="{base}arrays/README.md#whole-process-cpu-time">whole-process CPU time</a>.'),
        ("parsing", "Parsing", pairs("floats") + [("JSON filter", filters[0][1])] + pairs("json"),
         "Elapsed time per file, or per complete traversal for the three JSON streams. Includes file loading and startup."),
        ("memory", "Runtime", native_changes(),
         "Each process reports the median of five passes. The clock excludes startup and fixture setup. "
         "The new build can keep local vector headers on the stack and pair independent floating-point operations on x86-64. Expand the CPU comparison to include initialization and all five passes."),
        ("search", "Search", pairs("grep"),
         "The search algorithms are unchanged. Both builds ran in the same rotation as Rust, Blood and ripgrep."),
    ]
    require([len(rows) for _, _, rows, _ in sections] == [len(LATEST), 6, len(RUNTIME), 2], "pair coverage")
    out = []
    for key, title, rows, note in sections:
        out.append(f'<section class="pair-set" id="{key}"><h3>{title}</h3>')
        out.append(f'<p>{note}</p>')
        out.append('<div class="build-row label" aria-hidden="true"><span>Workload ↗</span>'
                   '<span>Before</span><span>After</span><span>Time change</span><span>Quicker pairs</span></div>')
        # Share a zero line and use one scale for both sides in a group.
        cap = max(50, max(abs(100 * (p["after"] / p["before"] - 1)) for _, p in rows))
        for name, pair in rows:
            change = 100 * (pair["after"] / pair["before"] - 1)
            label = f"{change:+.1f}%".replace("-", "−") if abs(change) >= 0.05 else "≈ 0%"
            side = "less" if change < 0 else "more"
            out.append(f'<div class="build-row"><a href="{base}{pair["report"]}">{escape(name)} ↗</a>'
                       f'<span><b>Before </b>{pair["before"]:,.3f} ms</span>'
                       f'<span><b>After </b>{pair["after"]:,.3f} ms</span>'
                       f'<span class="change {side}"><i aria-hidden="true" style="--span:{50 * abs(change)/cap:.3f}%"></i>'
                       f'<b>Time change </b>{label}</span>'
                       f'<span><b>Quicker pairs </b>{pair["improved"]} / {pair["rounds"]}</span></div>')
        out.append(nbody_table(base) if key == "speed" else rival_table(rows))
        if key in ("parsing", "memory"):
            out.append(repeat_chart(key, base))
        if key == "memory":
            out.append(process_table(cpu=True))
            out.append(process_table(cpu=False))
            out.append(packet_table(base))
            out.append(arena_table(base))
        out.append('</section>')
    return "\n".join(out)


def with_builds(html, groups):
    start, end = "<!-- measured builds -->", "<!-- end measured builds -->"
    require(html.count(start) == html.count(end) == 1, "build markers")
    return html[:html.index(start)+len(start)] + "\n" + build_table(groups) + "\n" + html[html.index(end):]


def render(current=REPORTS / "arrays/public", previous=REPORTS / "speed/public"):
    def sample(path):
        return json.loads((current / path).read_bytes())

    report = sample(PAIRS)
    trials.replay(report, previous, current)
    changes = {name: paired(PAIRS, row["seconds"]["before"], row["seconds"]["after"], 1000)
               for name, row in report["rows"].items()}
    baseline = json.loads((previous / JSON).read_bytes())
    require(sample("streams/paired.json")["binaries_sha256"]["before"] == baseline["binaries_sha256"]["vela"],
            "previous stream reader")
    baseline = json.loads((previous / CLI).read_bytes())
    require(sample(CLI)["checks"]["binaries_sha256"]["baseline"] == baseline["checks"]["binaries_sha256"]["vela-cli"],
            "previous CLI")
    groups = [*commands(changes, sample), streams(sample), *media(changes, sample), sizes(sample)]
    require([len(g["rows"]) for g in groups] == [3, 4, 3, 4, 2, 2, 3], "category coverage")
    return json.dumps(groups, indent=2, allow_nan=False, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = render()
    page = SITE.with_name("index.html")
    # The repeat and process charts refer to the original matched runs.
    html = with_builds(page.read_text(), json.loads(render(REPORTS, PRIOR)))
    if args.check:
        if SITE.read_text() != output or page.read_text() != html:
            raise SystemExit("Stale comparison board, run tools/home_comparisons.py")
    else:
        SITE.write_text(output)
        page.write_text(html)
