"""Recompute the nine JSON output rows from the matched Linux processes."""
from math import isfinite
from statistics import median


CASES = {
    "quote ascii": "Quote ASCII", "quote escapes": "Quote escapes",
    "quote unicode": "Quote Unicode", "quote short": "Quote short strings",
    "quote mixed": "Quote mixed text", "quote long": "Quote one long string",
    "filter records": "Filter records", "minify records": "Minify records",
    "minify citm_catalog": "Minify CITM",
}
WORKERS = {
    "quote": {"vela", "blood", "rust", "simdjson", "simdjson loop"},
    "filter": {"vela", "rust raw", "rust typed", "blood raw", "blood typed",
               "simdjson dom", "simdjson on-demand"},
    "minify": {"vela", "rust", "blood doc", "blood pull", "simdjson parse + minify", "simdjson minify"},
}
PARTIAL = {"simdjson on-demand", "simdjson minify"}
NAMES = ("Vela", "Blood", "Rust", "simdjson")


def rows(report):
    """Use every signed sample and the fastest fully validating mode per reader."""
    if (report["platform"] != "linux" or report["clock"] != "child user + system CPU ns"
            or set(report["cases"]) != CASES.keys() or set(report["partial"]) != PARTIAL
            or report["turns"] != 20 or report["batch_mib"] <= 0):
        raise ValueError("Unexpected JSON output protocol")
    result = {}
    for case, title in CASES.items():
        data = report["cases"][case]
        size = data["bytes"]
        expected = WORKERS[case.split()[0]]
        if (size <= 0 or data["rounds"] != max(4, min(400, (report["batch_mib"] << 20) // size))
                or data["samples"].keys() != expected or data["summary"].keys() != expected):
            raise ValueError(f"Incomplete measurement for {case}")
        costs = {}
        for worker in expected:
            samples = data["samples"][worker]["cpu_ns"]
            if len(samples) != report["turns"] or not all(isfinite(x) for x in samples):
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


def table(report):
    costs = rows(report)
    both = sum(v < min(b, r) for v, b, r, _ in costs.values())
    parts = [
        f'<p class="writing-summary">Vela used less CPU time per byte than both Blood and Rust '
        f'on <strong>{both} of {len(costs)}</strong> tasks.</p>',
        '<div class="rivals"><div class="rival-scroll" tabindex="0" role="region" aria-label="JSON output">',
        '<table id="writing-table" aria-describedby="writing-unit"><thead><tr><th scope="col">Task</th>',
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
