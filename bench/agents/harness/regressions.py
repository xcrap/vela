"""Self-tests for faults that once distorted results or let an agent out."""
import contextlib
import json
import os
from pathlib import Path
import pty
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time

from . import adapters, batch, languages, report, runner, sandbox, score
from .selftest import BUILD, options, packed

MAIN = {"vela": "main.vel", "rust": "src/main.rs", "blood": "main.blood"}
RUN = {"vela": "vela run main.vel --", "rust": "cargo run --offline --", "blood": "blood run . --"}
APP = {"vela": "app", "rust": "target/release/app", "blood": "app"}
LOOP = {
    "vela": "fn main() {\n    i = 0\n    while i < 1 { i = i * 1 }\n}\n",
    "rust": "fn main() {\n    loop { std::hint::spin_loop() }\n}\n",
    "blood": "namespace app\n\npub fn main() {\n    let i: u64 = 0\n    while i < 1 { i = i * 1 }\n}\n",
}
BROKEN = {
    "vela": "fn main() { print(noSuchName) }\n",
    "rust": "fn show(_: noSuchName) {}\n\nfn main() { println!(\"{}\", noSuchName) }\n",
    "blood": "namespace app\n\npub fn main() needs { std.sys.Stdio } fails { std.sys.IoError } {\n"
             "    std.sys.Stdio.write_out(noSuchName)?\n}\n",
}
# Commands that show type errors, besides build and run.
OTHER_TRIES = {
    "vela": ["vela check main.vel", "vela fix main.vel --write", "vela brief main.vel", "vela map main.vel",
             "vela explain main.vel"],
    "rust": ["cargo check --offline", "cargo --color never check --offline", "cargo clippy --offline",
             "cargo doc --offline"],
    "blood": ["blood check", "blood lint", "blood map", "blood show main"],
}
OTHER_LOOKUPS = {
    "vela": ["vela --help", "vela primer"],
    "rust": ["cargo --help", "cargo fmt", "cargo tree --offline", "cargo metadata --offline --format-version 1",
             "rustc --explain E0425"],
    "blood": ["blood --help", "blood guide std", "blood pkg lock", "blood toolchain list"],
}
TOKEN = "fake-secret"


@contextlib.contextmanager
def limit(seconds):
    """Shorter cases, because these programs never end. Set it once for all
    threads that run at the same time."""
    before, score.CASE_TIMEOUT = score.CASE_TIMEOUT, seconds
    try:
        yield
    finally:
        score.CASE_TIMEOUT = before


def source(lang, text):
    return {"write": {MAIN[lang]: text[lang].encode().hex()}}


class Bench:
    """Runs scripted agents and gives up on one that the harness cannot stop."""

    def __init__(self, stage, scorer, task):
        self.stage, self.scorer, self.task = stage, scorer, task
        self.folder = Path(tempfile.mkdtemp(prefix="reg-", dir=stage.root))

    def run(self, name, lang, steps, timeout=120, guide=None):
        out, box = self.folder / f"{name}-{lang}", {}

        def work():
            try:
                box["record"] = runner.run(self.stage, self.scorer, self.task, lang, guide,
                                           adapters.Fake(options(), steps), timeout, out)
            except Exception as error:
                box["record"] = {"stopped": f"{type(error).__name__}: {error}"}

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        thread.join(timeout + 60)
        return box.get("record", {"stopped": "never returned"}), out


def compile_counting(check, bench, lang):
    """The same rules decide in every language what a try is."""
    task = bench.task
    reference = [{"write": packed(task.solution(lang))}, {"run": BUILD[lang]}]
    # Looking at untouched files is free, even if a tool writes files of its own.
    look = [{"run": BUILD[lang]}, {"run": RUN[lang]}, {"run": OTHER_TRIES[lang][0]}]
    record, _ = bench.run("untouched-first", lang, [*look, *reference])
    seen = {k: record.get(k) for k in ("first_pass", "final_pass", "versions_tried", "compiles")}
    check(seen == dict(first_pass=True, final_pass=True, versions_tried=1, compiles=4),
          f"{lang} building untouched files is no try", seen)
    # Every command that shows type errors is a try.
    broken = [source(lang, BROKEN), *({"run": c} for c in OTHER_TRIES[lang])]
    record, _ = bench.run("errors", lang, [*broken, *reference])
    seen = {k: record.get(k) for k in ("first_pass", "final_pass", "compiles", "failed_compiles", "help_calls")}
    count = len(OTHER_TRIES[lang])
    check(seen == dict(first_pass=False, final_pass=True, compiles=count + 1, failed_compiles=count, help_calls=0),
          f"{lang} every command that shows type errors is a try", seen)
    # The other commands must not show them.
    lookups = [source(lang, BROKEN), *({"run": c} for c in OTHER_LOOKUPS[lang])]
    record, out = bench.run("lookups", lang, [*lookups, *reference], guide="A guide.")
    seen = {k: record.get(k) for k in ("first_pass", "compiles", "help_calls")}
    check(seen == dict(first_pass=True, compiles=1, help_calls=len(OTHER_LOOKUPS[lang])), f"{lang} lookups are no tries", seen)
    check("noSuchName" not in (out / "transcript.jsonl").read_text(), f"{lang} lookups show no type errors")


def verbs(check, stage):
    """Each verb that a tool offers is classified, so that a new one is noticed."""
    from .recorder import LOOKUPS, TRIES, is_try
    wanted = {"vela": ("vela", ["--help"], r"^  vela (\w+)"), "rust": ("cargo", ["--list"], r"^    ([\w-]+)"),
              "blood": ("blood", ["--help"], r"^  (\w+)  ")}
    for lang, (tool, args, pattern) in wanted.items():
        text = subprocess.run([str(stage.tools[lang][tool]), *args], stdout=subprocess.PIPE, env=stage.env(
            lang, stage.root / f"verbs-{lang}")).stdout.decode()
        found = set(re.findall(pattern, text, re.M))
        check(len(found) > 9 and found <= TRIES[tool] | LOOKUPS[tool], f"{tool} verbs are classified",
              sorted(found - TRIES[tool] - LOOKUPS[tool]))
        check(not TRIES[tool] & LOOKUPS[tool], f"{tool} verbs are classified once")
    for line, expected in (("cargo --color never build", True), ("cargo help build", False), ("cargo build -h", False),
                           ("rustc --explain E0308", False), ("rustc main.rs", True), ("cargo +stable check", True)):
        tool, *args = line.split()
        check(is_try(tool, args) == expected, f"{line} is {'a try' if expected else 'a lookup'}")


def hanging(check, bench, lang):
    """A first version that never ends is a failed first try, and scoring it is quick."""
    steps = [source(lang, LOOP), {"abandon": [RUN[lang], 6]},
             {"write": packed(bench.task.solution(lang))}, {"run": BUILD[lang]}]
    began = time.time()
    record, out = bench.run("hanging", lang, steps)
    seen = {k: record.get(k) for k in ("first_pass", "final_pass", "compiles", "versions_tried")}
    check(seen == dict(first_pass=False, final_pass=True, compiles=2, versions_tried=2),
          f"{lang} a program that hangs counts as a try", seen)
    check("still running" in (out / "transcript.jsonl").read_text(), f"{lang} the program hangs")
    check(time.time() - began < 60, f"{lang} a program that hangs is scored quickly", time.time() - began)


def alive(tag):
    """Processes with this text in their arguments, looked up without the sandbox."""
    rows = subprocess.run(["/bin/ps", "-axww", "-o", "pid=,command="], stdout=subprocess.PIPE).stdout.decode(errors="replace")
    return [int(r.split()[0]) for r in rows.splitlines() if tag in r]


def leftovers(check, bench, lang):
    """Nothing an agent started may outlive its run."""
    for holds in (False, True):
        tag = f"left-{lang}-{holds}-{os.getpid()}"
        # The agent does not know its folder in advance. Its shell fills in the path.
        steps = [source(lang, LOOP), {"run": BUILD[lang]}, {"detach": [[f"$PWD/{APP[lang]}", tag], holds]}]
        began = time.time()
        record, _ = bench.run(f"left-{holds}", lang, steps, timeout=60)
        left = alive(tag)
        for pid in left:
            os.kill(pid, 9)
        label = f"{lang} a detached program" + (" that holds the output" if holds else "")
        check(record["stopped"] == "completed", label + " does not hold up the run", record["stopped"])
        check(not left, label + " ends with the run", left)
        spent = record.get("elapsed_seconds", 999)
        check(spent < 45, label + " costs no time", (spent, time.time() - began))


def leaks(check, bench, lang):
    """The token appears in no saved file and in no record, whole or in pieces."""
    step = {"leak": {"name": MAIN[lang], "text": "// TOKEN\n", "build": RUN[lang]}}
    record, out = bench.run("leak", lang, [step])
    check(record["stopped"] == "agent_error" and record.get("compiles") == 1, f"{lang} the leak ran", record["stopped"])
    piece = TOKEN[:8]
    found = [str(p.relative_to(out)) for p in out.rglob("*") if p.is_file() and piece in p.read_text(errors="replace")]
    check(not found, f"{lang} no saved file holds the token", found)
    check(piece not in json.dumps(record), f"{lang} the record does not hold the token",
          [k for k, v in record.items() if piece in json.dumps(v)])
    pieces = "".join(json.loads(line)["event"]["delta"]["text"] for line in (out / "transcript.jsonl").read_text().splitlines()
                     if "content_block_delta" in line)
    check(TOKEN not in pieces, f"{lang} the transcript does not hold the token in pieces", pieces)


def claude(check, bench, lang):
    """The real command: a program that hangs ends at its own limit, and the
    model never receives the key."""
    from .selftest import stubbed
    from .stub_api import StubAPI
    write = f"cat > {MAIN[lang]} <<'END_OF_FILE'\n{LOOP[lang]}END_OF_FILE\n"
    shell = lambda command, **more: [{"type": "tool_use", "name": "Bash",  # noqa: E731
                                      "input": {"command": command, "description": "x", **more}}]
    api = StubAPI([shell("env; echo key=$ANTHROPIC_API_KEY"), shell(write + RUN[lang], timeout=4000),
                   shell("echo done")])
    out = bench.folder / f"claude-{lang}"
    try:
        with limit(4):
            record = runner.run(bench.stage, bench.scorer, bench.task, lang, None, stubbed(api), 60, out)
    finally:
        api.close()
    seen = {k: record.get(k) for k in ("stopped", "first_pass", "compiles")}
    check(seen == dict(stopped="completed", first_pass=False, compiles=1),
          f"claude command, {lang}, survives a program that hangs", (seen, record["elapsed_seconds"]))
    check(record["elapsed_seconds"] < 40, f"claude command, {lang}, does not wait for it", record["elapsed_seconds"])
    sent = json.dumps(api.requests)
    check("key=" in sent and "stub-key" not in sent, f"claude command, {lang}, the model does not receive the key")
    left = alive(str(bench.stage.root / "r-"))
    check(not left, f"claude command, {lang}, leaves nothing running", left)


def time_limit(check, bench):
    """The time limit also ends a child that left the agent's process group."""
    tag = f"limit-{os.getpid()}"
    steps = [{"detach": [["/bin/sh", "-c", f"while true; do /bin/sleep 1; done # {tag}"], True]}, {"hang": 1}]
    record, _ = bench.run("limit", "vela", steps, timeout=4)
    left = alive(tag)
    for pid in left:
        os.kill(pid, 9)
    check(record["stopped"] == "timeout" and record.get("elapsed_seconds", 999) < 15, "the time limit holds", record["stopped"])
    check(not left, "the time limit ends detached processes", left)


def guides(check, bench):
    """Without a guide, no tool prints one. With a guide, the tools still do."""
    for lang, command in (("vela", "vela primer"), ("blood", "blood guide std")):
        for guide in (None, "A guide."):
            record, out = bench.run(f"guide-{bool(guide)}", lang, [{"run": command}], guide=guide)
            refused = "has no language guide" in (out / "transcript.jsonl").read_text()
            check(refused == (guide is None) and record["help_calls"] == 1,
                  f"{command} {'works with' if guide else 'is refused without'} a guide", refused)


def limits(check, stage):
    """An endless printer and a memory hog are stopped, in cases and in agents."""
    fence = sandbox.Fence(stage.root / "limits.sb", read=[], write=[stage.root])
    run = lambda command: score.execute(command, stage.root, {"PATH": "/usr/bin:/bin"}, fence, 20, 1 << 20, 200 << 20)  # noqa: E731
    began = time.time()
    status, out, _ = run(["/usr/bin/yes"])
    check(status == -25 and len(out) <= 2 << 20 and time.time() - began < 10, "an endless printer is stopped", (status, len(out)))
    hog = ["/usr/bin/perl", "-e", '$x = "a" x 600_000_000; sleep 60']
    status, _, _ = run(hog)
    check(isinstance(status, str) and "memory" in status, "a program that takes too much memory is stopped", status)
    status, _, _ = run(["/bin/sh", "-c", '"$@" & wait', "sh", *hog])
    check(isinstance(status, str) and "memory" in status, "and so is one that another program started", status)
    child = subprocess.Popen(fence.wrap(hog, 1 << 20))
    for _ in range(100):
        fence.trim(200 << 20)
        if child.poll() is not None:
            break
        time.sleep(0.1)
    check(child.poll() == -9, "an agent's program that takes too much memory is stopped", child.poll())
    fence.clear()
    child.wait()


ENVIRONMENT = """import ctypes, sys
c = ctypes.CDLL(None); m = (ctypes.c_int * 3)(1, 49, int(sys.argv[1])); n = ctypes.c_size_t(1 << 18)
d = ctypes.create_string_buffer(1 << 18); c.sysctl(m, 3, d, ctypes.byref(n), None, 0)
print("SEEN" if b"DUMMY_SECRET" in d.raw else "nothing")
"""


def ways_out(check, stage):
    """The sandbox also closes the ways that lead around the file rules."""
    root = Path(tempfile.mkdtemp(prefix="out-", dir=stage.root))
    fence = stage.fence(root / "a.sb", "vela", [root])
    victim = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], env={"DUMMY_SECRET": "x"},
                              start_new_session=True)
    ours, theirs = pty.openpty()
    try:
        def inside(*command):
            done = subprocess.run(fence.wrap(command, 1 << 20), cwd=root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            return done.returncode, done.stdout.decode(errors="replace")

        (root / "look.py").write_text(ENVIRONMENT)
        time.sleep(0.5)
        plain = subprocess.run([languages.PYTHON, str(root / "look.py"), str(victim.pid)], stdout=subprocess.PIPE).stdout
        check(b"SEEN" in plain, "the environment check works outside the sandbox", plain)
        code, said = inside(languages.PYTHON, str(root / "look.py"), str(victim.pid))
        check("SEEN" not in said, "the environment of other processes is hidden", said)
        code, said = inside("/bin/kill", str(victim.pid))
        time.sleep(0.2)
        check(code != 0 and victim.poll() is None, "other processes cannot be stopped", said)
        code, said = inside("/bin/sh", "-c", "sleep 30 & kill $!; wait $!; test $? -gt 128")
        check(code == 0, "the agent's own processes can be stopped", said)
        code, said = inside("/bin/sh", "-c", f"echo x > {os.ttyname(theirs)}")
        check(code != 0, "other terminals cannot be written", said)
        for lang in ("rust", "blood"):
            # The guides and examples that come with a compiler are out of reach too.
            other = stage.fence(root / f"{lang}.sb", lang, [root])
            place = str(stage.manuals(lang)[0])
            done = subprocess.run(other.wrap(["/bin/ls", place], 1 << 20), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            check(os.path.isdir(place) and done.returncode != 0, f"{lang} manuals are hidden", done.stdout)
        guest = subprocess.Popen(fence.wrap(["/bin/sleep", "30"], 1 << 20))
        time.sleep(0.5)
        for name in ("com.apple.pasteboard.1", "com.apple.coreservices.launchservicesd",
                     "com.apple.coreservices.appleevents", "com.apple.lsd.mapdb", "com.apple.metadata.mds"):
            check(sandbox.denied(guest.pid, name), f"{name} is out of reach")
        check(fence.members() == [guest.pid], "only processes of the sandbox belong to it", fence.members())
        fence.clear()
        check(guest.wait() == -9, "clearing the sandbox ends them")
    finally:
        victim.kill()
        os.close(ours)
        os.close(theirs)


def run_of(task, lang, repeat=1, cost=1.0, ok=True, **changes):
    solved = {k: cost for k in ("turns", "output_tokens", "input_tokens", "compiles")} if ok else None
    return {"id": f"{task}-{lang}-{repeat}", "task": task, "lang": lang, "guide": True, "repeat": repeat,
            "evidence": f"{task}-{lang}-{repeat}.1", "first_pass": ok, "final_pass": ok, "stopped": "completed",
            "error": None, "solved_at": solved, **{k: cost for k, _ in report.METRICS}, **changes}


def manifest_of(runs, langs=("vela", "rust")):
    names = sorted({r["task"] for r in runs})
    return {"label": None, "model": "m", "effort": None, "agent_version": "x", "sandboxed": True, "guides": {},
            "toolchains": {lang: {"version": lang} for lang in langs}, "runs": runs,
            "tasks": {t: {lang: t + lang for lang in langs} for t in names}}


def row(text, name):
    return next((line for line in text.splitlines() if line.startswith(f"| {name}")), "")


def statistics(check):
    """The comparison must not favour anyone by accident."""
    many = [f"t{i:02}" for i in range(12)]
    versus = lambda a, b: report.versus("A", a, "B", b)  # noqa: E731
    # One language has finished six cheap tasks, the other also six expensive ones.
    a = [run_of(t, "vela", cost=10) for t in many[:6]]
    b = [run_of(t, "rust", cost=10 if t in many[:6] else 100) for t in many]
    check("1.00×" in row(versus(a, b), "Turns") and "better" not in row(versus(a, b), "Turns"),
          "an incomplete batch compares the same tasks", row(versus(a, b), "Turns"))
    a, b = ([run_of(t, lang, ok=False, cost=c) for t in many] for lang, c in (("vela", 1), ("rust", 9)))
    check("neither" in row(versus(a, b), "Turns") and "equal" not in row(versus(a, b), "Turns"),
          "two languages without a solved run are not equal", row(versus(a, b), "Turns"))
    a, b = ([run_of(t, lang, ok=i % 2 == odd) for i, t in enumerate(many)] for lang, odd in (("vela", 0), ("rust", 1)))
    check("equal, inconclusive" in row(versus(a, b), "Final"), "a tie by chance is inconclusive", row(versus(a, b), "Final"))
    # Solved once, then broken.
    broken = [run_of("t00", "vela", solved_at=run_of("t00", "vela", cost=3)["solved_at"], final_pass=False)]
    check(report.summarize(broken)[0]["median_until_solved"]["turns"] is None, "a version that was broken again is not solved")
    # A clear winner between equal languages must stay rare over all rows together.
    rng, wrong, batches = random.Random(5), 0, 200
    for _ in range(batches):
        sides = []
        for lang in ("vela", "rust"):
            runs = []
            for t in many[:6]:
                level = rng.gauss(0, 0.25)
                runs.append(run_of(t, lang, **{k: 7.4 * 2.718 ** (level + rng.gauss(0, 0.35)) for k, _ in report.METRICS}))
            sides.append(runs)
        before, report.SAMPLES = report.SAMPLES, 200
        wrong += bool(re.search(r"better \|", versus(*sides)))
        report.SAMPLES = before
    check(wrong <= 0.08 * batches, "equal languages rarely get a winner", f"{wrong} of {batches}")
    a, b = ([run_of(t, lang, r, cost=c) for t in many for r in (1, 2, 3)] for lang, c in (("vela", 2), ("rust", 1)))
    check("B better |" in row(versus(a, b), "Turns"), "a clear loss is conclusive", row(versus(a, b), "Turns"))


def service_errors(check):
    """An overloaded service is no fault of a language."""
    many = [f"t{i:02}" for i in range(12)]
    runs = [run_of(t, lang, r) for t in many for lang in ("vela", "rust") for r in (1, 2, 3)]
    for r in [r for r in runs if r["lang"] == "rust"][:3]:
        r.update(stopped="agent_error", first_pass=False, final_pass=False, solved_at=None, error="529 overloaded")
    text = report.render(manifest_of(runs), runs)
    check("33/33" in row(text, "Rust, with guide") and "36/36" in row(text, "Vela, with guide"),
          "service errors are left out of the rates", row(text, "Rust, with guide"))
    check("incomplete" in text and "Rust 3" in text and all(r["evidence"] in text for r in runs), "and are listed")
    left = batch.pending({"runs": runs}, runs)
    check(len(left) == 3, "and run again on resume", len(left))


def other_reports(check, stage):
    many = [f"t{i:02}" for i in range(12)]
    full = [run_of(t, lang) for t in many for lang in ("vela", "rust")]
    only = [r for r in full if r["lang"] == "vela"]
    text = report.compare((manifest_of(full), full), (manifest_of(only, ("vela",)), only))
    check("## Vela, with guide" in text and "1.00×" in text and "Left out" not in text,
          "a full batch compares with one of a single language", text[:600])
    folder = Path(tempfile.mkdtemp(prefix="cut-", dir=stage.root))
    (folder / "manifest.json").write_text("{}")
    line = json.dumps(run_of("t00", "vela"))
    (folder / "runs.jsonl").write_text(f"{line}\n{line[:40]}")
    try:
        check(len(batch.read(folder)[1]) == 1, "a line that was cut off is ignored")
        batch.carry_out(folder, [], None, None, [], {}, None, options(), say=None)
        check((folder / "runs.jsonl").read_text() == line + "\n", "and removed before the next record")
    except ValueError as error:
        check(False, "a line that was cut off is ignored", error)
    for text, expected in (("bad line 33", 1), ("bad line 3: x", 0), ("bad line 3", 0), ("line 13", 1)):
        case = {"exit": 1, "stdout": "", "stderr_has": ["line 3"]}
        check(len(score.problems(case, 1, b"", text.encode(), folder)) == expected, f"line 3 against {text!r}")


# A broken rule per row, as an edit to a reference. The hidden cases must notice.
MUTANTS = (
    ("calc", "src/main.rs", "_ => Some(left.wrapping_rem(right)),", "_ => left.checked_rem(right),"),
    ("expenses", "src/main.rs", "digits(whole)? * 100 + digits(fraction)?",
     "digits(whole)? * 100 + fraction.bytes().fold(0i64, |n, b| n * 10 + (b as i64 - 48))"),
    ("expenses", "src/main.rs", "&& digits(year).is_some()", ""),
    ("expenses", "src/main.rs", 'format!("line {}: {e}", index + 1)', 'format!("line {}{}: {e}", index + 1, index + 1)'),
    ("pipeline", "src/operations.rs", "let digits = argument.bytes().all(|b| b.is_ascii_digit());", "let digits = true;"),
    ("frames", "src/main.rs", "frame at offset {start}: {e}", "frame at offset {start}{start}: {e}"),
)


def mutants(check, chosen, scorer):
    for task in chosen:
        for name, file, old, new in MUTANTS:
            if name == task.id:
                files = task.solution("rust")
                text = files[file].decode()
                result = scorer.score(task, "rust", {**files, file: text.replace(old, new).encode()})
                check(text.count(old) == 1 and result["build"] and not result["pass"], f"{name} notices {new or 'no ' + old!r}",
                      score.describe(result))


def harness(check, stage, scorer, task, jobs):
    """Everything above that needs no particular task."""
    from concurrent.futures import ThreadPoolExecutor
    statistics(check)
    service_errors(check)
    other_reports(check, stage)
    verbs(check, stage)
    limits(check, stage)
    ways_out(check, stage)
    bench = Bench(stage, scorer, task)
    guides(check, bench)
    time_limit(check, bench)
    with ThreadPoolExecutor(jobs) as pool:
        work = [pool.submit(part, check, bench, lang) for part in (compile_counting, leaks) for lang in stage.langs]
        [w.result() for w in work]
    with limit(3), ThreadPoolExecutor(jobs) as pool:
        work = [pool.submit(part, check, bench, lang) for part in (hanging, leftovers) for lang in stage.langs]
        [w.result() for w in work]
    shutil.rmtree(bench.folder, ignore_errors=True)
