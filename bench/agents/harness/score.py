"""Build a submission with the untouched toolchain and run the hidden cases."""
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import tempfile
import time

from . import languages, sandbox
from .files import digest, write_tree
from .tasks import content

BUILD_TIMEOUT, BUILD_FILE, BUILD_MEMORY = 180, 1 << 30, 8 << 30
CASE_TIMEOUT, CASE_FILE, CASE_MEMORY = 10, 64 << 20, 2 << 30
# A program that hangs would otherwise use the full time in every case.
MAX_STOPPED = 3
LIMIT = 1 << 20


def execute(command, cwd, env, fence, timeout, file_limit, memory):
    """Run a command, bounding its time, memory and output. The status is a
    sentence if the command had to be stopped."""
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        child = subprocess.Popen(fence.wrap(command, file_limit), cwd=cwd, env=env, stdin=subprocess.DEVNULL,
                                 stdout=out, stderr=err, start_new_session=True)
        try:
            status = watch(child, fence, timeout, memory)
        finally:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
            child.wait()
            fence.clear()
        out.seek(0)
        err.seek(0)
        return status, out.read(LIMIT), err.read(LIMIT)


def watch(child, fence, timeout, memory):
    """Wait for a command. The status is a sentence if it broke a limit."""
    end, looked, pause = time.monotonic() + timeout, time.monotonic(), 0.0005
    while child.poll() is None:
        now = time.monotonic()
        if now > end:
            return f"stopped after {timeout} seconds"
        over = sandbox.footprint(child.pid) > memory
        if not over and now - looked > 0.25:
            # A compiler driver starts others. Finding them takes some milliseconds.
            over, looked = fence.trim(memory) > 0, now
        if over:
            return f"stopped at {memory >> 20} MB of memory"
        time.sleep(pause)
        pause = min(pause * 1.5, 0.02)
    return child.returncode


def mentions(stderr, part):
    """Whether a message contains this text. `line 3` is not part of `line 33`."""
    before, after = r"(?<!\d)" * part[0].isdigit(), r"(?!\d)" * part[-1].isdigit()
    return re.search((before + re.escape(part) + after).encode(), stderr) is not None


def problems(case, status, stdout, stderr, folder):
    """Every way this result differs from the expected one."""
    if isinstance(status, str):
        return [status]
    found = []
    if status != case["exit"]:
        found.append(f"exit status {status}, expected {case['exit']}")
    expected = content(case["stdout"])
    if stdout != expected:
        found.append(f"stdout {stdout[:400]!r}, expected {expected[:400]!r}")
    if case["exit"] and not stderr.strip():
        found.append("a failure must explain itself on stderr")
    for part in case.get("stderr_has", []):
        if not mentions(stderr, part):
            found.append(f"stderr {stderr[:200]!r} does not mention {part!r}")
    for name, spec in case.get("after", {}).items():
        path = folder / name
        data = path.read_bytes() if path.is_file() else None
        if data != content(spec):
            found.append(f"file {name} holds {data and data[:300]!r}, expected {content(spec)[:300]!r}")
    for name in case.get("absent", []):
        if (folder / name).exists():
            found.append(f"file {name} must not exist")
    return found


class Scorer:
    def __init__(self, stage):
        self.stage, self.cache = stage, {}

    def score(self, task, lang, files):
        key = (task.id, lang, digest(files))
        if key not in self.cache:
            self.cache[key] = self.fresh(task, lang, files)
        return self.cache[key]

    def fresh(self, task, lang, files):
        root = Path(tempfile.mkdtemp(prefix="score-", dir=self.stage.root))
        try:
            return self.measure(task, lang, files, root)
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def measure(self, task, lang, files, root):
        project = root / "project"
        project.mkdir()
        write_tree(project, files)
        env = self.stage.env(lang, root / "home")
        name, *args = languages.BUILD[lang]
        fence = self.stage.fence(root / "build.sb", lang, [root])
        began = time.time()
        status, out, err = execute([str(self.stage.tools[lang][name]), *args], project, env, fence,
                                   BUILD_TIMEOUT, BUILD_FILE, BUILD_MEMORY)
        exe = project / languages.OUTPUT[lang]
        result = {"pass": False, "build": status == 0 and exe.is_file(),
                  "build_seconds": round(time.time() - began, 3),
                  "passed": 0, "total": len(task.cases), "failures": []}
        if not result["build"]:
            result["build_output"] = ((out + err).decode(errors="replace")
                                      + (status if isinstance(status, str) else ""))[-4000:]
            return result
        stopped = 0
        for index, case in enumerate(task.cases):
            if stopped == MAX_STOPPED:
                result["failures"].append({"case": case["name"], "problems": [f"not run after {stopped} stopped cases"]})
                continue
            folder = root / f"case-{index}"
            folder.mkdir()
            for extra in case.get("dirs", []):
                (folder / extra).mkdir(parents=True)
            write_tree(folder, {k: content(v) for k, v in case.get("files", {}).items()})
            fence = self.stage.fence(root / "case.sb", lang, [folder], read=[exe])
            status, out, err = execute(
                [str(exe), *case.get("args", [])], folder,
                {"PATH": languages.SYSTEM_PATH, "HOME": str(folder), "TMPDIR": str(folder),
                 "LANG": "en_US.UTF-8"}, fence, CASE_TIMEOUT, CASE_FILE, CASE_MEMORY)
            stopped += isinstance(status, str)
            wrong = problems(case, status, out, err, folder)
            if wrong:
                result["failures"].append({"case": case["name"], "problems": wrong})
            else:
                result["passed"] += 1
        result["pass"] = not result["failures"]
        return result


def describe(result):
    if not result["build"]:
        return "does not build: " + result["build_output"].strip()[:600]
    if result["pass"]:
        return f"passes {result['total']} of {result['total']} cases"
    lines = [f"passes {result['passed']} of {result['total']} cases"]
    for failure in result["failures"]:
        lines += [f"  {failure['case']}: {p}" for p in failure["problems"]]
    return "\n".join(lines)
