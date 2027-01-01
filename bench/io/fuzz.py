"""Differential fuzzing for the I/O modules. About a minute by default.

  fuzz.py                     hostile kernel arguments, then every module driver
  fuzz.py --hooks [WORD]      only hooked functions, kernel build against plain build
  fuzz.py scan flate          only these drivers
  fuzz.py --root DIR          test another checkout, for instance a teammate's
  fuzz.py --seed N            replay a whole run
  fuzz.py --replay SYMBOL DIR run one failing call again in both builds

Every run prints its seed. A failure prints the command that repeats it and is
kept in .build/io-fuzz, where report.json says whether the last run finished.
Without a closing "ok" or count of failures, a run was stopped. A kernel that uses far more processor time than its
Vela body fails like one with a wrong answer. Hooked functions that cannot be called
here, or whose kernel declined every call, are listed as uncovered and make the
run fail, so a kernel never goes untested by accident. recorded.py supplies
real arguments for the kernels that need tables. Drivers live in
fuzz_drivers.py and start as soon as the functions they need exist."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import random
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hostile  # noqa: E402
import recorded  # noqa: E402
from harness import ROOT, quiet, write  # noqa: E402

WORKERS = 6
# Processor seconds for a list of calls, and for one call on its own. Vela
# bodies need milliseconds, and a busy machine does not use this time up.
OWN = "own table: "
PATIENCE = (6, 3)


def fixtures(folder):
    """Something behind each one-letter path: a file, a large file, a folder and a link."""
    (folder / "a").write_bytes(b"one\ntwo\n\nlast")
    (folder / "b").write_bytes(bytes(range(256)) * 5000)
    (folder / "c").mkdir()
    (folder / "c" / "inner").write_bytes(b"x")
    (folder / "d").symlink_to("b")


class Gate:
    """Every build and every tested program runs inside this. It admits WORKERS
    at once and fewer while the machine is busy, checked before each start."""
    def __init__(self):
        self.changed, self.running = threading.Condition(), 0

    def allowed(self):
        load = os.getloadavg()[0]
        return WORKERS if load < 16 else 4 if load < 36 else 2

    def __enter__(self):
        with self.changed:
            while self.running >= self.allowed():
                self.changed.wait(1)
            self.running += 1

    def __exit__(self, *_):
        with self.changed:
            self.running -= 1
            self.changed.notify()


GATE = Gate()


def run(argv, cwd, seconds=10, **options):
    """(status, stdout, stderr), or None when the program did not finish."""
    try:
        with GATE:  # The time limit starts after the wait.
            proc = subprocess.run([str(a) for a in argv], cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True,
                                  timeout=seconds, **options)
        return proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired:
        return None


def limited(argv, cwd, seconds, blocks="unlimited", **options):
    """Like run, with a limit on processor time and on the size of files. File 8
    is the current folder and 9 the file named by the program's argument, so that
    a function taking an open file gets one for some small numbers."""
    script = f'ulimit -t {seconds}; ulimit -f {blocks}; exec "$@" 8<. 9<"$2"'
    got = run(["/bin/sh", "-c", script, "sh", *argv], cwd, 60 + 30 * seconds, **options)
    return None if got and got[0] == -signal.SIGXCPU else got


def build(root, source, target):
    with GATE:
        proc = subprocess.run([str(Path(root) / "vela"), "build", str(source), "-o", str(target)], cwd=root,
                              capture_output=True, text=True)
    if proc.returncode:
        raise RuntimeError((proc.stderr + proc.stdout)[-1500:])


class Hooks:
    """Kernel build against plain build over arguments from hostile.py."""
    def __init__(self, root, work, words):
        self.root, self.work = Path(root), work
        self.library = hostile.Library(root)
        self.plans, self.uncovered = {}, []
        for file, symbol in hostile.hooks(root):
            if symbol in self.library.functions and hostile.stub(root, symbol):
                print(f"  {symbol} has no kernel yet, {file} only leads back to its Vela body")
                continue
            if words and not any(w in symbol for w in words):
                continue
            try:
                plan = hostile.Plan(self.library, symbol)
                self.write(plan)
                self.plans[symbol] = plan
            except hostile.Uncovered as reason:
                self.uncovered.append((file, symbol, str(reason)))

    def write(self, plan):
        (self.work / (plan.symbol + ".vel")).write_text(plan.source())

    def build(self):
        self.plain = hostile.copy(self.root, self.work / "plain", False)
        self.marked = hostile.copy(self.root, self.work / "marked", True)
        hostile.mark(self.marked, self.library, self.plans)
        refused = self.work / "refused.vel"
        for what, text in hostile.REFUSED.items():
            refused.write_text(text)
            proc = subprocess.run([str(self.root / "vela"), "check", str(refused)], cwd=self.root, capture_output=True)
            if not proc.returncode:
                raise RuntimeError(f"the checker now accepts {what}, so every kernel that writes must handle it")

        def one(job):
            symbol, root, kind = job
            build(root, self.work / (symbol + ".vel"), self.work / f"{symbol}.{kind}")
        jobs = [(s, r, k) for s in self.plans for r, k in ((self.marked, "kernel"), (self.plain, "plain"))]
        with ThreadPoolExecutor(WORKERS) as pool:
            for job, done in [(j, pool.submit(one, j)) for j in jobs]:
                try:
                    done.result()
                except RuntimeError as error:
                    if job[0] in self.plans:
                        del self.plans[job[0]]
                        self.uncovered.append(("", job[0], f"its {job[2]} test program does not build. {error}"))
        self.record()

    def record(self):
        """Collect real arguments for the plans whose module has a workload."""
        calls = {f[2] for f in self.library.functions.values()}
        loads = [w for w in recorded.workloads() if set(w[1]) <= calls and any(p.module == w[0] for p in self.plans.values())]
        if not loads:
            return
        root, programs = hostile.copy(self.root, self.work / "recording", False), {}
        recorded.instrument(root, self.library, self.plans)
        for load in loads:
            if load[2] not in programs:
                programs[load[2]] = self.work / f"recording{len(programs)}"
                programs[load[2]].with_suffix(".vel").write_text(load[2])
                build(root, programs[load[2]].with_suffix(".vel"), programs[load[2]])

        def one(job):
            number, symbol, (_, _, program, data, extra) = job
            with tempfile.TemporaryDirectory(dir=self.work) as folder:
                Path(folder, "input").write_bytes(data)
                with open(Path(folder, "out"), "wb") as out, GATE:
                    subprocess.run(["/bin/sh", "-c", f'ulimit -t 60; ulimit -f {recorded.OUTPUT // 1024}; exec "$@"', "sh",
                                    programs[program], "input", extra, symbol], cwd=folder, stdin=subprocess.DEVNULL, stdout=out,
                                   stderr=subprocess.DEVNULL)
                return recorded.parse(Path(folder, "out").read_bytes(), self.plans, random.Random(number))
        with ThreadPoolExecutor(WORKERS) as pool:
            jobs = [(n, s, w) for n, w in enumerate(loads) for s, p in self.plans.items()
                    if p.module == w[0] and recorded.recordable(p)]
            for found in pool.map(one, jobs):
                for symbol, records in found.items():
                    self.plans[symbol].recorded += records

    def both(self, symbol, calls):
        """Run one list of calls in each build, as (status, output per call, stderr,
        whether the kernel answered each call). The first build marks the others."""
        mark = re.compile(rb"declined (\S+)\n")
        found = []
        for kind in ("kernel", "plain"):
            with tempfile.TemporaryDirectory(dir=self.work) as folder:
                jobs = Path(folder, "jobs")
                jobs.write_text("".join(" ".join(c) + "\n" for c in calls))
                for call in calls:
                    for name, data in getattr(call, "files", {}).items():
                        Path(folder, f"recorded{name}").write_bytes(data)
                if "string" in self.plans[symbol].kinds:
                    fixtures(Path(folder))
                got = limited([self.work / f"{symbol}.{kind}", jobs.name], folder, PATIENCE[len(calls) == 1])
                parts = got and got[1].split(b"call ")[1:]
                found.append(got and (got[0], [mark.sub(b"", p) for p in parts], got[2],
                                      [symbol.encode() not in mark.findall(p.split(b"finishing\n")[0]) for p in parts]))
        return found

    def survive(self, symbol, calls):
        """For kernels whose answers have no reference. Only a crash is wrong."""
        for call in calls:
            got = self.both(symbol, [call])[0]
            if got is None or got[0] < 0:
                yield call, "the kernel build " + (f"used over {PATIENCE[1]} s of processor time" if got is None else f"crashed, status {got[0]}"), True
            else:
                yield call, "trap" if got[0] else None, got[3][0] and not got[0]

    def compare(self, symbol, calls):
        """Yield (arguments, outcome, answered by the kernel) for every call. An
        answer that differs after damage to a table the kernel has its own copy of
        is marked, so that the report counts it apart from the failures."""
        copies = hostile.special(hostile.COPIES, symbol)
        for call, what, native in self.outcomes(symbol, calls):
            if copies and what and what.startswith("kernel ") and not getattr(call, "strict", False):
                what = OWN + what
            yield call, what, native

    def outcomes(self, symbol, calls):
        """A trap ends the process, so both builds resume after the call that trapped."""
        if hostile.special(hostile.BY_DESIGN, symbol):
            yield from self.survive(symbol, calls)
            return
        while calls:
            kernel, plain = self.both(symbol, calls)
            if kernel is None or plain is None:
                if len(calls) > 1:  # Find the slow call on its own.
                    for call in calls:
                        yield from self.outcomes(symbol, [call])
                elif plain is None:
                    yield calls[0], "slow", False
                else:
                    yield calls[0], f"the kernel build used over {PATIENCE[1]} s of processor time and its Vela body did not", True
                return
            reached = max(1, min(len(kernel[1]), len(plain[1])))
            native = kernel[3] + [False]
            for i, (call, a, b) in enumerate(zip(calls, kernel[1][:reached - 1], plain[1])):
                yield call, None if a == b else f"kernel printed {a} and plain {b}", native[i]
            call = calls[reached - 1]
            ends = [(len(r[1]), r[0], r[1][reached - 1:reached], r[2]) for r in (kernel, plain)]
            if min(kernel[0], plain[0]) < 0:
                yield call, f"crashed, status {kernel[0]} with the kernel and {plain[0]} without", True
            elif ends[0] != ends[1]:
                yield call, f"kernel {ends[0][1:]} differs from plain {ends[1][1:]}", True
            else:
                # A trap may come before the call, for instance from a view out of range.
                yield call, "trap" if kernel[0] else None, native[reached - 1] and not kernel[0]
            calls = calls[reached:]


def hook_round(hooks, seed, seconds, failures):
    """Fuzz all hooks. Returns one example for each kernel with differences that
    come from damage to a table it has its own copy of."""
    if not hooks.plans:
        return []
    end = time.monotonic() + seconds
    tally = {s: {"calls": 0, "answered": 0, "trap": 0, "slow": 0, "recorded": 0, "own": 0} for s in hooks.plans}
    slowest, own = {}, {}
    streams = {s: random.Random(f"{s} {seed}") for s in hooks.plans}
    with ThreadPoolExecutor(WORKERS) as pool:
        while time.monotonic() < end and len(failures) < 20:
            # Three failures of one kernel are enough, and hangs take long.
            plans = {s: p for s, p in hooks.plans.items() if sum(f["symbol"] == s for f in failures) < 3}
            if not plans:
                break
            jobs = [(s, [p.arguments(streams[s]) for _ in range(40)]) for s, p in plans.items() for _ in range(2)]
            jobs += [(s, [recorded.replay(p, streams[s]) for _ in range(10)]) for s, p in plans.items() if p.recorded
                     for _ in range(6)]
            for (symbol, _), found in zip(jobs, pool.map(lambda j: list(hooks.compare(*j)), jobs)):
                plan, count = hooks.plans[symbol], tally[symbol]
                for arguments, what, answered in found:
                    count["calls"] += 1
                    count["answered"] += answered
                    count["recorded"] += isinstance(arguments, recorded.Call)
                    if what == "slow":
                        slowest.setdefault(symbol, arguments)
                    if what in ("trap", "slow"):
                        count[what] += 1
                    elif what and what.startswith(OWN):
                        count["own"] += 1
                        own.setdefault(symbol, {"symbol": symbol, "arguments": arguments, "what": what})
                    elif what:
                        failures.append({"symbol": symbol, "arguments": arguments, "seed": seed, "what": what})
                    elif answered and len(plan.seeds) < 200 and not isinstance(arguments, recorded.Call):
                        plan.seeds.append(arguments)
    for symbol, n in tally.items():
        why = hostile.special(hostile.BY_DESIGN, symbol)
        known = symbol in hooks.library.home
        print(f"  {symbol:38} {n['calls']} calls, " + (f"{n['answered']} answered by the kernel, " if known else "") +
              f"{n['trap']} trapped" + (f", {n['recorded']} from recorded calls" if n["recorded"] else "") +
              (f". Only crashes are judged, since {why}" if why else ""))
        if symbol in slowest:
            print(f"    {n['slow']} calls ran too long in both builds, for instance {' '.join(slowest[symbol])}")
        if n["own"]:
            own[symbol]["calls"] = n["own"]
        if known and not n["answered"]:
            hooks.uncovered.append(("", symbol, f"its kernel declined all {n['calls']} calls, so nothing behind its first checks ran"))
    return list(own.values())


def keep(base, failure):
    """Save a call that reads files, and return its folder, which appears whole."""
    call = failure["arguments"]
    made = Path(tempfile.mkdtemp(prefix=f"{failure['symbol'].removeprefix('user_9600_')}-", dir=base))
    (made / "arguments").write_text(" ".join(call))
    for name, data in call.files.items():
        (made / f"recorded{name}").write_bytes(data)
    return made.rename(base / "found" / made.name)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("names", nargs="*", help="drivers, or words in hook symbols with --hooks")
    parser.add_argument("--hooks", action="store_true")
    parser.add_argument("--seconds", type=float, default=60, help="fuzzing time, after the builds")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--replay", nargs="+", metavar=("SYMBOL", "ARGUMENT"))
    args = parser.parse_args()
    seed = args.seed if args.seed is not None else random.SystemRandom().randrange(1 << 32)
    root = args.root.resolve()
    base = ROOT / ".build/io-fuzz"
    (base / "found").mkdir(parents=True, exist_ok=True)
    print(f"seed {seed}, root {root}", flush=True)
    quiet()
    import fuzz_drivers
    # Not finished until the last line of this function says so.
    report = {"complete": False, "seed": seed, "root": str(root), "asked": sys.argv[1:]}
    if not args.replay:
        write(base / "report.json", report)
    with tempfile.TemporaryDirectory(dir=base) as folder:
        work = Path(folder)
        if root != ROOT:
            root = hostile.copy(root, work / "kernel", True)
        failures, uncovered, own = [], [], []
        words = args.replay[:1] if args.replay else args.names if args.hooks else []
        hooks = None
        if args.hooks or args.replay or not args.names:
            hooks = Hooks(root, work, words)
            hooks.build()
            uncovered = hooks.uncovered  # the round may add to it
        if args.replay:
            call = recorded.Call(args.replay[1:])
            if Path(call[0]).is_dir():
                folder = Path(call[0])
                call = recorded.Call((folder / "arguments").read_text().split())
                call.files = {p.name.removeprefix("recorded"): p.read_bytes() for p in folder.glob("recorded*")}
            for kind, got in zip(("kernel", "plain"), hooks.both(args.replay[0], [call])):
                print(kind, got)
            return 0
        drivers = [] if args.hooks else fuzz_drivers.ready(hooks.library if hooks else hostile.Library(root), args.names)
        share = args.seconds / ((1 if hooks and hooks.plans else 0) + len(drivers) or 1)
        if hooks:
            print(f"hooked functions: {len(hooks.plans)} covered, {len(uncovered)} uncovered", flush=True)
            own = hook_round(hooks, seed, share, failures)
        for driver in drivers:
            try:
                driver.start(root, work)
            except RuntimeError as error:
                failures.append({"driver": driver.name, "seed": seed, "what": f"its program does not build. {error}"})
                continue
            count = 0
            end = time.monotonic() + share
            rng = random.Random(f"{driver.name} {seed}")
            while time.monotonic() < end and len(failures) < 20:
                number = rng.randrange(1 << 48)
                checked, wrong = driver.batch(random.Random(number), work)
                count += checked
                failures += [{"driver": driver.name, "seed": seed, "batch": number, "what": w} for w in wrong]
            print(f"  {driver.name:38} {count} answers checked against Python", flush=True)
    for file, symbol, reason in uncovered:
        print(f"UNCOVERED {symbol} {file}: {reason}")
    for f in failures[:20]:
        print("FAIL", f.get("symbol") or f["driver"], str(f["what"])[:900])
        if "symbol" in f:
            given = f["arguments"]
            if getattr(given, "files", None):
                given = [keep(base, f)]
            print("  repeat with: fuzz.py --root", args.root, "--replay", f["symbol"], *given)
        else:
            print(f"  repeat with: fuzz.py --root {args.root} --seed {seed} {f['driver']}")
    for f in own:
        place = keep(base, f) if getattr(f["arguments"], "files", None) else " ".join(f["arguments"])
        print(f"OWN TABLE {f['symbol']}: {f['calls']} calls differed after damage to a table that the kernel has its own "
              f"copy of. Not counted as failures, one is at {place}")
    write(base / "report.json", dict(report, complete=True, failures=failures, uncovered=uncovered, own_tables=own))
    print("ok" if not failures and not uncovered else f"{len(failures)} failures, {len(uncovered)} uncovered hooks")
    return 1 if failures or uncovered else 0


if __name__ == "__main__":
    sys.exit(main())
