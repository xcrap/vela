"""Shared harness for file, search and compression comparisons on macOS.

Each bench/io/cases/AREA.py defines build(ctx) and cases(ctx). A case runs the
same work in every implementation. The harness checks each answer before and
after timing and balances the order of implementations. It takes
/tmp/vela-benchmark.lock once per round, so that teams alternate and the runs
being compared still share one hold. Reports keep every raw sample. Times
cover the whole process, including startup.

  harness.py search walk          time two areas
  harness.py --check              verify answers only, without clocks or the lock
  harness.py search --paired DIR  compare this checkout's Vela with the one in DIR
  harness.py --audit FILE...      recompute verdicts from the raw samples"""
import argparse
import ctypes
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import signal
import statistics
import struct
import subprocess
import sys
import threading
import time
import traceback

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOCK = "/tmp/vela-benchmark.lock"
sys.path.insert(0, str(HERE))
import verdict  # noqa: E402


class Case:
    """commands maps an implementation to argv. expect is the exact stdout, or a
    function taking stdout bytes that raises on a wrong answer or returns a
    comparable value. Returning False also means wrong. Values may differ between
    implementations, as compressed sizes do, and the report says when they do.
    native lists implementations written in their own language. Everything else
    is reported as a tool or a library adapter. Names starting with "vela" are
    compared with every other name.

    Optional: stdin is a file to read, fresh lists output files to delete before
    every run so an old one cannot pass a check, and inputs names files or
    folders to hash in addition to those found in the commands. Set stdout_only
    when an expect function reads nothing but its argument. It then runs after
    the clock lock is released, as comparing exact bytes always does. Other
    functions run inside the hold, since the next program could overwrite what
    they read."""
    def __init__(self, name, commands, expect, bytes=0, native=("vela", "rust", "blood"), env=None, status=0,
                 *, stdin=None, fresh=(), inputs=(), stdout_only=False):
        self.name, self.commands, self.expect = name, commands, expect
        self.bytes, self.native, self.env, self.status = bytes, native, env, status
        self.stdin, self.fresh, self.inputs, self.stdout_only = stdin, fresh, inputs, stdout_only


class Context:
    def __init__(self, work, scale, root=ROOT, bin=None, only_vela=False):
        self.work, self.scale, self.root = Path(work).resolve(), scale, Path(root).resolve()
        self.data = self.work / "data"
        self.bin = self.work / (bin or "bin")
        self.only_vela = only_vela  # A paired run needs no rivals.
        self.data.mkdir(parents=True, exist_ok=True)
        self.bin.mkdir(exist_ok=True)
        self.env = dict(os.environ)
        self.env["PATH"] += os.pathsep + os.pathsep.join(
            (str(Path.home() / "Library/Developer/Blood/bin"), "/opt/homebrew/opt/lld@22/bin"))
        self.env.pop("RIPGREP_CONFIG_PATH", None)

    def run(self, *argv, **options):
        proc = subprocess.run([str(a) for a in argv], env=options.pop("env", self.env), capture_output=True, **options)
        if proc.returncode:
            raise RuntimeError(f"{argv}\n{(proc.stderr + proc.stdout).decode(errors='replace')[-3000:]}")
        return proc.stdout

    def tool(self, name):
        """The absolute path of an installed tool, or None."""
        return shutil.which(name, path=self.env["PATH"])

    def vela(self, source, name):
        self.run(self.root / "vela", "build", Path(source).resolve(), "-o", self.bin / name, cwd=self.root)
        return self.bin / name

    def rust(self, source, name, *flags):
        if not self.only_vela:
            self.run("rustc", "--edition=2021", "-C", "opt-level=3", "-C", "target-cpu=native", "-C", "panic=abort",
                     *flags, source, "-o", self.bin / name)
        return self.bin / name

    def clang(self, source, name, *flags):
        if not self.only_vela:
            self.run("/usr/bin/clang", "-O3", "-mcpu=native", source, *flags, "-o", self.bin / name)
        return self.bin / name

    def rivals(self, *names):
        """Build programs from the offline Cargo workspace in bench/io/rivals."""
        if not self.only_vela:
            target = ROOT / ".build/io-cargo"
            self.run("cargo", "build", "--release", "--offline", "--locked", *(f"--bin={n}" for n in names),
                     cwd=HERE / "rivals", env=dict(self.env, CARGO_TARGET_DIR=str(target)))
            for name in names:
                shutil.copy2(target / "release" / name, self.bin / name)
        return [self.bin / n for n in names]

    def blood(self, folder, entry, name):
        """Build a Blood package for this CPU. Its store must sit outside any checkout."""
        if not self.only_vela:
            home = self.work / "blood" / name
            shutil.rmtree(home, ignore_errors=True)
            shutil.copytree(folder, home / "src")
            (home / "home").mkdir()
            self.run("git", "-C", home / "src", "init", "--quiet")
            self.run("blood", "build", entry, "--release", "--opt", "3", "-o", self.bin / name, cwd=home / "src",
                     env=dict(self.env, HOME=str(home / "home"), BLOOD_DB=str(home / "home/store"),
                              XDG_CACHE_HOME=str(home / "home/cache"), BLOOD_CPU="native"))
        return self.bin / name


class Lock:
    """The machine-wide clock lock, held for one round. Waiting blocks in flock,
    so every team takes its turn."""
    def __init__(self, path=None):
        self.path = path or LOCK

    def __enter__(self):
        self.file = open(self.path, "a")
        note = threading.Timer(60, print, [f"still waiting for {self.path} (never wrap the harness in timed.py)"],
                               {"file": sys.stderr, "flush": True})
        note.daemon = True
        note.start()
        start = time.monotonic()
        try:
            fcntl.flock(self.file, fcntl.LOCK_EX)
        except BaseException:
            self.file.close()
            raise
        finally:
            note.cancel()
        self.since = time.monotonic()
        self.waited = self.since - start
        return self

    def __exit__(self, *_):
        self.held = time.monotonic() - self.since
        self.file.close()


def quiet(limit=90):
    """Wait, within reason, until nobody is timing."""
    end = time.monotonic() + limit
    while time.monotonic() < end:
        with open(LOCK, "a") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
                return
            except BlockingIOError:
                time.sleep(.2)


DARWIN = sys.platform == "darwin"
if DARWIN:
    libc = ctypes.CDLL(None, use_errno=True)
    base = (ctypes.c_uint32 * 2)()
    libc.mach_timebase_info(base)
    TICK = base[0] / base[1]
# Words of rusage_info_v6 that follow its 16-byte identifier.
USER, SYSTEM, INSTRUCTIONS, CYCLES, FAST_USER, FAST_SYSTEM = 0, 1, 29, 30, 36, 37


def details(pid):
    """Counters of an exited, unreaped process. They exclude its children."""
    buffer = ctypes.create_string_buffer(1024)
    if libc.proc_pid_rusage(pid, 6, buffer):
        return {}
    words = struct.unpack_from("<40Q", buffer, 16)
    busy = words[USER] + words[SYSTEM]
    return {"instructions": words[INSTRUCTIONS], "cycles": words[CYCLES],
            "efficiency_core_ns": round(max(0, busy - words[FAST_USER] - words[FAST_SYSTEM]) * TICK)}


def wait_exit(pid):
    """Block until pid exits but leave it unreaped so its counters stay readable."""
    if not DARWIN:
        os.waitid(os.P_PID, pid, os.WEXITED | os.WNOWAIT)
        return
    info = ctypes.create_string_buffer(256)
    while libc.waitid(1, pid, info, 0x24):  # P_PID, WEXITED | WNOWAIT
        if ctypes.get_errno() != 4:  # EINTR
            raise OSError(ctypes.get_errno(), "waitid")


def kill_group(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def sample(argv, env, out, stdin=None, timeout=60):
    """Run one program in its own process group. CPU time comes from wait4, which
    covers the program and every child it waited for or left as a zombie. A child
    still running at exit would escape the count, so that is an error."""
    late = threading.Event()
    pid = None

    def stop():
        late.set()
        kill_group(pid)

    timer = threading.Timer(timeout, stop)
    timer.daemon = True
    errors = str(out) + ".err"
    with open(out, "wb") as sink, open(errors, "wb") as complaints, open(stdin or os.devnull, "rb") as source:
        actions = [(os.POSIX_SPAWN_DUP2, source.fileno(), 0), (os.POSIX_SPAWN_DUP2, sink.fileno(), 1),
                   (os.POSIX_SPAWN_DUP2, complaints.fileno(), 2)]
        timer.start()
        try:
            start = time.perf_counter_ns()
            pid = os.posix_spawn(argv[0], argv, env, file_actions=actions, setpgroup=0)
            wait_exit(pid)
            wall = time.perf_counter_ns() - start
        except BaseException:
            if pid:
                kill_group(pid)
                os.waitpid(pid, 0)
            raise
        finally:
            timer.cancel()
    extra = details(pid) if DARWIN else {}
    _, status, usage = os.wait4(pid, 0)
    if late.is_set():
        raise ValueError(f"{argv[0]} stopped after {timeout} s")
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        pass
    except PermissionError:
        raise ValueError(f"{argv[0]} left a child behind, so its CPU time is incomplete") from None
    else:
        kill_group(pid)
        raise ValueError(f"{argv[0]} left a child running, so its CPU time is incomplete")
    return {"wall_ns": wall, "cpu_ns": round((usage.ru_utime + usage.ru_stime) * 1e9),
            "max_rss": usage.ru_maxrss * (1 if DARWIN else 1024), "status": os.waitstatus_to_exitcode(status), **extra}


def answer(case, out):
    data = Path(out).read_bytes()
    if callable(case.expect):
        value = case.expect(data)
        if value is False:
            raise ValueError("wrong output " + repr(data[:200]))
        return value
    if data != case.expect:
        raise ValueError("wrong output " + repr(data[:200]))
    return hashlib.sha256(data).hexdigest()


class Runner:
    """Runs one case and refuses any answer that is wrong or changes."""
    def __init__(self, ctx, case, timeout=60):
        self.ctx, self.case, self.timeout = ctx, case, timeout
        self.names = list(case.commands)
        if not self.names:
            raise ValueError(f"{case.name} has no commands")
        self.argv = {n: [str(a) for a in case.commands[n]] for n in self.names}
        for argv in self.argv.values():
            if "/" not in argv[0]:
                argv[0] = ctx.tool(argv[0]) or argv[0]
        self.env = {k: str(v) for k, v in dict(ctx.env, **(case.env or {})).items()}
        self.out = {n: ctx.work / f"stdout-{i}" for i, n in enumerate(self.names)}
        self.later = not callable(case.expect) or getattr(case, "stdout_only", False)
        self.fresh = [Path(p) for p in case.fresh]
        for path in self.fresh:
            if ctx.work not in path.resolve().parents:
                raise ValueError(f"{case.name} would delete {path}, outside {ctx.work}")
        self.found = {}

    def start(self, name):
        for path in self.fresh:
            path.unlink(missing_ok=True)
        result = sample(self.argv[name], self.env, self.out[name], self.case.stdin, self.timeout)
        status = result.pop("status")
        if status != self.case.status:
            note = Path(str(self.out[name]) + ".err").read_bytes()[-400:].decode(errors="replace")
            raise ValueError(f"{self.case.name}: {name} exited with {status}\n{note}")
        return result

    def check(self, name):
        try:
            value = answer(self.case, self.out[name])
        except Exception as error:
            raise ValueError(f"{self.case.name}: {name} gave a wrong answer. {error or type(error).__name__}") from error
        if self.found.setdefault(name, value) != value:
            raise ValueError(f"{self.case.name}: {name} changed its answer from {self.found[name]!r} to {value!r}")

    def once(self, name):
        result = self.start(name)
        self.check(name)
        return result

    def round(self, turn):
        """Every implementation once under one hold, after an untimed run that
        brings back files and clock speeds lost to whoever held the lock before.
        That run uses the first program of the round, and each goes first equally often."""
        found = {}
        with Lock() as lock:
            load = os.getloadavg()[0]
            self.start(turn[0])
            for name in turn:
                found[name] = self.start(name)
                if not self.later:
                    self.check(name)
        if self.later:
            for name in turn:
                self.check(name)
        return found, {"waited_s": round(lock.waited, 3), "held_s": round(lock.held, 3), "load": load}

    def answers(self):
        return {k: v if isinstance(v, (str, int, list, dict)) else repr(v) for k, v in self.found.items()}


def measure(ctx, case, rounds, timeout=60):
    """Verify every implementation, then time complete sets of balanced orders."""
    run = Runner(ctx, case, timeout)
    quiet()
    for name in run.names:
        run.once(name)
    if not rounds:
        return {"case": case.name, "answers": run.answers()}
    turns = verdict.orders(run.names)
    order = turns * -(-rounds // len(turns))
    samples, holds = {n: [] for n in run.names}, []
    before = fingerprint(ctx, case, run.argv)
    for turn in order:
        found, hold = run.round(turn)
        for name in turn:
            samples[name].append(found[name])
        holds.append(hold)
        time.sleep(.02)  # A team already waiting in flock goes first.
    if fingerprint(ctx, case, run.argv) != before:
        raise ValueError(f"{case.name}: a program or an input changed while timing")
    return {"case": case.name, "bytes": case.bytes, "native": [n for n in run.names if n in case.native],
            "answers": run.answers(), "commands": run.argv, "order": order, "samples": samples, "holds": holds}


def paths_of(ctx, case, argv):
    named = {Path(a) for args in argv.values() for a in args[1:] if a.startswith(str(ctx.data))}
    return sorted(p for p in named | {Path(p) for p in case.inputs} | ({Path(case.stdin)} if case.stdin else set())
                  if p.exists() and p not in {Path(f) for f in case.fresh})


def fingerprint(ctx, case, argv):
    """Cheap identity of each program and input, to notice a rebuild during a run."""
    found = {}
    for path in [Path(a[0]) for a in argv.values()] + paths_of(ctx, case, argv):
        info = path.stat()
        found[str(path)] = (info.st_ino, info.st_size if path.is_file() else 0, info.st_mtime_ns if path.is_file() else 0)
    return found


def digest(path, known={}):
    """SHA-256 of a file, or of the names and contents of a folder."""
    path = Path(path).resolve()
    info = path.stat()
    key = (str(path), info.st_ino, info.st_size, info.st_mtime_ns)
    if key not in known:
        if path.is_file():
            with path.open("rb") as file:
                known[key] = {"bytes": info.st_size, "sha256": hashlib.file_digest(file, "sha256").hexdigest()}
        else:
            total, count, state = 0, 0, hashlib.sha256()
            for item in sorted(p for p in path.rglob("*") if p.is_file() and not p.is_symlink()):
                data = item.read_bytes()
                state.update(item.relative_to(path).as_posix().encode() + b"\0" + hashlib.sha256(data).digest())
                total, count = total + len(data), count + 1
            known[key] = {"files": count, "bytes": total, "sha256": state.hexdigest()}
    return known[key]


def text_of(*argv, cwd=None, env=None):
    try:
        proc = subprocess.run([str(a) for a in argv], cwd=cwd, env=env, capture_output=True, text=True, timeout=60)
        return proc.stdout.strip() if not proc.returncode else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def checkout(root, env=None):
    state = text_of("git", "-C", root, "status", "--porcelain") or ""
    return {"path": str(root), "commit": text_of("git", "-C", root, "rev-parse", "HEAD"),
            "modified": state.splitlines()[:50], "vela": text_of(Path(root) / "vela", "--version", cwd=root, env=env)}


def host(ctx):
    def first(*argv):
        return (text_of(*argv, env=ctx.env) or "").split("\n")[0] or None
    return {"platform": platform.platform(), "macos": first("sw_vers", "-productVersion"),
            "cpu": first("sysctl", "-n", "machdep.cpu.brand_string"), "cores": os.cpu_count(),
            "fast_cores": int(first("sysctl", "-n", "hw.perflevel0.physicalcpu") or 0),
            "power": first("pmset", "-g", "batt"),
            "tools": {"rustc": first("rustc", "-V"), "cargo": first("cargo", "-V"), "blood": first("blood", "--version"),
                      "clang": first("/usr/bin/clang", "--version"), "ripgrep": first("rg", "--version"),
                      "bsd grep": first("/usr/bin/grep", "--version"),
                      "libdeflate-gzip": first("/opt/homebrew/opt/libdeflate/bin/libdeflate-gzip", "-V"),
                      "gzip": first("/usr/bin/gzip", "--version"), "python": platform.python_version()}}


def load(area):
    spec = importlib.util.spec_from_file_location("io_" + area, HERE / "cases" / (area + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pair_up(old, new):
    """Join the Vela commands of two builds of one case."""
    commands = {}
    for name in new.commands:
        if name.startswith("vela") and name in old.commands:
            commands[name + " old"], commands[name + " new"] = old.commands[name], new.commands[name]
    return Case(new.name, commands, new.expect, new.bytes, tuple(commands), new.env, new.status,
                stdin=new.stdin, fresh=new.fresh, inputs=new.inputs) if commands else None


def gather(area, contexts):
    """Build an area once per context and return its cases."""
    module = load(area)
    found = []
    for ctx in contexts:
        module.build(ctx)
        found.append(list(module.cases(ctx)))
    if len(contexts) == 1:
        return found[0]
    old = {c.name: c for c in found[0]}
    return [c for c in (pair_up(old[c.name], c) for c in found[1] if c.name in old) if c]


def write(path, report):
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    partial.write_text(json.dumps(report, indent=1) + "\n")
    partial.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("areas", nargs="*")
    parser.add_argument("--work", default=ROOT / ".build/io-bench")
    parser.add_argument("--scale", choices=("small", "full"), default="full")
    parser.add_argument("--rounds", type=int, default=12, help="at least this many, rounded up to balanced orders")
    parser.add_argument("--repeat", type=int, default=1, help="separate passes. A repeat win must win every pass")
    parser.add_argument("--only", help="run cases whose name contains this text")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--check", action="store_true", help="check answers once without timing or taking the lock")
    parser.add_argument("--paired", type=Path, metavar="DIR", help="compare with the Vela build in another checkout")
    parser.add_argument("--audit", type=Path, nargs="+", metavar="FILE", help="recompute verdicts from saved samples")
    parser.add_argument("--timeout", type=float, default=60, help="seconds allowed for one sample")
    parser.add_argument("--strict", action="store_true", help="exit 2 unless Vela wins on CPU against every native rival")
    args = parser.parse_args()
    if args.audit:
        return verdict.audit(args.audit)
    if args.rounds < 1 or args.repeat < 1:
        parser.error("--rounds and --repeat must be positive")
    ctx = Context(args.work, args.scale, only_vela=bool(args.paired))
    contexts = [ctx]
    if args.paired:
        contexts.insert(0, Context(args.work, args.scale, args.paired, "bin-old", True))
    report = {"schema": 3, "rule": verdict.RULE, "scale": args.scale, "rounds": args.rounds, "passes": args.repeat,
              "paired": bool(args.paired), "checkouts": [checkout(c.root, c.env) for c in contexts],
              "host": host(ctx), "rows": [], "failures": []}
    picked = []
    for area in args.areas or sorted(p.stem for p in (HERE / "cases").glob("[a-z]*.py")):
        try:
            picked += [(area, c) for c in gather(area, contexts) if not args.only or args.only in c.name]
        except Exception as error:
            traceback.print_exc()
            report["failures"].append({"area": area, "error": str(error)[-2000:]})
    if not picked and not report["failures"]:
        parser.error("no case matches")
    if not args.check:
        report["family"] = sum(len(verdict.pairs(list(c.commands))) for _, c in picked) or 1
    for turn in range(args.repeat):
        for area, case in picked:
            try:
                row = measure(ctx, case, 0 if args.check else args.rounds, args.timeout)
            except (OSError, ValueError) as error:
                print("FAIL", area, error, file=sys.stderr, flush=True)
                report["failures"].append({"area": area, "case": case.name, "error": str(error)[-2000:]})
                continue
            if args.check:
                print("ok", case.name, flush=True)
                continue
            argv = row["commands"]
            row.update(area=area, turn=turn, programs={n: digest(a[0]) for n, a in argv.items()},
                       inputs={str(p): digest(p) for p in paths_of(ctx, case, argv)})
            report["rows"].append(verdict.judge(row, report["family"], report["host"]["cores"]))
            verdict.show(row)
            if args.json:  # Keep finished cases if a later one fails.
                write(args.json, report)
    if report["rows"]:
        verdict.summary(report)
    if report["failures"]:
        print(f"{len(report['failures'])} failed", file=sys.stderr)
        return 1
    return 2 if args.strict and not args.check and not verdict.strict(report) else 0


if __name__ == "__main__":
    sys.exit(main())
