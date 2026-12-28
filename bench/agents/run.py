#!/usr/bin/env python3
"""Measure how well a coding agent works in Vela, Rust and Blood.

  run.py start --model NAME [options]   run an agent on the tasks and score it
  run.py start ... --dry-run            only show the plan and the number of runs
  run.py resume DIR                     continue a batch, and repeat runs that ended with a service error
  run.py report DIR                     write summary.json and report.md again
  run.py compare DIR DIR                compare two batches, for example two Vela versions
  run.py selftest                       check every task and the whole path without a model

Real agents spend the usage of your account. `start` asks before it launches
them unless you pass --yes.
"""
import argparse
import json
from pathlib import Path
import shutil
import signal
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import adapters, batch, languages, prompt, report, sandbox, score, selftest, tasks  # noqa: E402

TEMP = "/private/tmp" if sys.platform == "darwin" else None


def listed(allowed):
    def parse(text):
        names = [n for n in text.split(",") if n]
        for n in names:
            if n not in allowed:
                raise argparse.ArgumentTypeError(f"{n} is not one of {', '.join(allowed)}")
        return names
    return parse


def pairs(text):
    lang, _, path = text.partition("=")
    if lang not in tasks.LANGUAGES or not Path(path).is_file():
        raise argparse.ArgumentTypeError("use LANGUAGE=FILE with an existing file")
    return lang, str(Path(path).resolve())


def parser():
    top = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = top.add_subparsers(dest="verb", required=True)
    s = sub.add_parser("start", help="run an agent")
    s.add_argument("--agent", choices=sorted(adapters.AGENTS), default="claude")
    s.add_argument("--agent-command", help="path of the agent's command, if it is not on the PATH")
    s.add_argument("--model", help="exact model name to request")
    s.add_argument("--effort", choices=("low", "medium", "high", "xhigh", "max"))
    s.add_argument("--tasks", type=lambda t: t.split(","), help="comma-separated task names (default all)")
    s.add_argument("--lang", type=listed(tasks.LANGUAGES), default=list(tasks.LANGUAGES))
    s.add_argument("--guide", choices=sorted(batch.GUIDES), default="with",
                   help="put a language guide in the workspace (default with)")
    s.add_argument("--guide-file", type=pairs, action="append", default=[], metavar="LANG=FILE",
                   help="use this guide instead of the standard one")
    s.add_argument("--vela", default=str(languages.REPO), help="Vela checkout to test (default this one)")
    s.add_argument("--vela-mcp", action="store_true", help="offer Vela's MCP server to agents that write Vela")
    s.add_argument("--repeats", type=int, default=1)
    s.add_argument("--seed", type=int, default=1, help="seed for the random order")
    s.add_argument("--jobs", type=int, default=1, help="agents to run at once (affects elapsed time)")
    s.add_argument("--max-turns", type=int, default=60)
    s.add_argument("--timeout", type=int, default=1800, help="seconds per run")
    s.add_argument("--max-budget-usd", type=float, help="limit per run, as estimated by the agent")
    s.add_argument("--label", help="a name for this batch in reports")
    s.add_argument("--out", help="result folder (default .build/agents/TIME)")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--yes", action="store_true", help="do not ask before launching agents")
    r = sub.add_parser("resume", help="continue a batch")
    r.add_argument("folder", type=Path)
    r.add_argument("--yes", action="store_true")
    for name in ("report", "compare"):
        p = sub.add_parser(name)
        p.add_argument("folder", type=Path)
        if name == "compare":
            p.add_argument("other", type=Path)
    t = sub.add_parser("selftest", help="check everything without a model")
    t.add_argument("--tasks", type=lambda t: t.split(","))
    t.add_argument("--jobs", type=int, default=4)
    t.add_argument("--vela", default=str(languages.REPO))
    t.add_argument("--part", type=listed(selftest.PARTS),
                   help="run only some parts: " + ", ".join(selftest.PARTS))
    return top


def confirm(count, options):
    print(f"This starts {count} agent runs with {options.agent} and {options.model}, "
          "using your account.", flush=True)
    if options.yes:
        return True
    if not sys.stdin.isatty():
        print("Pass --yes to start them without a question.")
        return False
    return input("Start? [y/N] ").strip().lower() in ("y", "yes")


def movable(value, old, new):
    """Swap the start of every path. Saved results do not name the home folder."""
    if isinstance(value, dict):
        return {k: movable(v, old, new) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [movable(v, old, new) for v in value]
    if isinstance(value, str) and (value == old or value.startswith(old + "/")):
        return new + value[len(old):]
    return value


def execute(options, folder, manifest):
    """Run what is pending in a new or an existing batch."""
    if not sandbox.available():
        sys.exit("Agents need the macOS sandbox, which hides the tests and solutions from them.")
    adapter = adapters.AGENTS[options.agent](options)
    adapter.ready()
    chosen = tasks.load(options.tasks)
    root = Path(tempfile.mkdtemp(prefix="ws-", dir=TEMP))
    try:
        stage = languages.Stage(root / "stage", options.lang, options.vela)
        override = dict(options.guide_file)
        guides = {} if options.guide == "without" else {
            lang: prompt.guide(lang, stage, override.get(lang)) for lang in options.lang}
        runs = manifest["runs"] if manifest else batch.plan(
            chosen, options.lang, options.guide, options.repeats, options.seed)
        current = batch.describe(options, adapter, stage, chosen, guides, runs)
        if manifest:
            different = batch.changed(manifest, current)
            if different:
                sys.exit(f"This batch cannot continue, because these changed: {', '.join(different)}.")
        else:
            current["options"] = movable({k: v for k, v in vars(options).items() if k not in ("yes", "dry_run", "verb")},
                                         str(Path.home()), "~")
            manifest = current
        _, records = batch.read(folder) if (folder / "manifest.json").exists() else (None, [])
        todo = batch.pending(manifest, records)
        if not todo:
            print("Nothing left to run.")
        elif not confirm(len(todo), options):
            return 1
        folder.mkdir(parents=True, exist_ok=True)
        if not (folder / "manifest.json").exists():
            (folder / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")
        (folder / "runs").mkdir(exist_ok=True)
        ended = batch.carry_out(folder, todo, stage, score.Scorer(stage), chosen, guides,
                                lambda task, lang: adapter, options)
        if ended == "errors":
            print(f"Stopped after {batch.MAX_ERRORS} errors in a row. Fix the cause, then continue with:\n"
                  f"  python3 bench/agents/run.py resume {folder}")
        elif ended:
            print(f"Stopped the running agents. Continue with:\n  python3 bench/agents/run.py resume {folder}")
    finally:
        shutil.rmtree(root, ignore_errors=True)
    report.save(folder, *batch.read(folder))
    print(f"Report: {folder / 'report.md'}")
    return 1 if ended else 0


def start(options):
    chosen = tasks.load(options.tasks)
    runs = batch.plan(chosen, options.lang, options.guide, options.repeats, options.seed)
    if options.dry_run:
        print("\n".join(r["id"] for r in runs))
        factors = ((len(chosen), "task"), (len(options.lang), "language"),
                   (len(batch.GUIDES[options.guide]), "guide setting"), (options.repeats, "repeat"))
        print(f"{len(runs)} agent runs: " + " × ".join(f"{n} {word}{'s' * (n != 1)}" for n, word in factors))
        return 0
    folder = Path(options.out) if options.out else languages.REPO / ".build/agents" / time.strftime("%Y%m%d-%H%M%S")
    if folder.exists() and any(folder.iterdir()):
        sys.exit(f"{folder} is not empty. Choose another folder, or use resume.")
    return execute(options, folder.resolve(), None)


def resume(options):
    manifest, _ = batch.read(options.folder)
    saved = argparse.Namespace(**movable(manifest["options"], "~", str(Path.home())), yes=options.yes)
    return execute(saved, options.folder.resolve(), manifest)


def main(arguments=None):
    options = parser().parse_args(arguments)
    try:
        if options.verb == "start":
            return start(options)
        if options.verb == "resume":
            return resume(options)
        if options.verb == "report":
            report.save(options.folder, *batch.read(options.folder))
            print((options.folder / "report.md").read_text())
            return 0
        if options.verb == "compare":
            print(report.compare(batch.read(options.folder), batch.read(options.other)))
            return 0
        return selftest.main(options)
    except (adapters.AdapterError, languages.ToolchainError, tasks.TaskError) as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    # A closed terminal or a kill must also end the agents, as Ctrl-C does.
    for name in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, signal.default_int_handler)
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit("Stopped.")
