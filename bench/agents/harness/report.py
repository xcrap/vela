"""Summarize a batch, or compare two, without leaving any run out."""
from bisect import bisect_left, bisect_right
import json
import math
import random
from statistics import median

from .batch import NO_RESULT

METRICS = (
    # key, heading, how to read it
    ("turns", "Turns"), ("output_tokens", "Output tokens"), ("input_tokens", "Input tokens"),
    ("tool_calls", "Tool calls"), ("compiles", "Compiler runs"), ("elapsed_seconds", "Seconds"),
)
SAMPLES = 2000
NAMES = {"vela": "Vela", "rust": "Rust", "blood": "Blood"}


# Equal languages would agree on the direction in all of 5 tasks once in 16
# times, and in all of 6 once in 32. Fewer tasks cannot support a verdict.
MIN_TASKS = 6
# A result is conclusive if equal languages would show it this rarely.
LEVEL = 0.05


def latest(records):
    """The last result of each run, plus the attempts left out. An error of the
    agent's service, or a stopped batch, is not a result."""
    final, left_out = {}, []
    for r in records:
        if r["stopped"] in NO_RESULT:
            left_out.append(r)
            continue
        if r["id"] in final:
            left_out.append(final[r["id"]])
        final[r["id"]] = r
    return list(final.values()), left_out


def total(runs, key):
    return sum(r.get(key) or 0 for r in runs)


def per_solved(runs, key):
    """Everything spent, including on failures, divided by the solved runs."""
    solved = sum(r["final_pass"] for r in runs)
    return total(runs, key) / solved if solved else math.inf


def wilson(good, n):
    if not n:
        return 0.0, 1.0
    z, p = 1.96, good / n
    middle, spread = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (middle - spread) / (1 + z * z / n)), min(1.0, (middle + spread) / (1 + z * z / n))


def matched(a, b):
    """Only runs that both sides finished: the same task and the same repeat."""
    mine, other = ({(r["task"], r["repeat"]) for r in runs} for runs in (a, b))
    return [r for r in a if (r["task"], r["repeat"]) in other], [r for r in b if (r["task"], r["repeat"]) in mine]


def interval(a, b, measure, seed=1):
    """The middle 95% of measure(a, b) after drawing tasks, then runs, at random."""
    rng = random.Random(seed)
    groups = {t: ([r for r in a if r["task"] == t], [r for r in b if r["task"] == t])
              for t in {r["task"] for r in a} & {r["task"] for r in b}}
    names, values = sorted(groups), []
    if len(names) < MIN_TASKS:
        return None
    for _ in range(SAMPLES):
        left, right = [], []
        for t in rng.choices(names, k=len(names)):
            left += rng.choices(groups[t][0], k=len(groups[t][0]))
            right += rng.choices(groups[t][1], k=len(groups[t][1]))
        value = measure(left, right)
        if value is not None:
            values.append(value)
    values.sort()
    return (values[int(len(values) * 0.025)], values[max(0, int(len(values) * 0.975) - 1)]) if values else None


def chances(a, b):
    """How often equal languages would differ this much in at least one row.

    If two languages are equal, swapping their names within a task changes
    nothing. So compare the real difference with those after every such swap. The
    report has seven rows, and one of them is large by chance more often than any
    single one. Each row is therefore judged against the most unusual row of each
    swap (Westfall and Young). The first value belongs to the pass rate.
    """
    keys = [k for k, _ in METRICS]
    sums = {}
    for side, runs in enumerate((a, b)):
        for r in runs:
            row = sums.setdefault(r["task"], ([0] * (len(keys) + 2), [0] * (len(keys) + 2)))[side]
            for i, x in enumerate((1, r["final_pass"], *(r.get(k) or 0 for k in keys))):
                row[i] += x
    names = sorted(sums)
    if not names:
        return [1.0] * (len(keys) + 1)
    # A swap of every task mirrors the difference, so the first task stays.
    if len(names) <= 12:
        swaps = range(1 << (len(names) - 1))
    else:
        rng = random.Random(1)
        swaps = [0] + [rng.getrandbits(len(names) - 1) for _ in range(SAMPLES)]
    effects = []
    for swap in swaps:
        left, right = [0] * (len(keys) + 2), [0] * (len(keys) + 2)
        for i, t in enumerate(names):
            x, y = sums[t][::-1] if i and swap >> (i - 1) & 1 else sums[t]
            left, right = [p + q for p, q in zip(left, x)], [p + q for p, q in zip(right, y)]
        effects.append(sizes(left, right))
    # The share of swaps that reach each size, per row, then the least per swap.
    rare = []
    for row in zip(*effects):
        order = sorted(row)
        rare.append([1 - bisect_left(order, x) / len(order) for x in row])
    least = sorted(min(column) for column in zip(*rare))
    return [bisect_right(least, row[0] + 1e-9) / len(least) for row in rare]


def sizes(left, right):
    """How far apart two sums are in every row, regardless of the direction."""
    found = [round(abs(left[1] / left[0] - right[1] / right[0]), 9)]
    for x, y in zip(left[2:], right[2:]):
        x, y = (cost / side[1] if side[1] else math.inf for cost, side in ((x, left), (y, right)))
        found.append(0.0 if x == y else math.inf if 0 in (x, y) or math.inf in (x, y) else round(abs(math.log(x / y)), 9))
    return found


def ratio(key):
    """Cost per solved run of a relative to b, or None if neither solved a run."""
    def measure(a, b):
        x, y = per_solved(a, key), per_solved(b, key)
        if x == y:
            return None if x == math.inf else 1.0
        return math.inf if y == 0 or x == math.inf else x / y
    return measure


def gap(a, b):
    return sum(r["final_pass"] for r in a) / len(a) - sum(r["final_pass"] for r in b) / len(b)


def times(x):
    """A ratio, or a dash if a side solved nothing."""
    return "–" if x in (None, 0, math.inf) else f"{x:.2f}×"


def number(x):
    if x is None:
        return "–"
    if x == math.inf:
        return "none solved"
    return f"{x:,.0f}" if x >= 100 or x == int(x) else f"{x:.1f}"


def share(good, n):
    low, high = wilson(good, n)
    return f"{good}/{n} ({100 * good / n:.0f}%, {100 * low:.0f}–{100 * high:.0f}%)" if n else "–"


def table(head, rows):
    lines = ["| " + " | ".join(head) + " |", "| --- |" + " ---: |" * (len(head) - 1)]
    return "\n".join(lines + ["| " + " | ".join(str(c) for c in row) + " |" for row in rows])


def groups(runs):
    """Runs by language and guide, in a fixed order."""
    keys = sorted({(r["guide"], r["lang"]) for r in runs},
                  key=lambda k: (not k[0], list(NAMES).index(k[1])))
    return [(lang, guide, [r for r in runs if (r["guide"], r["lang"]) == (guide, lang)])
            for guide, lang in keys]


def title(lang, guide):
    return f"{NAMES[lang]}, {'with guide' if guide else 'no guide'}"


def versus(name_a, a, name_b, b):
    """Rows that state for each measure who did better, wins and losses alike."""
    a, b = matched(a, b)
    if not a:
        return f"{name_a} and {name_b} have not finished the same run yet."
    chance = chances(a, b)
    d, ci = gap(a, b), interval(a, b, gap)
    rows = [("Final pass rate", f"{100 * d:+.0f} points",
             f"{100 * ci[0]:+.0f} to {100 * ci[1]:+.0f}" if ci else "too few tasks",
             share_of(chance[0]), verdict(name_a, name_b, d, chance[0], ci and ci[0] == ci[1]))]
    for (key, heading), p in zip(METRICS, chance[1:]):
        x, ci = ratio(key)(a, b), interval(a, b, ratio(key))
        rows.append((f"{heading} per solved run", times(x),
                     "–" if x is None else f"{times(ci[0])} to {times(ci[1])}" if ci else "too few tasks",
                     "–" if x is None else share_of(p),
                     "neither solved a task" if x is None else verdict(name_a, name_b, 1 - x, p, ci and ci[0] == ci[1])))
    count = len({r["task"] for r in a})
    return (f"Based on {len(a)} runs of {name_a} and {len(b)} of {name_b}, matched by task and repeat, "
            f"from {count} task{'s' * (count != 1)}.\n\n"
            + table(("Measure", f"{name_a} relative to {name_b}", "Likely range", "Chance", "Result"), rows))


def share_of(p):
    return "<1%" if p < 0.01 else f"{100 * p:.0f}%"


def verdict(name_a, name_b, advantage, chance, constant):
    """Equal numbers prove little, unless every draw of tasks gives the same."""
    if advantage == 0:
        return "equal" if constant else "equal, inconclusive"
    return f"{name_a if advantage > 0 else name_b} better" + ("" if chance <= LEVEL else ", inconclusive")


def summarize(runs):
    out = []
    for lang, guide, group in groups(runs):
        solved = [r for r in group if r["final_pass"] and r.get("solved_at")]
        entry = {"lang": lang, "guide": guide, "runs": len(group),
                 "first_pass": sum(r["first_pass"] for r in group),
                 "final_pass": sum(r["final_pass"] for r in group),
                 "solved_then_broken": sum(bool(r.get("solved_at")) and not r["final_pass"] for r in group),
                 "stopped": {}, "median": {}, "per_solved": {}, "median_until_solved": {}}
        for r in group:
            entry["stopped"][r["stopped"]] = entry["stopped"].get(r["stopped"], 0) + 1
        for key, _ in METRICS:
            values = [r[key] for r in group if r.get(key) is not None]
            entry["median"][key] = median(values) if values else None
            each = per_solved(group, key)
            entry["per_solved"][key] = None if each == math.inf else round(each, 2)
        for key in ("turns", "output_tokens", "input_tokens", "compiles"):
            entry["median_until_solved"][key] = median(r["solved_at"][key] for r in solved) if solved else None
        out.append(entry)
    return out


def render(manifest, records):
    runs, extra = latest(records)
    left_out = ["## Attempts left out", "These attempts ended with an error of the agent, its service or the harness, "
                "or the batch was stopped while they ran. They say nothing about a language and are not part of any "
                "number above. `run.py resume` repeats them.", every(extra)] if extra else []
    if not runs:
        return "\n\n".join(["# Agent benchmark", "No run has finished.", *left_out]) + "\n"
    summary = summarize(runs)
    models = sorted({r["model"] for r in runs if r.get("model")}) or [str(manifest["model"])]
    parts = ["# Agent benchmark" + (f": {manifest['label']}" if manifest.get("label") else ""),
             f"{len(runs)} of {len(manifest['runs'])} planned runs finished. Model {', '.join(models)}, "
             f"effort {manifest['effort'] or 'default'}, {manifest['agent_version']}. "
             + "; ".join(v["version"] for v in manifest["toolchains"].values()) + "."
             + (" Vela agents could use the Vela MCP server." if manifest.get("vela_mcp") else "")]
    if len(runs) < len(manifest["runs"]):
        done = {r["id"] for r in runs}
        missing = {}
        for r in manifest["runs"]:
            missing[NAMES[r["lang"]]] = missing.get(NAMES[r["lang"]], 0) + (r["id"] not in done)
        parts.append("**This batch is incomplete.** Runs without a result: "
                     + ", ".join(f"{k} {n}" for k, n in missing.items()) + ". The tables by language may therefore "
                     "cover different tasks. The comparisons only use runs that both languages finished.")
    if not manifest["sandboxed"]:
        parts.append("**These runs were not isolated.** The agent could read the hidden tests.")
    parts += ["## Solved runs", table(
        ("", "Runs", "First try", "Final", "Ended early"),
        [(title(e["lang"], e["guide"]), e["runs"], share(e["first_pass"], e["runs"]),
          share(e["final_pass"], e["runs"]),
          ", ".join(f"{n} {k}" for k, n in sorted(e["stopped"].items()) if k != "completed") or "none")
         for e in summary]),
        "The range in parentheses is a 95% interval for the rate. Runs that ended early count as they were left."]
    parts += ["## Cost of a solved run", table(
        ("", *(h for _, h in METRICS)),
        [(title(e["lang"], e["guide"]), *(number(math.inf if e["per_solved"][k] is None else e["per_solved"][k])
                                          for k, _ in METRICS)) for e in summary]),
        "Everything a language used, including failed runs, divided by its number of solved runs. Lower is better."]
    parts += ["## Typical run", table(
        ("", *(h for _, h in METRICS), "Turns until correct", "Output tokens until correct"),
        [(title(e["lang"], e["guide"]), *(number(e["median"][k]) for k, _ in METRICS),
          number(e["median_until_solved"]["turns"]), number(e["median_until_solved"]["output_tokens"]))
         for e in summary]),
        "Medians. The last two columns cover solved runs only, so read them together with the rates above."
        + "".join(f" {title(e['lang'], e['guide'])}: {e['solved_then_broken']} more had a correct version and broke it "
                  "again." for e in summary if e["solved_then_broken"])]
    by = {(lang, guide): group for lang, guide, group in groups(runs)}
    for guide in (True, False):
        for rival in ("rust", "blood"):
            if ("vela", guide) in by and (rival, guide) in by:
                parts += [f"## Vela against {NAMES[rival]}, {'with' if guide else 'no'} guide",
                          versus("Vela", by["vela", guide], NAMES[rival], by[rival, guide])]
    if any(p.startswith("## Vela against") for p in parts):
        parts.append("**Likely range** is the middle 95% after drawing tasks and runs at random. **Chance** is how often "
                     "two equal languages would show a difference this large in any row of the table. Above 5% the "
                     "result is inconclusive, even if the range looks clear.")
    parts += ["## Final passes by task", by_task(runs)]
    parts += ["## Every run", every(runs)]
    return "\n\n".join(parts + left_out) + "\n"


def by_task(runs):
    columns = [(lang, guide) for lang, guide, _ in groups(runs)]
    rows = []
    for task in sorted({r["task"] for r in runs}):
        row = [task]
        for lang, guide in columns:
            mine = [r for r in runs if (r["task"], r["lang"], r["guide"]) == (task, lang, guide)]
            row.append(f"{sum(r['final_pass'] for r in mine)}/{len(mine)}" if mine else "–")
        rows.append(row)
    return table(("Task", *(title(*c) for c in columns)), rows)


def every(runs):
    rows = []
    for r in sorted(runs, key=lambda r: (r["task"], list(NAMES).index(r["lang"]), not r["guide"], r["repeat"])):
        score = r.get("score") or {}
        cases = f"{score['passed']}/{score['total']}" if score.get("build") else "no build" if score else "–"
        rows.append((r["evidence"], "pass" if r["final_pass"] else "**fail**", "yes" if r["first_pass"] else "no",
                     cases, *(number(r.get(k)) for k, _ in METRICS), r["stopped"]))
    return table(("Run", "Final", "First try", "Cases", *(h for _, h in METRICS), "Ended"), rows)


def compare(old, new):
    """Compare the languages that two batches share, for example two Vela versions."""
    (ma, ra), (mb, rb) = old, new
    a, b = latest(ra)[0], latest(rb)[0]
    names = ma.get("label") or "first batch", mb.get("label") or "second batch"
    if names[0] == names[1]:
        names = names[0] + " (first)", names[1] + " (second)"
    parts = [f"# {names[1]} compared with {names[0]}"]
    warnings = [k.replace("_", " ") for k in ("agent", "agent_version", "model", "effort", "max_turns", "timeout",
                                              "max_budget_usd", "harness", "rules", "sandboxed")
                if ma.get(k) != mb.get(k)]
    if warnings:
        parts.append("**These batches differ in more than the toolchain:** " + ", ".join(warnings) + ".")

    def hashes(manifest, lang):
        return {t: own[lang] for t, own in manifest["tasks"].items() if lang in own}

    left = {(l, g): r for l, g, r in groups(a)}
    right = {(l, g): r for l, g, r in groups(b)}
    single = [title(*key) for key in [*left, *right] if (key in left) != (key in right)]
    if single:
        parts.append("**Only in one batch:** " + ", ".join(single) + ".")
    for key in right:
        if key in left:
            one, two = hashes(ma, key[0]), hashes(mb, key[0])
            shared = {t for t in one if one[t] == two.get(t)}
            dropped = sorted((set(one) | set(two)) - shared)
            changes = []
            if ma["toolchains"].get(key[0]) != mb["toolchains"].get(key[0]):
                changes.append("a different toolchain")
            if key[1] and ma["guides"].get(key[0]) != mb["guides"].get(key[0]):
                changes.append("a different guide")
            if key[0] == "vela" and ma.get("vela_mcp") != mb.get("vela_mcp"):
                changes.append("the MCP server in only one of them")
            parts += [f"## {title(*key)}",
                      f"The second batch has {' and '.join(changes) or 'the same toolchain and guide'}."
                      + (f" **Left out**, because the task is missing or differs: {', '.join(dropped)}." if dropped else ""),
                      versus(names[1], [r for r in right[key] if r["task"] in shared],
                             names[0], [r for r in left[key] if r["task"] in shared])]
    if len(parts) == 1:
        parts.append("The batches have no language and task in common.")
    parts.append("A language whose toolchain did not change shows how much two batches differ by chance.")
    return "\n\n".join(parts) + "\n"


def save(folder, manifest, records):
    runs, extra = latest(records)
    summary = {k: v for k, v in manifest.items() if k != "runs"}
    summary.update(planned=len(manifest["runs"]), finished=len(runs), left_out=len(extra),
                   groups=summarize(runs) if runs else [])
    (folder / "summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    (folder / "report.md").write_text(render(manifest, records))
