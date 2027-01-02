"""Shared harness for file, search and compression comparisons on macOS.

Each bench/io/cases/AREA.py defines build(ctx) and cases(ctx). A case runs the
same work in every implementation. The harness checks each answer before and
after timing and balances the order of implementations. It holds
/tmp/vela-benchmark.lock for less than 8 seconds at a time. A round, which runs
every implementation once, always stays inside one hold, and every case is
spread over at least two. Reports keep every raw sample. Times cover the whole
process, including startup.

  harness.py search walk          time two areas
  harness.py --check              verify answers only, without clocks or the lock. Also
                                  prints instruction counts, which a busy machine
                                  barely changes. They omit children and are not times
  harness.py search --paired DIR  compare this checkout's Vela with the one in DIR
  harness.py --audit FILE...      recompute verdicts from the raw samples"""
import argparse
import contextlib
import ctypes
import fcntl
import hashlib
import importlib.util
import itertools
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
BUDGET = 7  # seconds that a hold of the lock plans for. Teams agreed on less than 8
BACKLOG = 256 << 20  # bytes of output that may wait for the end of a hold to be checked
HOLDS = itertools.count(1)
SETTINGS = {"SDKROOT", "DEVELOPER_DIR", "MACOSX_DEPLOYMENT_TARGET", "CPATH", "LIBRARY_PATH", "RUSTFLAGS", "RUSTC_WRAPPER",
            "RIPGREP_CONFIG_PATH"}  # variables that would change a build or a tool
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
        # Build the same programs from every shell. SDKROOT and its like are part of the
        # compiler's own stamp, so a change would also rebuild the compiler itself.
        for name in [n for n in self.env if n in SETTINGS or n.startswith("VELA_")]:
            del self.env[name]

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
            # The same settings as the release profile of every Cargo project here.
            self.run("rustc", "--edition=2021", "-C", "opt-level=3", "-C", "target-cpu=native", "-C", "panic=abort",
                     "-C", "lto=fat", "-C", "codegen-units=1", *flags, source, "-o", self.bin / name)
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

    def cargo(self, folder, binary, name):
        """Build a Cargo project of its own, offline and for this CPU."""
        if not self.only_vela:
            target = ROOT / ".build/io-cargo" / Path(folder).name
            self.run("cargo", "build", "--release", "--offline", "--locked", cwd=folder,
                     env=dict(self.env, CARGO_TARGET_DIR=str(target), RUSTFLAGS="-C target-cpu=native"))
            shutil.copy2(target / "release" / binary, self.bin / name)
        return self.bin / name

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
    """The machine-wide clock lock. Waiting blocks in flock, so every team takes
    its turn."""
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


def quiet(patience=[90]):
    """Wait until nobody is timing, for at most 90 seconds in one process."""
    end = time.monotonic() + patience[0]
    while time.monotonic() < end:
        with open(LOCK, "a") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                time.sleep(.2)
    patience[0] = max(0, end - time.monotonic())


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


def left_behind(pid):
    """Whether the group of a reaped program still has a process, or a zombie.
    On macOS killpg cannot tell. It keeps answering EPERM for a while after a
    group has become empty when the machine is busy, so ask for the members."""
    if DARWIN:
        found = (ctypes.c_int * 64)()
        return libc.proc_listpids(2, pid, found, ctypes.sizeof(found)) > 0  # PROC_PGRP_ONLY
    try:
        os.killpg(pid, 0)
    except ProcessLookupError:
        return False
    return True


def kill_group(pid):
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


@contextlib.contextmanager
def adopt_orphans():
    """Linux wait4 omits children that a program exited without waiting for.
    Adopt them for this sample so their CPU usage and cleanup stay with us."""
    if sys.platform != "linux":
        yield
        return
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    get_subreaper, set_subreaper = 37, 36
    old = ctypes.c_int()
    if prctl(get_subreaper, ctypes.byref(old), 0, 0, 0) or prctl(set_subreaper, 1, 0, 0, 0):
        raise OSError(ctypes.get_errno(), "prctl child subreaper")
    try:
        yield
    finally:
        if prctl(set_subreaper, old.value, 0, 0, 0):
            raise OSError(ctypes.get_errno(), "restore child subreaper")


def reap_group(pid, *, wait=False):
    """Only collect descendants in this sample's group. Leave a live child
    for the normal error check unless the group has already been killed."""
    cpu = 0
    if sys.platform == "linux":
        while True:
            try:
                child, _, usage = os.wait4(-pid, 0 if wait else os.WNOHANG)
            except ChildProcessError:
                break
            if not child:
                break
            cpu += usage.ru_utime + usage.ru_stime
    return cpu


@adopt_orphans()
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
                reap_group(pid, wait=True)
            raise
        finally:
            timer.cancel()
    extra = details(pid) if DARWIN else {}
    _, status, usage = os.wait4(pid, 0)
    if late.is_set():
        reap_group(pid, wait=True)
        raise ValueError(f"{argv[0]} stopped after {timeout} s")
    children = reap_group(pid)
    if left_behind(pid):
        kill_group(pid)
        reap_group(pid, wait=True)
        raise ValueError(f"{argv[0]} left a child behind, so its CPU time is incomplete")
    return {"wall_ns": wall, "cpu_ns": round((usage.ru_utime + usage.ru_stime + children) * 1e9),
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
    serial = itertools.count()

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
        self.found, self.error = {}, None

    def start(self, name, out=None):
        for path in self.fresh:
            path.unlink(missing_ok=True)
        out = out or self.out[name]
        result = sample(self.argv[name], self.env, out, self.case.stdin, self.timeout)
        status = result.pop("status")
        if status != self.case.status:
            note = Path(str(out) + ".err").read_bytes()[-400:].decode(errors="replace")
            raise ValueError(f"{self.case.name}: {name} exited with {status}\n{note}")
        return result

    def check(self, name, out=None):
        try:
            value = answer(self.case, out or self.out[name])
        except Exception as error:
            raise ValueError(f"{self.case.name}: {name} gave a wrong answer. {error or type(error).__name__}") from error
        if self.found.setdefault(name, value) != value:
            raise ValueError(f"{self.case.name}: {name} changed its answer from {self.found[name]!r} to {value!r}")

    def once(self, name):
        result = self.start(name)
        self.check(name)
        return result

    def verify(self):
        """Check every implementation once, outside the lock. A file that this
        changes is an output, so it is not expected to stay the same later."""
        before = identity(named_paths(self.ctx, self.case, self.argv))
        seen = {name: self.once(name) for name in self.names}
        # A busy machine stretches the wall time of a program, but not its CPU time.
        self.each = {name: min(r["wall_ns"], r["cpu_ns"] or r["wall_ns"]) / 1e9 for name, r in seen.items()}
        self.length = sum(r["wall_ns"] for r in seen.values()) / 1e9
        self.counts = {name: r["instructions"] for name, r in seen.items() if r.get("instructions")}
        self.inputs = [p for p, was in before.items() if p.exists() and identity([p])[p] == was]

    def plan(self, rounds):
        """Complete sets of balanced orders, with a stop at the middle set."""
        turns = verdict.orders(self.names)
        self.order = turns * -(-rounds // len(turns))
        half = len(self.order) // len(turns) // 2 * len(turns) or len(self.order) // 2
        self.stops = half, len(self.order)
        self.samples, self.holds, self.loads, self.done = {n: [] for n in self.names}, [], [], 0
        self.before = self.state()

    def state(self):
        """Identity of each program and input, to notice a rebuild during a run."""
        try:
            return identity([Path(a[0]) for a in self.argv.values()] + self.inputs)
        except OSError as error:
            return str(error)

    def warm(self, budget, since):
        """Untimed runs at the start of a hold, which bring back files and clock
        speeds lost to the previous holder. Warming one program would favor it, so
        all of them run. A long case warms only the first of the next round. It
        fits one round in a hold, and each program leads equally many of those.
        On a busy machine this stops early to leave time for the round."""
        for name in self.order[self.done] if self.warming(budget) == 2 else self.order[self.done][:1]:
            self.start(name)
            if time.monotonic() - since > budget - self.length:
                break

    def warming(self, budget):
        """How many rounds of time the first round of a hold takes."""
        return 2 if self.length <= budget / 2 else 1 + 1 / len(self.names)

    def round(self):
        """Every implementation once. Returns the outputs still to be checked."""
        turn, found, owed = self.order[self.done], {}, []
        began, load = time.monotonic(), os.getloadavg()[0]
        for name in turn:
            out = self.ctx.work / f"timed-{next(self.serial)}" if self.later else None
            found[name] = self.start(name, out)
            if out:
                owed.append((self, name, out))
            else:
                self.check(name)
        for name in turn:
            self.samples[name].append(found[name])
        self.loads.append(round(load, 2))
        self.length = time.monotonic() - began  # with the answers checked in between
        self.done += 1
        return owed

    def answers(self):
        return {k: v if isinstance(v, (str, int, list, dict)) else repr(v) for k, v in self.found.items()}

    def row(self):
        case = self.case
        return {"case": case.name, "bytes": case.bytes, "native": [n for n in self.names if n in case.native],
                "answers": self.answers(), "commands": self.argv, "order": self.order, "samples": self.samples,
                "holds": self.holds, "loads": self.loads, "programs": {n: digest(a[0]) for n, a in self.argv.items()},
                "inputs": {str(p): digest(p) for p in self.inputs}}


def share(runs, budget=BUDGET):
    """Time planned cases and yield each when it is complete or has failed.

    A hold takes as many complete rounds as fit into budget seconds, of several
    cases if they are short, because getting the lock back can take minutes. It
    takes at least one round, which can last longer when the machine is busy. The two halves of a case never share a hold, so one noisy moment
    cannot decide a verdict."""
    for half in (0, 1):
        queue = [r for r in runs if not r.error and r.done < r.stops[half]]
        while queue:
            used, owed = {}, []
            with Lock() as lock:
                load = os.getloadavg()[0]
                while queue:
                    run = queue[0]
                    spent = time.monotonic() - lock.since
                    needed = run.length * (1 if run in used else run.warming(budget))
                    if used and (spent + needed > budget or sum(out.stat().st_size for _, _, out in owed) > BACKLOG):
                        break
                    try:
                        if run not in used:
                            used[run] = []
                            run.warm(budget, lock.since)
                        owed += run.round()
                        used[run].append(run.done - 1)
                    except (OSError, ValueError) as error:
                        run.error = error
                    if run.error or run.done == run.stops[half]:
                        queue.pop(0)
                after = os.getloadavg()[0]
            number = next(HOLDS)
            for run, rounds in used.items():
                run.holds.append({"id": number, "rounds": rounds, "waited_s": round(lock.waited, 3),
                                  "held_s": round(lock.held, 3), "load": load, "load_after": after})
            for run, name, out in owed:
                if not run.error:
                    try:
                        run.check(name, out)
                    except ValueError as error:
                        run.error = error
                out.unlink()
                Path(str(out) + ".err").unlink()
            queue = [r for r in queue if not r.error]
            for run in used:
                if not run.error and run.done == len(run.order) and run.state() != run.before:
                    run.error = ValueError(f"{run.case.name}: a program or an input changed while timing")
                if run.error or run.done == len(run.order):
                    yield run
            time.sleep(.02)  # A team already waiting in flock goes first.


def measure(ctx, cases, rounds, timeout=60, budget=BUDGET):
    """Verify every case, then time them together. Yields (case, row or error)."""
    ready = []
    for case in cases:
        quiet()
        try:
            run = Runner(ctx, case, timeout)
            run.verify()
            if rounds:
                run.plan(rounds)
                ready.append(run)
                continue
            found = {"case": case.name, "answers": run.answers(), "instructions": run.counts}
        except (OSError, ValueError) as error:
            found = error
        yield case, found
    for run in share(ready, budget):
        yield run.case, run.error or run.row()


def named_paths(ctx, case, argv):
    """Files and folders that a case reads, as far as its commands show."""
    named = {Path(a) for args in argv.values() for a in args[1:] if a.startswith(str(ctx.data))}
    return sorted(p for p in named | {Path(p) for p in case.inputs} | ({Path(case.stdin)} if case.stdin else set())
                  if p.exists() and p not in {Path(f) for f in case.fresh})


def identity(paths):
    """A cheap way to notice that a file was replaced or written."""
    found = {}
    for path in paths:
        info = path.stat()
        found[path] = (info.st_ino, info.st_size if path.is_file() else 0, info.st_mtime_ns if path.is_file() else 0)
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
            "modified": state.splitlines()[:50], "vela": text_of(Path(root) / "vela", "--version", cwd=root, env=env),
            "driver": driver(root, env)}


def driver(root, env=None):
    """Which compiler ./vela uses in this environment. The standalone one, written
    in Vela, names itself in the help and consists of the programs listed here."""
    env = os.environ if env is None else env
    text = text_of(Path(root) / "vela", "--help", cwd=root, env=env) or ""
    programs = sorted((Path(root) / ".build/darwin-arm64").glob("vela-*"))
    return {"setting": env.get("VELA_DRIVER", "default"), "stage": env.get("VELA_STAGE", "0"), "help": text.split("\n")[0],
            "programs": {p.name: digest(p) for p in programs if p.is_file()}}


def standalone(found):
    return found["setting"] in ("default", "self-hosted") and found["stage"] == "0" and found["help"].endswith("standalone compiler")


def performance_cores():
    """Upper bound for Vela's automatic worker count. With efficiency cores as well, all three
    languages took more CPU time and more wall time on small files."""
    return int(text_of("sysctl", "-n", "hw.perflevel0.physicalcpu") or os.cpu_count())


def host(ctx):
    def first(*argv):
        return (text_of(*argv, env=ctx.env) or "").split("\n")[0] or None
    return {"platform": platform.platform(), "macos": first("sw_vers", "-productVersion"),
            "cpu": first("sysctl", "-n", "machdep.cpu.brand_string"), "cores": os.cpu_count(),
            "fast_cores": performance_cores(),
            "power": first("pmset", "-g", "batt"), "priority": priority(),
            "tools": {"rustc": first("rustc", "-V"), "cargo": first("cargo", "-V"), "blood": first("blood", "--version"),
                      "clang": first("/usr/bin/clang", "--version"), "ripgrep": first("rg", "--version"),
                      "bsd grep": first("/usr/bin/grep", "--version"),
                      "libdeflate-gzip": first("/opt/homebrew/opt/libdeflate/bin/libdeflate-gzip", "-V"),
                      "gzip": first("/usr/bin/gzip", "--version"), "python": platform.python_version()}}


def priority():
    """How the system schedules this process. Every program started from here
    inherits all of it. zsh starts commands with & at nice 5."""
    found = {"nice": os.nice(0)}
    if DARWIN:
        classes = {0x21: "user interactive", 0x19: "user initiated", 0x15: "default", 0x11: "utility", 9: "background", 5: "maintenance"}
        disk = ("default", "important", "passive", "throttle", "utility", "standard")
        policy = libc.getiopolicy_np(0, 0)  # IOPOL_TYPE_DISK, IOPOL_SCOPE_PROCESS
        found.update(background=libc.getpriority(4, 0) == 1,  # PRIO_DARWIN_PROCESS
                     qos=classes.get(libc.qos_class_self(), "unspecified"), disk=disk[policy] if 0 <= policy < len(disk) else str(policy))
    return found


def held_back():
    """Why nothing should be timed from this process, or ""."""
    wrong = verdict.lowered(priority())
    return wrong and (f"this process has {wrong}, and so has every program it starts. That slows some programs more than others. "
                      "Start the run in the foreground or from bash. Before starting it with & from zsh, run: setopt nobgnice")


def homepage(part):
    """The folder bin or compiler that bench/homepage/build_blood.sh made, in this
    checkout or one around it. Without the search, a checkout in another place
    would silently get other inputs or lose a rival."""
    chosen = os.environ.get("BLOOD_HOMEPAGE_BIN")
    places = [Path(chosen).parent] if chosen else [p / ".build/homepage-blood" for p in (ROOT, *ROOT.parents)]
    return next((p / part for p in places if (p / part).is_dir()), None)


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
                stdin=new.stdin, fresh=new.fresh, inputs=new.inputs, stdout_only=new.stdout_only) if commands else None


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


def store(path, data):
    """Write a file whole or not at all. Use it for every input that a later run
    takes as it is when it exists, since a run can be stopped at any point. data
    is bytes, or parts of them in order."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_name(f".{path.name}.{os.getpid()}.partial")
    with partial.open("wb") as file:
        for part in (data,) if isinstance(data, (bytes, bytearray)) else data:
            file.write(part)
    partial.replace(path)


def write(path, report):
    store(path, (json.dumps(report, indent=1) + "\n").encode())


def begin(path, report):
    """Put an unfinished report in place before any work, so that a run which
    stops early cannot pass off an older file as its own. A finished report that
    was there moves to NAME.previous."""
    if path.exists():
        try:
            finished = json.loads(path.read_text()).get("complete", True)
        except (ValueError, AttributeError):
            finished = True  # not ours, so keep it
        if finished:
            path.replace(path.with_name(path.name + ".previous"))
    write(path, report)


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
    if args.check and args.json:
        parser.error("--check measures nothing to save")
    if reason := held_back():
        print(("warning: " if args.check else "not timing anything: ") + reason, file=sys.stderr)
        if not args.check:
            return 3
    ctx = Context(args.work, args.scale, only_vela=bool(args.paired))
    contexts = [ctx]
    if args.paired:
        contexts.insert(0, Context(args.work, args.scale, args.paired, "bin-old", True))
    # complete turns true in the last write. Every earlier one is a partial report.
    report = {"schema": 5, "complete": False, "planned": None, "family": 1, "rule": verdict.RULE, "scale": args.scale, "rounds": args.rounds, "passes": args.repeat,
              "paired": bool(args.paired), "checkouts": [checkout(c.root, c.env) for c in contexts],
              "host": host(ctx), "rows": [], "failures": [], "empty": []}
    saving = bool(args.json)
    if saving:
        begin(args.json, report)
    # Unwind when told to stop, which also ends the program being timed.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    picked = []
    for area in args.areas or sorted(p.stem for p in (HERE / "cases").glob("[a-z]*.py")):
        try:
            found = gather(area, contexts)
            picked += [(area, c) for c in found if not args.only or args.only in c.name]
            if not found:  # It waits for a function that this checkout lacks.
                print(f"no cases in {area} for this checkout", file=sys.stderr)
                report["empty"].append(area)
        except Exception as error:
            traceback.print_exc()
            report["failures"].append({"area": area, "error": str(error)[-2000:]})
    if not picked and not report["failures"]:
        parser.error("no case matches")
    if not args.check:
        report["family"] = sum(len(verdict.pairs(list(c.commands))) for _, c in picked) or 1
        report["planned"] = len(picked) * args.repeat
        if saving:
            write(args.json, report)
    for turn in range(args.repeat):
        for area, group in itertools.groupby(picked, key=lambda p: p[0]):
            for case, row in measure(ctx, [c for _, c in group], 0 if args.check else args.rounds, args.timeout):
                if isinstance(row, Exception):
                    print("FAIL", area, row, file=sys.stderr, flush=True)
                    report["failures"].append({"area": area, "case": case.name, "error": str(row)[-2000:]})
                elif args.check:
                    counts = ", ".join(f"{n} {c / 1e6:.1f}" for n, c in row["instructions"].items())
                    print("ok", case.name + (f"   M instructions: {counts}" if counts else ""), flush=True)
                else:
                    row.update(area=area, turn=turn)
                    report["rows"].append(verdict.judge(row, report["family"], report["host"]["cores"]))
                    verdict.show(row)
                    if saving:  # Keep finished cases if a later one fails.
                        write(args.json, report)
    if saving:
        report["complete"] = True
        write(args.json, report)
    if report["rows"]:
        verdict.summary(report)
    if report["failures"]:
        print(f"{len(report['failures'])} failed", file=sys.stderr)
        return 1
    return 2 if args.strict and not args.check and not verdict.strict(report) else 0


if __name__ == "__main__":
    sys.exit(main())
