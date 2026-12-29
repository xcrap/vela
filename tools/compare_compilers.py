"""Compare two Vela compilers byte for byte on repository programs and parser cases.

    python3 -B tools/compare_compilers.py BEFORE AFTER [--only TEXT] [--part 1/2] [--jobs N] [--keep DIR]

Both executables check, map and assemble every .vel file in this checkout, then
each malformed or accepted program from the parser and error tests and a few
projects with imports. Valid programs also compare the advice of explain, others
the edits of fix. Exit status, standard output and standard error must agree.
This takes about a minute on 14 cores. Use --part to split it on a busy machine.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from itertools import chain
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages/vela/bootstrap"))

import atom_cases
import buffercheck_cases
import callbackcheck_cases
import callcheck_cases
import expressions
import flow_cases
import layout_cases
import namecheck_cases
import number_cases
import ownership_cases
import project_cases
import recovery_cases
import text_cases
import typecheck_cases
import walk_cases

MODES = {"check": ["--json"], "map": ["--json"], "asm": [], "explain": ["--json"], "fix": []}
SKIP = {"target", "node_modules", "__pycache__", "demos"}
LIMIT = 120
# Most of the time goes to starting well over a hundred thousand processes.
JOBS = max(2, (os.cpu_count() or 2) * 3 // 4)


def programs(root=ROOT):
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d not in SKIP)
        for name in sorted(names):
            path = Path(folder) / name
            if name.endswith(".vel") and not path.is_symlink() and path.is_file():
                yield str(path.relative_to(root))


def rules():
    """The programs that check.py uses to test one compiler rule at a time."""
    for module in (atom_cases, typecheck_cases):
        yield from module.CASES.values()
    for module in (buffercheck_cases, flow_cases):
        yield from (module.GOOD, *module.BAD.values())
    yield from (callbackcheck_cases.PREFIX + body for body in callbackcheck_cases.CASES.values())
    yield from map(callcheck_cases.source, callcheck_cases.CASES)
    yield from (source for source, _ in layout_cases.errors())
    yield from (source for _, source, _ in walk_cases.programs())
    yield from (f"fn main() {{ print({expr}) }}" for expr, _ in number_cases.errors())
    for programs in (layout_cases.records(), number_cases.programs(), text_cases.programs()):
        yield "\n".join(programs)
    yield ownership_cases.PROGRAM
    yield from recovery_cases.sources()


def cases():
    """Label and files of every synthetic project. The entry is always main.vel."""
    seen = set()
    for index, source in enumerate(chain(rules(), expressions.cases())):
        if source not in seen:
            seen.add(source)
            yield f"case {index}", {"main.vel": source}
    for name, files in project_cases.projects():
        yield f"project {name}", files
    for name, files in namecheck_cases.projects():
        yield f"names {name}", files


def run(driver, mode, source):
    # The worker has already changed directory. Inheriting descriptors lets
    # Python use posix_spawn, which halves the cost of these short processes.
    try:
        done = subprocess.run([driver, mode, source, *MODES[mode]], stdin=subprocess.DEVNULL,
                              capture_output=True, close_fds=False, timeout=LIMIT)
    except subprocess.TimeoutExpired:
        return -signal.SIGKILL, b"", b"stopped after %d seconds" % LIMIT
    return done.returncode, done.stdout, done.stderr


def first_difference(before, after):
    for name, a, b in zip(("exit status", "standard output", "standard error"), before, after):
        if a == b:
            continue
        if name == "exit status":
            return f"{name} {a} and {b}, {before[1:]!r:.300} and {after[1:]!r:.300}"
        a, b = a.split(b"\n"), b.split(b"\n")
        line = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
        x, y = (rows[line] if line < len(rows) else b"end of output" for rows in (a, b))
        return f"{name} line {line + 1}: {x!r:.300} and {y!r:.300}"
    return None


def compare(drivers, label, source, strict, keep):
    """Return whether the program is valid, and a description of any problem."""
    accepted = True
    for mode in MODES:
        if mode == ("fix" if accepted else "explain"):
            continue
        before, after = (run(driver, mode, source) for driver in drivers)
        problem = first_difference(before, after)
        # A signal or a Rust panic is a bug even if both compilers share it.
        if not problem and (before[0] < 0 or before[0] > 1):
            problem = f"both exited with {before[0]}: {before[2]!r:.300}"
        if mode == "check":
            accepted = before[0] == 0
        elif mode != "fix" and not problem and strict and accepted != (before[0] == 0):
            problem = f"check and {mode} disagree on whether it is valid"
        if problem:
            if keep:
                name = "".join(ch if ch.isalnum() else "-" for ch in f"{label}-{mode}")
                for side, result in (("before", before), ("after", after)):
                    (keep / f"{name}.{side}").write_bytes(b"%d\n%b\n%b" % result)
            return accepted, f"{mode} {label}: {problem}"
    return accepted, None


def work(job):
    drivers, batch, keep = job
    results = []
    for label, files in batch:
        if files is None:
            os.chdir(ROOT)
            results.append(compare(drivers, label, label, True, keep))
            continue
        with tempfile.TemporaryDirectory() as folder:
            for name, text in files.items():
                path = Path(folder) / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(text if isinstance(text, bytes) else text.encode())
            os.chdir(folder)
            accepted, problem = compare(drivers, label, "main.vel", False, keep)
            os.chdir(ROOT)
            if problem:
                problem += f"\n    {files!r:.400}"
            results.append((accepted, problem))
    return results


def check(before, after, items, jobs=None, keep=None):
    """Compare (label, files) pairs. files is None for a path in this checkout."""
    drivers = [str(Path(driver).resolve()) for driver in (before, after)]
    items = list(items)
    # Imports make some repository programs far slower than the rest, so
    # start with them one at a time and hand out the short cases in bulk.
    paths = [[item] for item in items if item[1] is None]
    short = [item for item in items if item[1] is not None]
    batches = paths + [short[i:i + 64] for i in range(0, len(short), 64)]
    valid = rejected = 0
    problems = []
    with ProcessPoolExecutor(jobs or JOBS) as pool:
        for results in pool.map(work, [(drivers, batch, keep) for batch in batches]):
            for accepted, problem in results:
                if problem:
                    problems.append(problem)
                elif accepted:
                    valid += 1
                else:
                    rejected += 1
    return valid, rejected, problems


def part(text):
    index, _, count = text.partition("/")
    if not (index.isdigit() and count.isdigit() and 0 < int(index) <= int(count)):
        raise argparse.ArgumentTypeError("expected a part such as 1/2")
    return slice(int(index) - 1, None, int(count))


def main():
    parser = argparse.ArgumentParser(description=__doc__.partition("\n")[0])
    parser.add_argument("before", type=Path)
    parser.add_argument("after", type=Path)
    parser.add_argument("--only", default="", help="compare paths, case labels or sources containing this text")
    parser.add_argument("--part", type=part, default="1/1", help="compare every Nth program, such as 1/2 and 2/2")
    parser.add_argument("--jobs", type=int, default=JOBS,
                        help="worker processes (default %(default)s)")
    parser.add_argument("--keep", type=Path, help="write both outputs of each difference to this directory")
    options = parser.parse_args()
    if options.keep:
        options.keep = options.keep.resolve()
        options.keep.mkdir(parents=True, exist_ok=True)
    failed = compared = 0
    for title, items in (("repository programs", [(path, None) for path in programs()]),
                         ("parser cases", list(cases()))):
        items = [(label, files) for label, files in items
                 if options.only in label or files and any(options.only in str(text) for text in files.values())]
        items = items[options.part]
        if not items:
            continue
        started = time.monotonic()
        valid, rejected, problems = check(options.before, options.after, items, options.jobs, options.keep)
        for problem in problems[:20]:
            print(problem, file=sys.stderr)
        if len(problems) > 20:
            print(f"and {len(problems) - 20} more", file=sys.stderr)
        print(f"{title}: {valid} valid and {rejected} rejected programs match, {len(problems)} differ "
              f"({time.monotonic() - started:.0f} s)", flush=True)
        failed += len(problems)
        compared += valid + rejected
        # Losing one side entirely means that the cases no longer do their job.
        if not options.only and options.part.step == 1 and not (valid and rejected or problems):
            raise SystemExit(f"{title} must include valid and rejected programs")
    if not failed and not compared:
        raise SystemExit("nothing to compare")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
