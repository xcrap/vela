"""Plan a set of runs, carry them out in random order and keep every result."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
import platform
import random
import threading
import time

from . import prompt, runner
from .files import digest
from .tasks import HERE, tree

GUIDES = {"with": (True,), "without": (False,), "both": (True, False)}
MAX_ERRORS = 3
# How a run can end without saying anything about the language.
NO_RESULT = ("agent_error", "harness_error", "interrupted")


def plan(tasks, langs, guides, repeats, seed):
    """Every combination once per repeat. Each repeat has its own random order."""
    rng, runs = random.Random(seed), []
    for repeat in range(1, repeats + 1):
        block = [(t.id, lang, guide) for t in tasks for lang in langs for guide in GUIDES[guides]]
        rng.shuffle(block)
        for task, lang, guide in block:
            name = f"{task}-{lang}-{'guide' if guide else 'bare'}-{repeat}"
            runs.append({"id": name, "task": task, "lang": lang, "guide": guide, "repeat": repeat})
    return runs


def harness_hash():
    files = {k: v for k, v in tree(HERE / "harness").items() if k.endswith(".py")}
    return digest(files)


def describe(options, adapter, stage, tasks, guides, runs):
    """Everything needed to judge whether two batches can be compared."""
    return {
        "format": 2, "label": options.label, "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "agent": adapter.name, "agent_version": adapter.version(), "model": options.model,
        "effort": options.effort, "max_turns": options.max_turns, "timeout": options.timeout,
        "max_budget_usd": options.max_budget_usd, "seed": options.seed, "jobs": options.jobs,
        "vela_mcp": options.vela_mcp,
        "system": f"{platform.system()} {platform.release()} {platform.machine()}",
        "sandboxed": stage.sandboxed, "toolchains": stage.versions, "harness": harness_hash(),
        "tasks": {t.id: {lang: t.hash(lang) for lang in stage.langs} for t in tasks},
        "guides": {lang: {"sha256": hashlib.sha256(text.encode()).hexdigest(), "bytes": len(text.encode())}
                   for lang, text in guides.items()},
        "rules": hashlib.sha256((prompt.RULES + json.dumps(prompt.LAYOUT, sort_keys=True)).encode()).hexdigest(),
        "runs": runs,
    }


# Fields that must stay equal when a stopped batch continues.
FIXED = ("agent", "agent_version", "model", "effort", "max_turns", "timeout", "max_budget_usd",
         "vela_mcp", "sandboxed", "toolchains", "harness", "tasks", "guides", "rules")


def changed(old, new):
    return [k for k in FIXED if old.get(k) != new.get(k)]


def read(folder):
    """The manifest and every record, in the order in which the runs finished."""
    manifest = json.loads((folder / "manifest.json").read_text())
    path = folder / "runs.jsonl"
    # A crash or a full disk can cut off the last line. That run counts as missing.
    text = path.read_text() if path.is_file() else ""
    return manifest, [json.loads(line) for line in text[:text.rfind("\n") + 1].splitlines()]


def mend(path):
    """Remove a last line that was cut off, so that the next record starts a new one."""
    data = path.read_bytes() if path.is_file() else b""
    if data and not data.endswith(b"\n"):
        os.truncate(path, data.rfind(b"\n") + 1)


def pending(manifest, records):
    """Runs without a result. An error of the agent's service says nothing about a
    language, so those runs are repeated."""
    done = {r["id"] for r in records if r["stopped"] not in NO_RESULT}
    return [r for r in manifest["runs"] if r["id"] not in done]


def carry_out(folder, runs, stage, scorer, tasks, guides, adapter_for, options, say=print):
    """Append one record per run. Returns None, or why the batch ended early:
    "errors" when the agent itself keeps failing, "interrupted" for Ctrl-C."""
    by_id, lock = {t.id: t for t in tasks}, threading.Lock()
    state, halt = {"errors": 0, "done": 0, "stop": None}, threading.Event()
    mend(folder / "runs.jsonl")

    def one(item):
        if state["stop"]:
            return
        attempt = 1
        while (folder / "runs" / f"{item['id']}.{attempt}").exists():
            attempt += 1
        out = folder / "runs" / f"{item['id']}.{attempt}"
        task, began = by_id[item["task"]], time.strftime("%Y-%m-%dT%H:%M:%S%z")
        guide = guides[item["lang"]] if item["guide"] else None
        try:
            record = runner.run(stage, scorer, task, item["lang"], guide,
                                adapter_for(task, item["lang"]), options.timeout, out, options.vela_mcp, halt)
        except Exception as error:  # Keep a record of every run, whatever happened.
            record = {"stopped": "harness_error", "error": f"{type(error).__name__}: {error}"[:500],
                      "first_pass": False, "final_pass": False}
        record = {**item, "attempt": attempt, "started": began, "evidence": out.name, **record}
        with lock:
            with open(folder / "runs.jsonl", "a") as f:
                f.write(json.dumps(record) + "\n")
            state["done"] += 1
            broken = record["stopped"] in ("agent_error", "harness_error")
            state["errors"] = state["errors"] + 1 if broken else 0
            say(f"[{state['done']}/{len(runs)}] {line(record)}")
            if state["errors"] >= MAX_ERRORS:
                state["stop"] = "errors"

    with ThreadPoolExecutor(options.jobs) as pool:
        try:
            list(pool.map(one, runs))
        except KeyboardInterrupt:
            state["stop"] = "interrupted"
            halt.set()
    return state["stop"]


def line(record):
    verdict = "pass" if record["final_pass"] else "fail"
    if record["first_pass"]:
        verdict += " (first try)"
    text = f"{record['id']}: {verdict}"
    if "turns" in record:
        text += (f", {record['turns']} turns, {record['output_tokens']} output tokens, "
                 f"{record['compiles']} compiles, {record['elapsed_seconds']:.0f} s")
    if record["stopped"] != "completed":
        text += f" [{record['stopped']}: {record['error']}]"
    return text
