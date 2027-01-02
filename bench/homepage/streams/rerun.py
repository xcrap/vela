"""Measure a newer Vela against the unchanged rivals of the first official runs.

usage: rerun.py build DIR FROM [FROM_TRANSFORMS] [--plan SET]
       rerun.py run DIR FOLDER [--minutes N]

build copies the rivals, the documents and the controls of the earlier build
FROM, refuses any that is not the program of the published reports, builds all
Vela programs from this checkout and compares the answers of every program with
Python. It times nothing. run measures each group of the plan twice and writes
the reports for its page to FOLDER. The plan is third.py or fourth.py, and run
takes the one that build has noted in DIR.

Both can be stopped and started again with the same command. build goes on
after its last finished step. run keeps every finished report. One that was
stopped moves to DIR and starts again from the beginning, and conditions.txt
keeps a trace of it. With --minutes, a group only starts if both of its runs
are expected to end in time, whatever the results so far. No results appear on
the screen. They go to DIR/run.log.

Neither starts in a checkout with changes or new files. run also refuses to
start while another program holds the benchmark lock.
"""
import argparse
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import time

import broken
import build
import controls
import filters
import fourth
import run
import short
import third

PUBLISHED = build.ROOT / "bench/results" / short.FIRST
PLANS = {"third": third, "fourth": fourth}
plan = third


def python(*args, **more):
    subprocess.run([sys.executable, "-B", *map(str, args)], cwd=build.ROOT, check=True, **more)


def revision():
    """Return the commit of this checkout. Refuse any change and any new file, except for the results of these runs."""
    found = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], cwd=build.ROOT, check=True, capture_output=True, text=True).stdout
    if changed := [line for line in found.splitlines() if not line.startswith("?? bench/results/")]:
        sys.exit("this checkout is not clean:\n" + "\n".join(changed[:10]))
    return subprocess.run(["git", "rev-parse", "HEAD"], cwd=build.ROOT, check=True, capture_output=True, text=True).stdout.strip()


def transforms(out):
    return out.with_name(out.name + "-transform")


def published():
    """Return {(group, program): hash} of every program in the first official runs."""
    wanted = {}
    for kind in ("controls", "small"):
        wanted.update({("stream", n): digest for n, digest in json.loads((PUBLISHED / f"{kind}-one.json").read_text())["binaries_sha256"].items()})
    for group, programs in json.loads((PUBLISHED / "broken.json").read_text())["binaries_sha256"].items():
        wanted.update({(group, n): digest for n, digest in programs.items()})
    return wanted


def programs(out):
    """Return {(group, program): path} of everything that is measured or checked."""
    found = {(group, n): Path(command[0]) for group, (_, table) in broken.programs(out, transforms(out)).items() for n, command in table.items()}
    for changes in controls.CONTROLS.values():
        for lang, change in changes.items():
            found["stream", controls.binary(lang, change)] = out / controls.binary(lang, change)
    return found


def rivals(out):
    """Refuse a rival that is not the program of the published reports."""
    wanted = published()
    found = {key: path for key, path in programs(out).items() if not key[1].startswith("vela")}
    for key, path in found.items():
        if build.digest(path) != wanted[key]:
            sys.exit(f"{path} is not the program of the first official runs")
    # The small Vela program of the published runs takes part in the group of single values.
    earlier = build.ROOT / "bench/results" / plan.PREVIOUS["values"] / "small-one.json"
    if build.digest(out / plan.BEFORE) != json.loads(earlier.read_text())["binaries_sha256"]["vela-small"]:
        sys.exit(f"the small Vela program is not the one of the {plan.THEN}")
    # Only the controls measure the rivals with Vela's hash code. Without that group, they keep the published code.
    if "controls" in plan.groups() and controls.assembly() != (out / "kernel.c").read_text():
        sys.exit("hash.s has changed, so the rivals with it need another build")
    return len(found)


def copy(out, source, source_transforms):
    for old, new in ((source, out), (source_transforms, transforms(out))):
        new.mkdir(parents=True, exist_ok=True)
        # Clones take no space, and nothing here writes to the originals.
        for path in old.iterdir():
            if path.is_file() and not path.name.startswith("vela"):
                subprocess.run(["cp", "-c", path, new / path.name], check=True)
    subprocess.run(["cp", "-c", source / "vela-small", out / plan.BEFORE], check=True)


def vela(out):
    build.build_vela(out)
    build.build_vela(out, build.HERE / "stream.vel", "vela-stream")
    for change in dict.fromkeys(changes["vela"] for changes in controls.CONTROLS.values() if "vela" in changes):
        controls.build_control(out, "vela", change)
    build.build_vela(out, build.HERE / "small.vel", "vela-small")
    filters.build_vela(out)
    python("bench/homepage/json/build.py", transforms(out), out, "--vela-only")
    python("bench/homepage/json/build.py", transforms(out), out, "--control")


def steps(out, source, source_transforms):
    """Return {name: work} in order."""
    here = build.HERE

    def long_documents():
        (out / "broken.json").unlink(missing_ok=True)
        python(here / "broken.py", out, transforms(out), "--json", out / "broken.json")

    def short_documents():
        (out / "malformed.json").unlink(missing_ok=True)
        python(here / "malformed.py", transforms(out), out)

    return {
        "copy the rivals and documents": lambda: copy(out, source, source_transforms),
        "compare the rivals with the published hashes": lambda: rivals(out),
        "build Vela": lambda: vela(out),
        "check the public files": lambda: python(here / "run.py", out),
        "check the number files": lambda: python(here / "run.py", out, "--numbers"),
        "check the small documents": lambda: python(here / "small.py", out),
        "check the single values": lambda: python(here / "small.py", out, "--values", "--also", f"{plan.BEFORE}={plan.BEFORE}"),
        "check the other documents": lambda: python(here / "run.py", out, "--extended"),
        "check the controls": lambda: python(here / "controls.py", out, "--no-build"),
        "check the filters": lambda: python(here / "filters.py", out),
        "check boundary cases": lambda: python(here / "test_streams.py", out),
        "check the transforms": lambda: python("bench/homepage/json/run.py", transforms(out), *control(out)),
        "check short malformed documents": short_documents,
        "check long malformed documents": long_documents,
        "compare the rivals once more": lambda: rivals(out)}


def control(out):
    """Let the Vela transform with a UTF-8 check in every round join the modes that read a document."""
    return "--also", f"{plan.CONTROL}={transforms(out) / 'vela-transform-utf8'}", "--also-for", "filter,minify"


def hashes(out):
    """Return the hash of everything that is timed or checked."""
    found = {**programs(out), ("stream", plan.BEFORE): out / plan.BEFORE, ("transform", plan.CONTROL): transforms(out) / "vela-transform-utf8"}
    return {"/".join(key): build.digest(path) for key, path in found.items()}


def prepare(out, source, source_transforms):
    out.mkdir(parents=True, exist_ok=True)
    state, now = out / "rerun.json", revision()
    title = next(n for n, module in PLANS.items() if module is plan)
    found = json.loads(state.read_text()) if state.exists() else {"revision": now, "plan": title, "done": []}
    # The builds of the third runs did not name their plan.
    if (found["revision"], found.get("plan", "third")) != (now, title):
        sys.exit(f"{out} belongs to {found['revision'][:8]} and the {found.get('plan', 'third')} runs. Use a fresh directory for {now[:8]} and the {title} runs")
    for name, work in steps(out, source, source_transforms).items():
        if name not in found["done"]:
            print("==", name, flush=True)
            work()
            found["done"].append(name)
            state.write_text(json.dumps(found, indent=1) + "\n")
    found["binaries_sha256"] = hashes(out)
    state.write_text(json.dumps(found, indent=1) + "\n")
    print(f"ready: {len(found['binaries_sha256'])} programs for {now[:8]}, and {rivals(out)} rivals as published")
    print("groups:", ", ".join(plan.groups()))


def command(kind, out, path):
    here, turns = build.HERE, ["--repeat", plan.TURNS[kind]]
    table = [here / "controls.py", out, "--no-build", "--table"]
    return {"small": [here / "small.py", out, *turns, "--json", path],
            "values": [here / "small.py", out, "--values", "--also", f"{plan.BEFORE}={plan.BEFORE}", *turns, "--json", path],
            "public": [*table, "--only", ",".join(run.DRIVERS), *turns, "--json", path],
            "numbers": [*table, "--numbers", *turns, "--json", path],
            "filter": [here / "filters.py", out, *turns, "--json", path],
            "transforms": ["bench/homepage/json/run.py", transforms(out), *control(out), "--turns", plan.TURNS[kind], "--json", path]}[kind]


def note(folder, when, name):
    """Add the time, the CPU time of fseventsd and the load to conditions.txt."""
    service = subprocess.run(["pgrep", "-x", "fseventsd"], check=True, capture_output=True, text=True).stdout.split()[0]
    used = subprocess.run(["ps", "-o", "time=", "-p", service], check=True, capture_output=True, text=True).stdout.strip()
    with (folder / "conditions.txt").open("a") as f:
        f.write(f"{when} {name} {run.now()} fseventsd {used} load {' '.join(f'{n:.2f}' for n in os.getloadavg())}\n")


def put_away(path):
    """Move the samples of a stopped run out of the way."""
    n = 1
    while (to := path.with_name(f"{path.stem}-stopped-{n}.json")).exists():
        n += 1
    path.rename(to)


def measure(out, folder, minutes):
    state = json.loads((out / "rerun.json").read_text())
    if state["revision"] != revision() or state.get("binaries_sha256") != hashes(out):
        sys.exit("these programs are not the ones that build has checked for this checkout")
    rivals(out)
    run.lock.refuse_taken()
    run.lock.refuse_held_back()
    folder.mkdir(parents=True, exist_ok=True)
    # Only the page of the transforms needs the short malformed documents.
    for name in ("broken.json", *(["malformed.json"] if "transforms" in plan.TURNS else [])):
        if not (folder / name).exists():
            shutil.copyfile(out / name, folder / name)
    began = time.monotonic()
    left = []
    for kind in plan.groups():
        todo = [n for n in ("one", "two") if not (folder / plan.name(kind, n)).exists()]
        if todo and (left or minutes and time.monotonic() - began + plan.EXPECTED[kind] * len(todo) > 60 * minutes):
            left.append(kind)
            continue
        for n in todo:
            part = out / f"measured-{kind}-{n}.json"
            if part.exists():
                put_away(part)
            start = time.monotonic()
            print(f"== {kind}, run {n}", flush=True)
            note(folder, "before", f"{kind}-{n}")
            with (out / "run.log").open("a") as log:
                python(*command(kind, out, part), stdout=log, stderr=log)
            note(folder, "after", f"{kind}-{n}")
            part.rename(folder / plan.name(kind, n))
            print(f"   {time.monotonic() - start:.0f} s", flush=True)
    print(f"all done after {(time.monotonic() - began) / 60:.1f} minutes" if not left else
          f"no time for {', '.join(left)}. The same command measures what is left", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="what", required=True)
    one = sub.add_parser("build")
    one.add_argument("out", type=Path)
    one.add_argument("source", type=Path)
    one.add_argument("transforms", type=Path, nargs="?")
    one.add_argument("--plan", choices=PLANS, default="third")
    two = sub.add_parser("run")
    two.add_argument("out", type=Path)
    two.add_argument("folder", type=Path)
    two.add_argument("--minutes", type=float)
    args = ap.parse_args()
    if not build.APPLE:
        ap.error("the reports come from Apple Silicon")
    # Leave through the normal way, which also ends the program that is running.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("stopped"))
    plan = PLANS[args.plan if args.what == "build" else json.loads((args.out / "rerun.json").read_text()).get("plan", "third")]
    if args.what == "build":
        prepare(args.out.resolve(), args.source.resolve(), (args.transforms or transforms(args.source)).resolve())
    else:
        measure(args.out.resolve(), args.folder.resolve(), args.minutes)
