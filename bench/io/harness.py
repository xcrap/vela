"""Shared harness for file, search and compression comparisons on macOS.

Each bench/io/cases/AREA.py defines build(ctx) and cases(ctx). A case runs the
same work in every implementation. The harness checks each answer before and
after timing, rotates the order of implementations between rounds and holds
/tmp/vela-benchmark.lock exclusively while a clock is running. Reports keep
every raw sample. Times cover the whole process, including startup."""
import argparse
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCK = "/tmp/vela-benchmark.lock"


class Case:
    """commands maps an implementation to argv. expect is the exact stdout, or a
    function taking stdout bytes that raises or returns a comparable value.
    native lists implementations written in their own language. Everything else
    is reported as a tool or a library adapter."""
    def __init__(self, name, commands, expect, bytes=0, native=("vela", "rust", "blood"), env=None, status=0):
        self.name, self.commands, self.expect = name, commands, expect
        self.bytes, self.native, self.env, self.status = bytes, native, env, status


class Context:
    def __init__(self, work, scale):
        self.work, self.scale = Path(work).resolve(), scale
        self.data = self.work / "data"
        self.bin = self.work / "bin"
        self.data.mkdir(parents=True, exist_ok=True)
        self.bin.mkdir(exist_ok=True)
        self.env = dict(os.environ)
        self.env["PATH"] += os.pathsep + os.pathsep.join(
            (str(Path.home() / "Library/Developer/Blood/bin"), "/opt/homebrew/opt/lld@22/bin"))

    def run(self, *argv, **options):
        proc = subprocess.run([str(a) for a in argv], env=self.env, capture_output=True, **options)
        if proc.returncode:
            raise RuntimeError(f"{argv}\n{proc.stderr.decode(errors='replace')[-3000:]}")
        return proc.stdout

    def vela(self, source, name):
        self.run(ROOT / "vela", "build", source, "-o", self.bin / name, cwd=ROOT)
        return self.bin / name

    def rust(self, source, name, *flags):
        self.run("rustc", "--edition=2021", "-C", "opt-level=3", "-C", "target-cpu=native", "-C", "panic=abort",
                 *flags, source, "-o", self.bin / name)
        return self.bin / name

    def clang(self, source, name, *flags):
        self.run("/usr/bin/clang", "-O3", "-mcpu=native", source, *flags, "-o", self.bin / name)
        return self.bin / name


def sample(argv, env, out):
    with open(out, "wb") as sink:
        start = time.perf_counter_ns()
        pid = os.posix_spawn(argv[0], argv, env, file_actions=[(os.POSIX_SPAWN_DUP2, sink.fileno(), 1)])
        _, status, usage = os.wait4(pid, 0)
        wall = time.perf_counter_ns() - start
    return wall, round((usage.ru_utime + usage.ru_stime) * 1e9), usage.ru_maxrss, os.waitstatus_to_exitcode(status)


def answer(case, out):
    data = out.read_bytes()
    if callable(case.expect):
        return case.expect(data)
    if data != case.expect:
        raise ValueError("wrong output " + repr(data[:200]))
    return hashlib.sha256(data).hexdigest()


def measure(ctx, case, rounds):
    names = list(case.commands)
    argv = {n: [str(a) for a in case.commands[n]] for n in names}
    env = dict(ctx.env, **(case.env or {}))
    out = ctx.work / "stdout"
    found, samples = {}, {n: [] for n in names}
    for turn in range(rounds + 1):
        order = names[turn % len(names):] + names[:turn % len(names)]
        if (turn // len(names)) % 2:
            order.reverse()
        for name in order:
            wall, cpu, rss, status = sample(argv[name], env, out)
            if status != case.status:
                raise ValueError(f"{case.name} {name} exited with {status}")
            value = answer(case, out)
            if found.setdefault(name, value) != value:
                raise ValueError(f"{case.name} {name} changed its answer")
            if turn:  # The first pass warms the file cache and checks answers.
                samples[name].append({"wall_ns": wall, "cpu_ns": cpu, "max_rss": rss})
    return {"case": case.name, "bytes": case.bytes, "native": [n for n in names if n in case.native],
            "answers": {k: v if isinstance(v, (str, int, list, dict)) else repr(v) for k, v in found.items()},
            "commands": argv, "samples": samples}


def medians(row, key):
    return {n: statistics.median(s[key] for s in v) for n, v in row["samples"].items()}


def show(row):
    wall, cpu = medians(row, "wall_ns"), medians(row, "cpu_ns")
    print(row["case"])
    for name in sorted(wall, key=wall.get):
        rate = f"{row['bytes'] / wall[name]:7.2f} GB/s" if row["bytes"] else ""
        kind = "" if name in row["native"] else "  (tool or library)"
        print(f"  {name:22} wall {wall[name] / 1e6:9.2f} ms  cpu {cpu[name] / 1e6:9.2f} ms {rate}{kind}")


def load(area):
    spec = importlib.util.spec_from_file_location("io_" + area, HERE / "cases" / (area + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("areas", nargs="*")
    parser.add_argument("--work", default=ROOT / ".build/io-bench")
    parser.add_argument("--scale", choices=("small", "full"), default="full")
    parser.add_argument("--rounds", type=int, default=9)
    parser.add_argument("--only", help="run cases whose name contains this text")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--check", action="store_true", help="check answers once without timing or taking the lock")
    args = parser.parse_args()
    sys.path.insert(0, str(HERE))
    ctx = Context(args.work, args.scale)
    rows = []
    for area in args.areas or sorted(p.stem for p in (HERE / "cases").glob("[a-z]*.py")):
        module = load(area)
        module.build(ctx)
        picked = [c for c in module.cases(ctx) if not args.only or args.only in c.name]
        for case in picked:
            if args.check:
                measure(ctx, case, 0)
                print("ok", case.name)
                continue
            with open(LOCK, "a") as lock:  # Release between cases so other teams can run.
                fcntl.flock(lock, fcntl.LOCK_EX)
                load_before = os.getloadavg()[0]
                row = measure(ctx, case, args.rounds)
            row.update(area=area, load_before=load_before)
            rows.append(row)
            show(row)
    if args.json:
        commit = subprocess.check_output(["git", "-C", ROOT, "rev-parse", "HEAD"], text=True).strip()
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps({"commit": commit, "host": platform.platform(), "scale": args.scale,
                                         "rounds": args.rounds, "rows": rows}, indent=1) + "\n")


if __name__ == "__main__":
    main()
