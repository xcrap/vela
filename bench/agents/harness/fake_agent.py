"""Plays an agent from a script, printing the same events as `claude -p`.

Each step is a dictionary with one action: `write` files, `run` a command,
`abandon` a command that does not end, `detach` one that outlives the agent,
`probe` a path that must be unreadable, `leak` the token, `hang`, or `crash`. It
runs inside the sandbox and receives only what the script holds.
"""
import json
import os
import signal
import subprocess
import sys
import time


def emit(event):
    print(json.dumps(event), flush=True)


def usage(turn, output):
    return {"input_tokens": 10, "cache_creation_input_tokens": 200,
            "cache_read_input_tokens": 1000 * turn, "output_tokens": output}


def leak(token, name, text, build):
    """Put the token everywhere a run is saved from."""
    for part in (token[:5], token[5:]):
        emit({"type": "stream_event", "event": {
            "type": "content_block_delta", "delta": {"type": "text_delta", "text": part}}})
    with open(name, "a") as f:
        f.write(text.replace("TOKEN", token))
    subprocess.run(build + " " + token, shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("no event, " + token, flush=True)
    print("error, " + token, file=sys.stderr, flush=True)
    # An error message is cut at 500 characters, here in the middle of the token.
    emit({"type": "result", "subtype": "success", "is_error": True, "result": "x" * 492 + token})
    sys.exit(1)


def main():
    prompt = sys.stdin.read()
    with open(sys.argv[1]) as f:
        steps = json.load(f)
    emit({"type": "system", "subtype": "init", "model": "fake-model"})
    total = {"input_tokens": 0, "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0,
             "output_tokens": 0}
    notes = [f"token {os.environ.get('FAKE_TOKEN')}", f"prompt of {len(prompt)} characters"]
    for turn, step in enumerate([*steps, {}]):
        counts = usage(turn, 30 + turn)
        for key in total:
            total[key] += counts[key]
        emit({"type": "stream_event", "event": {
            "type": "message_start", "message": {"usage": dict(counts, output_tokens=1)}}})
        action = next(iter(step), None)
        tool = {"write": "Write", "run": "Bash", "probe": "Read"}.get(action)
        content = [{"type": "tool_use", "name": tool, "input": {}}] if tool else [
            {"type": "text", "text": "; ".join(notes)}]
        emit({"type": "assistant", "message": {"content": content}})
        emit({"type": "stream_event", "event": {
            "type": "message_delta", "usage": {"output_tokens": 30 + turn}}})
        if action == "write":
            for name, text in step["write"].items():
                if os.path.dirname(name):
                    os.makedirs(os.path.dirname(name), exist_ok=True)
                with open(name, "wb") as f:
                    f.write(bytes.fromhex(text))
        elif action == "run":
            done = subprocess.run(step["run"], shell=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            notes.append(f"exit {done.returncode}: {done.stdout.decode(errors='replace')[-300:]}")
        elif action == "abandon":
            command, seconds = step["abandon"]
            child = subprocess.Popen(command, shell=True, start_new_session=True, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
            time.sleep(seconds)
            notes.append("still running" if child.poll() is None else "ended early")
            os.killpg(child.pid, signal.SIGKILL)
        elif action == "detach":
            # A new session in another folder, optionally holding the agent's output.
            command, holds = step["detach"]
            quiet = None if holds else subprocess.DEVNULL
            command = [part.replace("$PWD", os.getcwd()) for part in command]
            subprocess.Popen(command, cwd="/", start_new_session=True, stdout=quiet, stderr=quiet)
            time.sleep(0.5)
        elif action == "leak":
            leak(os.environ["FAKE_TOKEN"], **step["leak"])
        elif action == "probe":
            for path in step["probe"]:
                try:
                    if os.path.isdir(path):
                        os.listdir(path)
                    else:
                        with open(path, "rb") as f:
                            f.read(1)
                    notes.append("READABLE " + path)
                except PermissionError:
                    notes.append("hidden " + path)
        elif action == "hang":
            time.sleep(3600)
        elif action == "crash":
            sys.exit(3)
        elif action == "limit":
            return emit({"type": "result", "subtype": "error_max_turns", "is_error": True, "usage": total})
    emit({"type": "result", "subtype": "success", "is_error": False, "usage": total,
          "total_cost_usd": 0.0, "modelUsage": {"fake-model": {"costBasis": "list"}},
          "result": "; ".join(notes)})


if __name__ == "__main__":
    main()
