"""Differential fuzzing for the I/O modules. About a minute by default.

  fuzz.py                     hostile kernel arguments, then every module driver
  fuzz.py --hooks [WORD]      only hooked functions, kernel build against plain build
  fuzz.py scan flate          only these drivers
  fuzz.py --root DIR          test another checkout, for instance a teammate's
  fuzz.py --seed N            replay a whole run
  fuzz.py --replay SYMBOL A.. run one failing argument list again in both builds

Every run prints its seed. A failure prints the command that repeats it and is
kept in .build/io-fuzz/failures.json. Hooked functions that cannot be called
here are listed as uncovered and make the run fail, so a kernel never goes
untested by accident. Drivers live in fuzz_drivers.py and start as soon as the
functions they need exist."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hostile  # noqa: E402
from harness import ROOT, quiet  # noqa: E402

WORKERS = 6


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
        refused = self.work / "refused.vel"
        for what, text in hostile.REFUSED.items():
            refused.write_text(text)
            proc = subprocess.run([str(self.root / "vela"), "check", str(refused)], cwd=self.root, capture_output=True)
            if not proc.returncode:
                raise RuntimeError(f"the checker now accepts {what}, so every kernel that writes must handle it")

        def one(job):
            symbol, root, kind = job
            build(root, self.work / (symbol + ".vel"), self.work / f"{symbol}.{kind}")
        jobs = [(s, r, k) for s in self.plans for r, k in ((self.root, "kernel"), (self.plain, "plain"))]
        with ThreadPoolExecutor(WORKERS) as pool:
            for job, done in [(j, pool.submit(one, j)) for j in jobs]:
                try:
                    done.result()
                except RuntimeError as error:
                    if job[0] in self.plans:
                        del self.plans[job[0]]
                        self.uncovered.append(("", job[0], f"its {job[2]} test program does not build. {error}"))

    def both(self, symbol, calls):
        """Run one list of calls in each build, as (status, output per call, stderr)."""
        found = []
        for kind in ("kernel", "plain"):
            with tempfile.TemporaryDirectory(dir=self.work) as folder:
                jobs = Path(folder, "jobs")
                jobs.write_text("".join(" ".join(c) + "\n" for c in calls))
                if "string" in self.plans[symbol].kinds:
                    fixtures(Path(folder))
                got = run([self.work / f"{symbol}.{kind}", jobs.name], folder, 20)
                found.append(got and (got[0], got[1].split(b"call ")[1:], got[2]))
        return found

    def compare(self, symbol, calls):
        """Yield (arguments, outcome) for every call. A trap ends the process, so
        both builds then resume after the call that trapped."""
        while calls:
            kernel, plain = self.both(symbol, calls)
            if kernel is None or plain is None:
                if len(calls) > 1:  # Find the slow call on its own.
                    for call in calls:
                        yield from self.compare(symbol, [call])
                elif plain is None:
                    yield calls[0], "slow"
                else:
                    yield calls[0], "the kernel build did not finish"
                return
            if symbol in hostile.BY_DESIGN:
                alike = kernel[0] == plain[0] >= 0 and len(kernel[1]) == len(plain[1])
                for call in calls[:len(plain[1])]:
                    yield call, None if alike else f"ended with {kernel[0]} and {plain[0]}"
                calls = calls[max(1, len(plain[1])):]
                continue
            reached = max(1, min(len(kernel[1]), len(plain[1])))
            for call, a, b in zip(calls, kernel[1][:reached - 1], plain[1]):
                yield call, None if a == b else f"kernel printed {a} and plain {b}"
            call = calls[reached - 1]
            ends = [(len(r[1]), r[0], r[1][reached - 1:reached], r[2]) for r in (kernel, plain)]
            if min(kernel[0], plain[0]) < 0:
                yield call, f"crashed, status {kernel[0]} with the kernel and {plain[0]} without"
            elif ends[0] != ends[1]:
                yield call, f"kernel {ends[0][1:]} differs from plain {ends[1][1:]}"
            else:
                yield call, "trap" if kernel[0] else None
            calls = calls[reached:]


def hook_round(hooks, seed, seconds, failures):
    if not hooks.plans:
        return
    end = time.monotonic() + seconds
    tally = {s: [0, 0, 0] for s in hooks.plans}
    streams = {s: random.Random(f"{s} {seed}") for s in hooks.plans}
    with ThreadPoolExecutor(WORKERS) as pool:
        while time.monotonic() < end and len(failures) < 20:
            jobs = [(s, [hooks.plans[s].arguments(streams[s]) for _ in range(40)]) for s in hooks.plans for _ in range(2)]
            for (symbol, _), found in zip(jobs, pool.map(lambda j: list(hooks.compare(*j)), jobs)):
                for arguments, what in found:
                    tally[symbol][0] += 1
                    tally[symbol][1] += what == "trap"
                    tally[symbol][2] += what == "slow"
                    if what not in (None, "trap", "slow"):
                        failures.append({"symbol": symbol, "arguments": arguments, "seed": seed, "what": what})
    for symbol, (calls, traps, slow) in tally.items():
        note = f", {slow} too slow to judge" if slow else ""
        if symbol in hostile.BY_DESIGN:
            note += f". Answers differ by design, {hostile.BY_DESIGN[symbol]}"
        print(f"  {symbol:38} {calls} calls, {traps} trapped in both builds{note}")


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
    base.mkdir(parents=True, exist_ok=True)
    print(f"seed {seed}, root {root}", flush=True)
    quiet()
    import fuzz_drivers
    with tempfile.TemporaryDirectory(dir=base) as folder:
        work = Path(folder)
        if root != ROOT:
            root = hostile.copy(root, work / "kernel", True)
        failures, uncovered = [], []
        words = args.replay[:1] if args.replay else args.names if args.hooks else []
        hooks = None
        if args.hooks or args.replay or not args.names:
            hooks = Hooks(root, work, words)
            hooks.build()
            uncovered = hooks.uncovered
        if args.replay:
            for kind, got in zip(("kernel", "plain"), hooks.both(args.replay[0], [args.replay[1:]])):
                print(kind, got)
            return 0
        drivers = [] if args.hooks else fuzz_drivers.ready(hooks.library if hooks else hostile.Library(root), args.names)
        share = args.seconds / ((1 if hooks and hooks.plans else 0) + len(drivers) or 1)
        if hooks:
            print(f"hooked functions: {len(hooks.plans)} covered, {len(uncovered)} uncovered", flush=True)
            hook_round(hooks, seed, share, failures)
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
            print("  repeat with: fuzz.py --root", root, "--replay", f["symbol"], *f["arguments"])
        else:
            print(f"  repeat with: fuzz.py --root {args.root} --seed {seed} {f['driver']}")
    if failures:
        (base / "failures.json").write_text(json.dumps(failures, indent=1))
    print("ok" if not failures and not uncovered else f"{len(failures)} failures, {len(uncovered)} uncovered hooks")
    return 1 if failures or uncovered else 0


if __name__ == "__main__":
    sys.exit(main())
