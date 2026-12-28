#!/usr/bin/env python3
"""Check task solutions while writing a task. Needs no agent and no network.

  check.py [TASK...] [--lang vela,rust,blood]

For each language the reference must pass every case, the untouched starting
files must fail, and every wrong variant must build and fail. In a task with
existing code, the starting files must fail the same cases in every language,
so that no language starts closer to the goal.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import shutil
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from harness import languages, sandbox, score, tasks  # noqa: E402


def verdicts(task, lang, scorer):
    """Yield (label, ok, detail) for the solutions of one task and language."""
    result = scorer.score(task, lang, task.solution(lang))
    yield "reference passes", result["pass"], score.describe(result)
    result = scorer.score(task, lang, task.start(lang))
    yield "start fails", result["build"] and not result["pass"], score.describe(result)
    names = task.wrong_names(lang)
    yield "has a wrong variant", bool(names), f"{len(names)} found"
    for name in names:
        result = scorer.score(task, lang, task.solution(lang, name))
        yield f"wrong/{name} fails", result["build"] and not result["pass"], score.describe(result)


def collect(task, lang, scorer):
    try:
        return [(lang, *row) for row in verdicts(task, lang, scorer)]
    except tasks.TaskError as error:
        return [(lang, "solutions", False, str(error))]


def same_start(task, langs, scorer):
    """Existing code must be equally wrong everywhere."""
    failing = {lang: {f["case"] for f in scorer.score(task, lang, task.start(lang))["failures"]}
               for lang in langs}
    shared = set.intersection(*failing.values())
    odd = {lang: sorted(cases - shared) for lang, cases in failing.items() if cases - shared}
    return "same start", not odd, f"{len(shared)} shared failures, differences: {odd or 'none'}"


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    parser.add_argument("tasks", nargs="*")
    parser.add_argument("--lang", default=",".join(tasks.LANGUAGES))
    parser.add_argument("--vela", default=str(languages.REPO), help="Vela checkout to use")
    parser.add_argument("--jobs", type=int, default=4, help="builds to run at once")
    parser.add_argument("-v", "--verbose", action="store_true")
    options = parser.parse_args()
    root = tempfile.mkdtemp(prefix="ws-", dir="/private/tmp" if sys.platform == "darwin" else None)
    failed = 0
    try:
        langs = options.lang.split(",")
        stage = languages.Stage(root + "/stage", langs, options.vela, sandbox.available())
        scorer = score.Scorer(stage)
        chosen = tasks.load(options.tasks)
        with ThreadPoolExecutor(options.jobs) as pool:
            work = {(task.id, lang): pool.submit(collect, task, lang, scorer)
                    for task in chosen for lang in langs}
            for task in chosen:
                rows = [row for lang in langs for row in work[task.id, lang].result()]
                if task.kind != "new" and len(langs) > 1:
                    rows.append(("all", *same_start(task, langs, scorer)))
                for lang, label, ok, detail in rows:
                    failed += not ok
                    print(f"{'ok  ' if ok else 'FAIL'} {task.id:12} {lang:6} {label}", flush=True)
                    if options.verbose or not ok:
                        print("     " + detail.replace("\n", "\n     "), flush=True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    print("all checks passed" if not failed else f"{failed} checks failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
