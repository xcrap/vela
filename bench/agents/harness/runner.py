"""Run one agent on one task and score what it leaves behind."""
import json
import os
from pathlib import Path
import select
import shutil
import signal
import subprocess
import tempfile
import threading
import time

from . import prompt, sandbox
from .adapters import Usage
from .files import digest, redact, sources, write_tree
from .recorder import Recorder


# Limits for everything an agent starts, the same as for a build when scoring.
FILE_LIMIT, MEMORY_LIMIT = 1 << 30, 8 << 30
# Seconds an agent may take to exit after it reported its result.
LINGER = 10


def launch(adapter, command, project, env, fence, text, timeout, transcript, halt):
    """Feed the prompt to the agent and follow its output until it ends."""
    usage, noise, why, over = Usage(), [], [], threading.Event()
    with tempfile.TemporaryFile() as given, tempfile.TemporaryFile() as errors:
        given.write(text.encode())
        given.seek(0)
        child = subprocess.Popen(fence.wrap(command, FILE_LIMIT), cwd=project, env=env, stdin=given,
                                 stdout=subprocess.PIPE, stderr=errors, start_new_session=True)
        began, ended, said = time.time(), [], []

        def guard():
            """Stop the agent at a limit. Then end whatever it left running, even
            in another process group, and only then let the reader finish."""
            try:
                while child.poll() is None:
                    if time.time() - began > timeout:
                        why.append(("timeout", f"stopped after {timeout} seconds"))
                    elif halt.is_set():
                        why.append(("interrupted", "the batch was stopped"))
                    if usage.stopped and not said:
                        said.append(time.time())
                    if why or (said and time.time() - said[0] > LINGER):
                        break
                    fence.trim(MEMORY_LIMIT)
                    time.sleep(0.2)
                ended.append(time.time())
                end(child)
                fence.clear()
            except Exception as error:
                why.append(("harness_error", str(error)))
            finally:
                over.set()

        watcher = threading.Thread(target=guard, daemon=True)
        watcher.start()
        try:
            with open(transcript, "w", buffering=1) as saved:
                for raw in lines(child.stdout.fileno(), over):
                    # Nothing after this point sees a secret, whole or cut short.
                    now, line = time.time(), redact(raw.decode(errors="replace"), adapter.secrets)
                    try:
                        event = json.loads(line)
                    except ValueError:
                        noise.append(line)
                        saved.write(line)
                        continue
                    if isinstance(event, dict):
                        adapter.feed(usage, event, now)
                    if adapter.keep(event):
                        saved.write(line)
        except BaseException:
            end(child)  # Otherwise the guard would wait for the time limit.
            raise
        finally:
            watcher.join()
            child.stdout.close()
        errors.seek(0)
        noise.append(redact(errors.read(1 << 20).decode(errors="replace"), adapter.secrets))
    if why and (usage.stopped is None or why[0][0] == "harness_error"):
        usage.stopped, usage.error = why[0]
    elif usage.stopped is None:
        usage.stopped = "agent_error"
        usage.error = f"exit status {child.returncode} without a result"
    return usage, (ended or [time.time()])[0] - began, "".join(noise)[:1 << 16].strip()


def lines(pipe, over):
    """Lines from a pipe until it closes, or until everything that could write to
    it was stopped. A last piece without a line break is dropped if it was cut."""
    rest = b""
    while True:
        if not select.select([pipe], [], [], 0.2)[0]:
            if over.is_set():
                return
            continue
        data = os.read(pipe, 1 << 16)
        if not data:
            break
        *whole, rest = (rest + data).split(b"\n")
        for line in whole:
            yield line + b"\n"
    if rest and not over.is_set():
        yield rest


def end(child):
    """Stop the agent and its process group."""
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    child.wait()


def attempts(calls, versions, start, final):
    """Distinct program versions the agent compiled, oldest first, then the final one."""
    seen, found = {digest(start)}, []
    for number, call in enumerate((c for c in calls if c["compile"]), 1):
        if call["snapshot"] not in seen:
            seen.add(call["snapshot"])
            found.append((call["t"], number, versions[call["snapshot"]]))
    if digest(final) not in seen or not found:
        found.append((None, None, final))
    return found


def run(stage, scorer, task, lang, guide, adapter, timeout, out, mcp=False, halt=None):
    """Return the record of one run. `out` receives the evidence behind it."""
    out.mkdir(parents=True)
    root = Path(tempfile.mkdtemp(prefix="r-", dir=stage.root))
    project, home = root / "project", root / "home"
    for folder in (project, home):
        folder.mkdir()
    proxy = sandbox.Proxy(adapter.hosts)
    recorder = Recorder(project, lang, adapter.secrets, guide is not None)
    try:
        start = task.start(lang)
        write_tree(project, start)
        if guide is not None:
            (project / prompt.GUIDE_FILE).write_text(guide)
        stage.shims(lang, root / "bin", recorder.port)
        env = stage.env(lang, home)
        env["PATH"] = stage.path(lang, root / "bin")
        # A login shell reorders the PATH, so the shell's own files set it again.
        for name in (".zshenv", ".zprofile", ".zshrc"):
            (home / "shell" / name).write_text(f'export PATH="{env["PATH"]}"\n')
        env.update(HTTPS_PROXY=f"http://127.0.0.1:{proxy.port}", NO_PROXY="127.0.0.1,localhost")
        env.update(adapter.env(home))
        text = prompt.build(task, lang, guide is not None)
        (out / "prompt.md").write_text(text)
        fence = stage.fence(root / "agent.sb", lang, [root], adapter.readable(),
                            [proxy.port, recorder.port, *adapter.ports])
        servers = {"vela": stage.mcp(root / "mcp", project, recorder.port)} if mcp and lang == "vela" else None
        usage, elapsed, noise = launch(adapter, adapter.command(home, servers), project, env, fence, text,
                                       timeout, out / "transcript.jsonl", halt or threading.Event())
        calls = recorder.calls
        final = redact(sources(project, lang), adapter.secrets)
        record = measure(scorer, task, lang, start, final, calls, recorder.versions, usage)
        record.update(model=usage.model, stopped=usage.stopped, error=usage.error,
                      elapsed_seconds=round(elapsed, 2), refused_hosts=sorted(set(proxy.refused)))
        write_tree(out / "final", final)
        (out / "calls.jsonl").write_text("".join(json.dumps(c) + "\n" for c in calls))
        if noise:
            (out / "agent-output.txt").write_text(noise)
        return redact(record, adapter.secrets)
    finally:
        proxy.close()
        recorder.close()
        shutil.rmtree(root, ignore_errors=True)


def measure(scorer, task, lang, start, final, calls, versions, usage):
    tried = attempts(calls, versions, start, final)
    first = scorer.score(task, lang, tried[0][2])
    result = scorer.score(task, lang, final)
    compiles = [c for c in calls if c["compile"]]
    solved = None
    for t, number, files in tried:
        if scorer.score(task, lang, files)["pass"]:
            solved = usage.until(t if t is not None else float("inf"))
            solved["compiles"] = number if number is not None else len(compiles)
            break
    counts = usage.tokens()
    return {
        "first_pass": first["pass"], "final_pass": result["pass"], "score": result,
        "first_score": {k: first[k] for k in ("build", "passed", "total")},
        "turns": len(usage.messages), "tool_calls": sum(usage.tools.values()), "tools": usage.tools,
        "input_tokens": counts["input"] + counts["cache_write"] + counts["cache_read"],
        "uncached_input_tokens": counts["input"] + counts["cache_write"],
        "output_tokens": counts["output"], "token_detail": counts,
        "cost_usd": usage.cost_usd, "cost_basis": usage.cost_basis,
        "compiles": len(compiles), "failed_compiles": sum(c["exit"] not in (0, None) for c in compiles),
        "unfinished_compiles": sum(c["exit"] is None for c in compiles),
        "help_calls": len(calls) - len(compiles), "versions_tried": len(tried), "solved_at": solved,
    }
