"""Recompute JSON reading and writing tables from the matched Linux processes."""
from math import isfinite
from statistics import median

from bench import latin


CASES = {
    "quote ascii": "Quote ASCII", "quote escapes": "Quote escapes",
    "quote unicode": "Quote Unicode", "quote short": "Quote short strings",
    "quote mixed": "Quote mixed text", "quote long": "Quote one long string",
    "filter records": "Filter records", "minify records": "Minify records",
    "minify irregular": "Minify irregular JSON", "minify citm_catalog": "Minify CITM",
}
WORKERS = {
    "quote": {"vela", "blood", "rust", "simdjson", "simdjson loop"},
    "filter": {"vela", "rust raw", "rust typed", "blood raw", "blood typed",
               "simdjson dom", "simdjson on-demand"},
    "minify": {"vela", "rust", "blood doc", "blood pull", "simdjson parse + minify", "simdjson minify"},
}
PARTIAL = {"simdjson on-demand", "simdjson minify"}
NAMES = ("Vela", "Blood", "Rust", "simdjson")


def rows(report, cases=CASES):
    """Use every signed sample and the fastest fully validating mode per reader."""
    if (report["platform"] != "linux" or report["clock"] != "child user + system CPU ns"
            or set(report["cases"]) != cases.keys() or set(report["partial"]) != PARTIAL
            or report["turns"] != 20 or report["batch_mib"] <= 0):
        raise ValueError("Unexpected JSON output protocol")
    result = {}
    for case, title in cases.items():
        data = report["cases"][case]
        size = data["bytes"]
        expected = WORKERS[case.split()[0]]
        if (size <= 0 or data["rounds"] != max(4, min(400, (report["batch_mib"] << 20) // size))
                or data["samples"].keys() != expected or data["summary"].keys() != expected):
            raise ValueError(f"Incomplete measurement for {case}")
        # Current Linux runs finish a full cycle, even when it takes
        # more turns than requested. Older snapshots ran exactly 20.
        turns = report["turns"]
        if "lock_waited_s" in report or "order" in data:
            order = latin.complete(list(data["samples"]), turns)
            if data.get("order") != order:
                raise ValueError(f"Incorrect worker order for {case}")
            turns = len(order)
        costs = {}
        for worker in expected:
            samples = data["samples"][worker]["cpu_ns"]
            if len(samples) != turns or not all(isfinite(x) for x in samples):
                raise ValueError(f"Bad CPU samples for {case} in {worker}")
            ns = median(samples) / size
            if ns != data["summary"][worker]["cpu_ns_per_byte"]:
                raise ValueError(f"Incorrect median for {case} in {worker}")
            if worker not in PARTIAL:
                if ns <= 0:
                    raise ValueError(f"CPU median below clock resolution for {case} in {worker}")
                name = worker.split()[0]
                costs[name] = min(ns, costs.get(name, ns))
        result[title] = tuple(costs[name.lower()] for name in NAMES)
    return result


STREAM_FILES = (
    {"gsoc-2018": "GSoC 2018", "canada": "Canada", "citm_catalog": "CITM catalog"},
    {"doubles": "Doubles", "exponents": "Exponents", "science": "Science", "integers": "Integers"},
    {"twitter": "Twitter", "twitterescaped": "Twitter escaped", "github_events": "GitHub events",
     "update-center": "Update center", "apache_builds": "Apache builds", "random": "Random",
     "instruments": "Instruments", "numbers": "Numbers", "mesh": "Mesh", "mesh.pretty": "Mesh formatted",
     "marine_ik": "Marine IK", "semanticscholar-corpus": "Semantic Scholar",
     "mixed-16m": "Mixed · 16 MiB", "mixed": "Mixed · 119 MB"},
)


def stream_rows(reports):
    """Check all four readers against the same three schedules and recompute ms per pass."""
    results = {}
    workers = tuple(name.lower() for name in NAMES)
    for files, report in zip(STREAM_FILES, reports, strict=True):
        if (report["rounds"] != 12 or not report["platform"].startswith("Linux-")
                or set(report["commands"]) != set(workers)
                or set(report["rows"]) != {f"{name}.json" for name in files}
                or len(report["order"]) != 12
                or any(sorted(turn) != sorted(workers) for turn in report["order"])
                or any(report[k] != reports[0][k] for k in ("revision", "binaries_sha256", "clock", "order"))):
            raise ValueError("Inconsistent JSON stream runs")
        for stem, title in files.items():
            row = report["rows"][stem + ".json"]
            count = row["passes"]
            output = row["stdout"].split()
            if (count < 1 or row["bytes"] <= 0 or len(output) != 14 or output[0] != f"iters={count}"
                    or row.get("unsupported") or set(row["ns"]) != set(workers)
                    or set(row["median_ns"]) != set(workers)):
                raise ValueError(f"Incomplete JSON stream results for {stem}")
            costs = []
            for name in workers:
                samples = row["ns"][name]
                if (len(samples) != 12 or not all(isfinite(x) and x > 0 for x in samples)
                        or median(samples) != row["median_ns"][name]):
                    raise ValueError(f"Bad elapsed samples for {stem} in {name}")
                costs.append(median(samples) / count / 1e6)
            results[title] = costs
    return results


def table(report, repeat=None):
    costs = rows(report)
    both = sum(v < min(b, r) for v, b, r, _ in costs.values())
    summary = (f'Vela used less CPU time per byte than both Blood and Rust '
               f'on <strong>{both} of {len(costs)}</strong> tasks.')
    primary = comparison_table("writing", "JSON output", "Task", costs, summary)
    if repeat is None:
        return primary
    more = writing_repeat(report, repeat)
    led = sum(v < min(b, r) for v, b, r, _ in more.values())
    confirm = (f'With longer batches, Vela used less CPU time per byte than both languages on '
               f'<strong>{led} of {len(more)}</strong> repeated tasks.')
    turns = sorted({len(case["samples"]["vela"]["cpu_ns"]) for case in repeat["cases"].values()})
    count = str(turns[0]) if len(turns) == 1 else f"{turns[0]}–{turns[-1]}"
    return "\n".join((
        primary,
        '<details class="rivals" id="batch-repeat"><summary>Repeat with 1 GiB batches</summary>',
        comparison_table("batches", "Longer JSON writing batches", "Task", more, confirm),
        f'<p id="batches-unit" class="writing-note">CPU ns per input byte · {count} more turns per program</p>',
        '</details>',
    ))


def writing_repeat(first, repeat):
    """Repeat the long string and any task with frequent nonpositive CPU differences."""
    cases = {name: CASES[name] for name, row in first["cases"].items()
             if name == "quote long" or any(sum(x <= 0 for x in worker["cpu_ns"]) >= 5
                                            for worker in row["samples"].values())}
    if (first["batch_mib"] != 128 or repeat["batch_mib"] != 1024
            or repeat["revision"] != first["revision"] or repeat["flags"] != first["flags"]):
        raise ValueError("JSON writing repeat changed protocol")
    costs = rows(repeat, cases)
    for name in cases:
        previous, current = first["cases"][name], repeat["cases"][name]
        if (any(current[key] != previous[key] for key in ("bytes", "input_sha256", "output_sha256"))
                or any(repeat["binaries_sha256"][worker] != first["binaries_sha256"][worker]
                       for worker in current["samples"])):
            raise ValueError("JSON writing repeat changed workers or inputs")
    return costs


def stream_table(reports, repeats):
    first = stream_rows(reports)
    more = stream_rows(repeats)
    for left, right in zip(reports, repeats, strict=True):
        if any(left[k] != right[k] for k in ("revision", "binaries_sha256", "inputs_sha256",
                                            "source_sha256", "clock", "order", "commands")):
            raise ValueError("JSON repeat changed workers or inputs")
        for name, row in left["rows"].items():
            if any(row[k] != right["rows"][name][k] for k in ("bytes", "passes", "stdout")):
                raise ValueError(f"JSON repeat changed work for {name}")

    def leads(costs):
        return {name for name, (v, b, r, _) in costs.items() if v < min(b, r)}

    def head_to_head(costs):
        blood = sum(v < b for v, b, _, _ in costs.values())
        rust = sum(v < r for v, _, r, _ in costs.values())
        return (f'Vela had a lower median than Blood on <strong>{blood} of {len(costs)}</strong> files '
                f'and Rust on <strong>{rust} of {len(costs)}</strong>.')

    led, repeated = leads(first), leads(more)
    summary = (f'{head_to_head(first)} Vela beat both rivals twice on '
               f'<strong>{len(led & repeated)}</strong> files.')
    confirm = (f'{head_to_head(more)} Vela led both rivals on '
               f'<strong>{len(repeated)} of {len(more)}</strong> files in this run.')
    return "\n".join((
        comparison_table("streams", "Full JSON streams", "File", first, summary),
        '<details class="rivals" id="stream-repeat"><summary>Repeat with the same four readers</summary>',
        comparison_table("confirmation", "Repeated JSON streams", "File", more, confirm),
        '<p id="confirmation-unit" class="writing-note">Elapsed ms per pass · 12 more trials per reader</p>',
        '</details>',
    ))


def comparison_table(key, label, column, costs, summary):
    parts = [
        f'<p class="writing-summary">{summary}</p>',
        f'<div class="rivals"><div class="rival-scroll" tabindex="0" role="region" aria-label="{label}">',
        f'<table id="{key}-table" aria-describedby="{key}-unit"><thead><tr><th scope="col">{column}</th>',
        *(f'<th scope="col">{name}</th>' for name in NAMES),
        '</tr></thead><tbody>',
    ]
    for title, values in costs.items():
        parts.append(f'<tr><th scope="row">{title}</th>')
        for value in values:
            tag = 'strong' if value == min(values) else 'span'
            parts.append(f'<td><{tag} data-cost="{value}" style="--extent:{100 * value / max(values):.2f}%">'
                         f'{value:.4f}</{tag}></td>')
        parts.append('</tr>')
    parts.append('</tbody></table></div></div>')
    return "\n".join(parts)
