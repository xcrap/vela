"""Find a foreground launch on a macOS runner. Never change the timing rules."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import harness
import verdict


def probe():
    """Check the parent and a program started exactly as a sample would be."""
    script = "import sys,json; sys.path.insert(0,sys.argv[1]); import harness; print(json.dumps(harness.priority()))"
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "probe"
        result = harness.sample([sys.executable, "-B", "-c", script, str(harness.HERE)], dict(os.environ), path)
        if result["status"]:
            raise RuntimeError("could not check child scheduling")
        return [harness.priority(), json.loads(path.read_bytes())]


def launch():
    # taskpolicy changes only this invocation and its children. The runner
    # service and other jobs retain their settings.
    prefixes = [[]]
    if harness.DARWIN:
        prefixes += [["taskpolicy", "-d", "default"], ["taskpolicy", "-B"],
                     ["taskpolicy", "-B", "-d", "default"], ["taskpolicy", "-d", "0"],
                     ["taskpolicy", "-a", "-d", "0"]]
    for prefix in prefixes:
        child = subprocess.run([*prefix, sys.executable, "-B", __file__, "--probe"], capture_output=True, text=True)
        if child.returncode:
            print(f"::notice::Priority check with {prefix} failed: {child.stderr.strip()[:160]}", file=sys.stderr)
            continue
        states = json.loads(child.stdout)
        print(f"::notice::Priority check with {prefix} (parent, child) {states}", file=sys.stderr)
        if len(states) == 2 and all(not verdict.lowered(state) for state in states):
            return prefix
    raise SystemExit("::error::No foreground launch available. No timing samples collected.")


if __name__ == "__main__":
    if sys.argv[1:] == ["--probe"]:
        print(json.dumps(probe()))
    else:
        command = [*launch(), sys.executable, "-B", str(harness.HERE / "harness.py"), *sys.argv[1:]]
        os.execvp(command[0], command)
