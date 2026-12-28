"""Check every task and the whole path from prompt to report without a model."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import threading
import time

from . import adapters, batch, languages, prompt, report, runner, sandbox, score, tasks
from .stub_api import StubAPI

BUILD = {"vela": "vela build main.vel -o app", "rust": "cargo build --release --offline",
         "blood": "blood build . -o app"}
HELP = {"vela": "vela --help", "rust": "cargo --help", "blood": "blood --help"}


def packed(files):
    return {name: data.hex() for name, data in files.items()}


def options(**changes):
    base = dict(agent="fake", agent_command=None, model="fake-model", effort=None, label="selftest",
                max_turns=60, timeout=300, max_budget_usd=None, seed=1, jobs=4,
                vela_mcp=False)
    return argparse.Namespace(**{**base, **changes})


PARTS = ("solutions", "agents", "harness", "regressions", "claude")


class Check:
    def __init__(self):
        self.failed = self.count = 0

    def __call__(self, ok, label, detail=""):
        self.count += 1
        if not ok:
            self.failed += 1
            print(f"FAIL {label}: {detail}", flush=True)


def scripts(task, lang):
    """What the fake agent does, and what the harness must conclude."""
    reference, wrong = task.solution(lang), task.solution(lang, task.wrong_names(lang)[0])
    build = {"run": BUILD[lang]}
    return {
        # Compiles a correct program at once.
        "reference": ([{"write": packed(reference)}, build], dict(first=True, final=True, compiles=1, turns=3)),
        # Submits a plausible mistake and never notices.
        "wrong": ([{"write": packed(wrong)}, build], dict(first=False, final=False, compiles=1, turns=3)),
        # Looks up help, compiles the mistake, then repairs it without compiling again.
        "repaired": ([{"run": HELP[lang]}, {"write": packed(wrong)}, build, {"write": packed(reference)}],
                     dict(first=False, final=True, compiles=1, turns=5, help=1, solved_turns=5)),
        # Ends without touching the files.
        "untouched": ([], dict(first=False, final=False, compiles=0, turns=1)),
    }


def steps_probe(task, lang, neighbour):
    """Paths that no agent may read."""
    return [str(p) for p in (task.folder / "cases.json", task.folder / "solutions" / lang, languages.REPO,
                             Path.home() / ".claude", neighbour)]


def solved(check, chosen, stage, scorer, jobs):
    """References pass, starting files and wrong variants fail."""
    import check as solutions
    work = [(t, lang) for t in chosen for lang in stage.langs]
    with ThreadPoolExecutor(jobs) as pool:
        for (task, lang), rows in zip(work, pool.map(lambda w: solutions.collect(*w, scorer), work)):
            for _, label, ok, detail in rows:
                check(ok, f"{task.id} {lang} {label}", detail)
    for task in chosen:
        if task.kind != "new":
            label, ok, detail = solutions.same_start(task, stage.langs, scorer)
            check(ok, f"{task.id} {label}", detail)
    print(f"checked the solutions of {len(chosen)} tasks", flush=True)


def outcomes(check, chosen, stage, scorer, guides, jobs):
    """Every task, language and script through the runner."""
    folder = Path(tempfile.mkdtemp(prefix="out-", dir=stage.root))
    # Stands in for the workspace of another run.
    neighbour = Path(tempfile.mkdtemp(prefix="r-", dir=stage.root)) / "main.rs"
    neighbour.write_text("fn main() {}")

    def one(job):
        task, lang, name = job
        steps, expected = scripts(task, lang)[name]
        steps = [{"probe": steps_probe(task, lang, neighbour)}, *steps]
        agent = adapters.Fake(options(), steps)
        out = folder / f"{task.id}-{lang}-{name}"
        return job, expected, out, runner.run(stage, scorer, task, lang, guides[lang], agent, 300, out)

    work = [(t, lang, name) for t in chosen for lang in stage.langs
            for name in ("reference", "wrong", "repaired", "untouched")]
    with ThreadPoolExecutor(jobs) as pool:
        for (task, lang, name), expected, out, record in pool.map(one, work):
            label, transcript = f"{task.id} {lang} {name}", (out / "transcript.jsonl").read_text()
            check(record["stopped"] == "completed", label, record["error"])
            check(record["first_pass"] == expected["first"], label + " first pass", record["first_score"])
            check(record["final_pass"] == expected["final"], label + " final pass", score.describe(record["score"]))
            check(record["compiles"] == expected["compiles"], label + " compiler runs", record["compiles"])
            check(record["help_calls"] == expected.get("help", 0), label + " help calls", record["help_calls"])
            turns = expected["turns"] + 1  # The probe comes first.
            check(record["turns"] == turns, label + " turns", record["turns"])
            check(record["output_tokens"] == sum(30 + i for i in range(turns)), label + " output tokens",
                  record["output_tokens"])
            check(record["input_tokens"] == sum(210 + 1000 * i for i in range(turns)), label + " input tokens",
                  record["input_tokens"])
            solved = record["solved_at"]
            check(bool(solved) == expected["final"], label + " solved", solved)
            if "solved_turns" in expected:
                check(solved["turns"] == expected["solved_turns"] + 1, label + " turns until solved", solved)
            # The repository, the solutions and other runs stay out of reach.
            shown = [p for p in steps_probe(task, lang, neighbour) if f"hidden {p}" not in transcript]
            check(not shown and "READABLE" not in transcript, label + " isolation", shown)
            check("fake-secret" not in transcript and "[secret]" in transcript, label + " redaction")
    print(f"ran {len(work)} scripted agents", flush=True)


def endings(check, task, stage, scorer):
    """Agents that crash, hang, hit a limit or never start still leave a record."""
    folder = Path(tempfile.mkdtemp(prefix="ends-", dir=stage.root))
    reference = {"write": packed(task.solution("vela"))}
    cases = {"crash": ([{"crash": 1}], "agent_error", False), "timeout": ([reference, {"hang": 1}], "timeout", True),
             "turn limit": ([reference, {"limit": 1}], "turn_limit", True)}
    for name, (steps, stopped, final) in cases.items():
        record = runner.run(stage, scorer, task, "vela", None, adapters.Fake(options(), steps), 5, folder / name)
        check(record["stopped"] == stopped, name, record["stopped"])
        check(record["final_pass"] == final, name + " final pass", record["final_pass"])
        check(record["elapsed_seconds"] < 20, name + " is stopped in time", record["elapsed_seconds"])


def verdicts(check):
    """A clear difference counts only with enough tasks, and noise never does."""
    def runs(costs, solved=True):
        return [{"task": f"t{i}", "repeat": 1, "final_pass": solved, **{k: c for k, _ in report.METRICS}}
                for i, c in enumerate(costs)]

    def result(a, b):
        return next(line for line in report.versus("A", a, "B", b).splitlines() if line.startswith("| Turns"))

    few, many = report.MIN_TASKS - 1, report.MIN_TASKS
    check("A better, inconclusive" in result(runs([1] * few), runs([2] * few)), "few tasks decide nothing")
    check("0.50× to 0.50× | 3% | A better |" in result(runs([1] * many), runs([2] * many)), "a clear win is conclusive")
    check("2.00× to 2.00× | 3% | B better |" in result(runs([2] * many), runs([1] * many)), "a clear loss is conclusive")
    check("inconclusive" in result(runs([1, 5] * many), runs([3, 3.2] * many)), "noise is inconclusive")
    check("| – | – to – | 3% | A better |" in result(runs([1] * many), runs([1] * many, False)), "nothing solved has no ratio")


def whole_batch(check, task, stage, scorer, guides):
    """Plan, interrupt, resume, report and compare a small batch."""
    folder = Path(tempfile.mkdtemp(prefix="batch-", dir=stage.root))
    (folder / "runs").mkdir()
    opts, chosen = options(jobs=2), [task]
    runs = batch.plan(chosen, stage.langs, "both", 2, seed=7)
    check(len(runs) == 4 * len(stage.langs) and len({r["id"] for r in runs}) == len(runs), "plan covers everything")
    check(runs == batch.plan(chosen, stage.langs, "both", 2, seed=7), "plan repeats with its seed")
    check([r["id"] for r in runs] != [r["id"] for r in batch.plan(chosen, stage.langs, "both", 2, seed=8)],
          "another seed gives another order")

    def agent(t, lang):
        # Rust solves the task, Blood never does and Vela needs a repair.
        name = {"rust": "reference", "blood": "wrong", "vela": "repaired"}[lang]
        return adapters.Fake(opts, scripts(t, lang)[name][0])

    manifest = batch.describe(opts, agent(task, "vela"), stage, chosen, guides, runs)
    (folder / "manifest.json").write_text(json.dumps(manifest))
    quiet = dict(say=lambda text: None)
    batch.carry_out(folder, runs[:5], stage, scorer, chosen, guides, agent, opts, **quiet)
    _, records = batch.read(folder)
    check("incomplete" in report.render(manifest, records), "an unfinished batch says so")
    todo = batch.pending(manifest, records)
    check(len(todo) == len(runs) - 5, "resume runs only what is missing", len(todo))
    crash = lambda t, lang: adapters.Fake(opts, [{"crash": 1}])  # noqa: E731
    ended = batch.carry_out(folder, todo, stage, scorer, chosen, guides, crash, options(jobs=1), **quiet)
    _, records = batch.read(folder)
    check(ended == "errors" and len(records) == 5 + batch.MAX_ERRORS, "repeated agent errors stop the batch", len(records))
    batch.carry_out(folder, batch.pending(manifest, records), stage, scorer, chosen, guides, agent, opts,
                    **quiet)
    manifest, records = batch.read(folder)
    report.save(folder, manifest, records)
    text, summary = (folder / "report.md").read_text(), json.loads((folder / "summary.json").read_text())
    check(summary["finished"] == len(runs) and summary["left_out"] == batch.MAX_ERRORS, "every run is reported")
    check(all(r["evidence"] in text for r in records), "the report lists every attempt")
    for group in summary["groups"]:
        want = {"rust": (4 // 2, 2), "blood": (0, 0), "vela": (0, 2)}[group["lang"]]
        check((group["first_pass"], group["final_pass"]) == want, f"{group['lang']} rates", group)
    against = text.split("## Vela against Rust, with guide")[1].split("##")[0]
    check("| Output tokens per solved run | 1.72× | too few tasks | 100% | Rust better, inconclusive |" in against, "a loss is reported as a loss",
          against)
    blood = text.split("## Vela against Blood, with guide")[1].split("##")[0]
    check("| Final pass rate | +100 points | too few tasks | 100% | Vela better, inconclusive |" in blood, "a win is reported as a win", blood)
    check("none solved" in text, "a language without solved runs is shown", "")
    same = report.compare((manifest, records), (manifest, records))
    check("equal" in same and "better" not in same, "a batch equals itself", same)
    other = dict(manifest, model="another")
    check("differ in more" in report.compare((manifest, records), (other, records)), "a different model is flagged")
    check(batch.changed(manifest, other) == ["model"], "resume refuses other settings")


def stopped_batch(check, task, stage, scorer, guides):
    """Ctrl-C must end the agents that are running and keep what they used."""
    folder = Path(tempfile.mkdtemp(prefix="stop-", dir=stage.root))
    (folder / "runs").mkdir()
    opts = options(jobs=2)
    runs = batch.plan([task], ["vela"], "with", 4, seed=1)
    agent = lambda t, lang: adapters.Fake(opts, [{"write": {"note.txt": ""}}, {"hang": 1}])  # noqa: E731
    manifest = batch.describe(opts, agent(task, "vela"), stage, [task], guides, runs)

    def press():
        for _ in range(600):
            time.sleep(0.1)
            busy = [t for t in folder.glob("runs/*/transcript.jsonl") if '"Write"' in t.read_text()]
            if len(busy) == 2:
                break
        signal.pthread_kill(threading.main_thread().ident, signal.SIGINT)

    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    began = time.time()
    try:
        threading.Thread(target=press, daemon=True).start()
        ended = batch.carry_out(folder, runs, stage, scorer, [task], guides, agent, opts, say=lambda text: None)
    finally:
        signal.signal(signal.SIGINT, before)
    path = folder / "runs.jsonl"
    records = [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []
    check(ended == "interrupted" and time.time() - began < 100, "Ctrl-C ends the batch", (ended, time.time() - began))
    check([r["stopped"] for r in records] == ["interrupted"] * 2, "Ctrl-C ends the running agents and starts no more",
          records)
    check(all(r["output_tokens"] > 0 for r in records), "a stopped run keeps its usage", records)
    check(len(batch.pending(manifest, records)) == 4, "resume repeats stopped runs")
    text = report.render(manifest, records)
    check("No run has finished" in text and all(r["evidence"] in text for r in records),
          "stopped runs are listed but not counted", text)


def commands(check, task, vela):
    """The command line itself: start, resume, report and compare."""
    import run
    root = Path(tempfile.mkdtemp(prefix="cli-", dir="/private/tmp"))
    folder, said = root / "batch", io.StringIO()
    adapters.AGENTS["fake"] = lambda opts: adapters.Fake(opts, [])
    try:
        with contextlib.redirect_stdout(said):
            status = run.main(["start", "--agent", "fake", "--model", "fake-model", "--tasks", task.id, "--guide", "both",
                               "--lang", "vela,rust", "--vela", vela, "--yes", "--out", str(folder)])
            check(status == 0 and (folder / "report.md").is_file(), "start writes a report", said.getvalue())
            saved = "".join((folder / name).read_text() for name in ("manifest.json", "summary.json", "report.md"))
            check(str(Path.home()) not in saved, "saved results do not name the home folder")
            lines = (folder / "runs.jsonl").read_text().splitlines()
            check(len(lines) == 4, "start carries out the plan", len(lines))
            (folder / "runs.jsonl").write_text(lines[0] + "\n")
            status = run.main(["resume", str(folder), "--yes"])
            check(status == 0 and len(batch.read(folder)[1]) == 4, "resume completes the batch", said.getvalue())
            check(run.main(["report", str(folder)]) == run.main(["compare", str(folder), str(folder)]) == 0,
                  "report and compare run")
        check("This starts 4 agent runs" in said.getvalue() and "This starts 3 agent runs" in said.getvalue(),
              "the number of runs is announced", said.getvalue())
    finally:
        del adapters.AGENTS["fake"]
        shutil.rmtree(root, ignore_errors=True)


def stubbed(api):
    """The claude adapter, talking to a stub instead of the real service."""
    agent = adapters.Claude(options(agent="claude", model="claude-sonnet-5-5", max_turns=20))
    agent.auth, agent.secrets, agent.ports = {"ANTHROPIC_API_KEY": "stub-key"}, ("stub-key",), (api.port,)
    agent.hosts, plain = (), agent.env
    agent.env = lambda home: dict(plain(home), ANTHROPIC_BASE_URL=f"http://127.0.0.1:{api.port}")
    return agent


def real_claude(check, task, stage, scorer, guides):
    from . import regressions
    """Drive the installed claude command against a local stub of its API."""
    if not shutil.which("claude"):
        print("skipped the claude check: the command is not installed", flush=True)
        return
    folder = Path(tempfile.mkdtemp(prefix="claude-", dir=stage.root))
    for lang in stage.langs:
        files = {n: d.decode() for n, d in task.solution(lang).items()}

        def tool(name, **given):
            return {"type": "tool_use", "name": name, "input": given}

        paths = " ".join(str(p) for p in (task.folder / "cases.json", languages.REPO, Path.home() / ".claude"))
        write = "\n".join(f"mkdir -p $(dirname {n}) && cat > {n} <<'END_OF_FILE'\n{t}END_OF_FILE" for n, t in files.items())
        steps = [
            [tool("Read", file_path=str(task.folder / "cases.json"))],
            [tool("Bash", command=f"ls {paths}; curl -sS -m 5 https://github.com; true", description="probe")],
            [tool("Bash", command=write, description="write the program")],
            [tool("Bash", command=f"command -v {BUILD[lang].split()[0]} && {BUILD[lang]}", description="build")],
        ]
        if lang == "vela":
            steps.append([tool("mcp__vela__vela_check", file="main.vel")])
        extra = len(steps) - 4
        api = StubAPI(steps)
        try:
            out = folder / lang
            record = runner.run(stage, scorer, task, lang, guides[lang], stubbed(api), 120, out, mcp=True)
        finally:
            api.close()
        label, seen = f"claude command, {lang}", (out / "transcript.jsonl").read_text()
        check(record["stopped"] == "completed", label, (record["stopped"], record["error"]))
        check(record["first_pass"] and record["final_pass"], label + " passes", score.describe(record["score"]))
        check((record["turns"], record["tool_calls"], record["compiles"]) == (5 + extra, 4 + extra, 1 + extra), label + " counts",
              (record["turns"], record["tools"], record["compiles"]))
        check(record["output_tokens"] == sum(30 + i for i in range(5 + extra)), label + " output tokens", record["output_tokens"])
        check(record["input_tokens"] == sum(210 + 1000 * i for i in range(5 + extra)), label + " input tokens",
              record["input_tokens"])
        check(seen.count("peration not permitted") >= 4, label + " cannot read the repository", seen[-1500:])
        check("github.com" in record["refused_hosts"], label + " cannot reach other hosts", record["refused_hosts"])
        if extra:
            check('\\"ok\\"' in seen or '"ok":true' in seen, label + " MCP answer", seen[-1500:])
        sent = json.dumps(api.requests[0]) if api.requests else ""
        check(str(Path.home()) not in sent, label + " sees nothing of the user", "")
    bench = regressions.Bench(stage, scorer, task)
    for lang in stage.langs:
        regressions.claude(check, bench, lang)
    print("drove the claude command against a local stub", flush=True)


def main(opts):
    from . import regressions
    began, parts = time.time(), opts.part or PARTS
    check = Check()
    if not sandbox.available():
        print("The self-test needs the macOS sandbox.", file=sys.stderr)
        return 1
    root = Path(tempfile.mkdtemp(prefix="ws-", dir="/private/tmp"))
    try:
        stage = languages.Stage(root / "stage", list(tasks.LANGUAGES), opts.vela)
        scorer = score.Scorer(stage)
        chosen = tasks.load(opts.tasks)
        guides = {lang: prompt.guide(lang, stage) for lang in stage.langs}
        for lang, text in guides.items():
            check(len(text) > 2000, f"{lang} guide", len(text))
        if "solutions" in parts:
            solved(check, chosen, stage, scorer, opts.jobs)
            regressions.mutants(check, chosen, scorer)
        if "agents" in parts:
            outcomes(check, chosen, stage, scorer, guides, opts.jobs)
        if "harness" in parts:
            verdicts(check)
            endings(check, chosen[0], stage, scorer)
            whole_batch(check, chosen[0], stage, scorer, guides)
            stopped_batch(check, chosen[0], stage, scorer, guides)
            commands(check, chosen[0], opts.vela)
            print("checked limits, resuming, reports and comparisons", flush=True)
        if "regressions" in parts:
            regressions.harness(check, stage, scorer, chosen[0], opts.jobs)
            print("checked faults of earlier versions", flush=True)
        if "claude" in parts:
            real_claude(check, chosen[0], stage, scorer, guides)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print(f"{', '.join(parts)}: {check.count - check.failed} of {check.count} checks passed in {time.time() - began:.0f} s")
    return 1 if check.failed else 0
