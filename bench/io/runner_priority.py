"""Find a foreground launch on a macOS runner. Never change the timing rules."""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import tempfile
import time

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


def foreground():
    states = probe()
    print(f"::notice::Priority check (parent, child) {states}", file=sys.stderr, flush=True)
    return len(states) == 2 and all(not verdict.lowered(state) for state in states)


def normal_priority():
    # The hosted runner gives its children nice -10 and utility QoS. Give
    # up the nice boost in this process only. Neither setting is a timing exemption.
    if os.nice(0) < 0:
        try:
            os.setpriority(os.PRIO_PROCESS, 0, 0)
        except OSError as error:
            print(f"::notice::Cannot reset nice: {error}", file=sys.stderr)
    if harness.priority().get("qos") == "utility":
        harness.libc.pthread_set_qos_class_self_np(0x15, 0)  # QOS_CLASS_DEFAULT


def interactive(folder):
    """Run once in the runner user's interactive session, outside the service's
    inherited QoS clamp. No installation or privileged operations."""
    label = "org.vela.io." + folder.name
    config = folder / "job.plist"
    errors = folder / "errors"
    status = folder / "status"
    config.write_bytes(plistlib.dumps({
        "Label": label, "RunAtLoad": True, "KeepAlive": False,
        "ProcessType": "Interactive", "Nice": 0, "WorkingDirectory": os.getcwd(),
        "EnvironmentVariables": {k: os.environ[k] for k in ("PATH", "HOME", "USER", "TMPDIR", "LANG") if k in os.environ},
        "ProgramArguments": [sys.executable, "-B", str(Path(__file__).resolve()), "--once", str(folder), *sys.argv[1:]],
        "StandardErrorPath": str(errors), "StandardOutPath": str(folder / "output"),
    }))
    for domain in ("gui", "user"):
        target = f"{domain}/{os.getuid()}"
        if subprocess.run(["launchctl", "bootstrap", target, config]).returncode:
            continue
        try:
            # The child signals startup before probing, and writes status atomically.
            start = time.monotonic()
            while not status.exists():
                elapsed = time.monotonic() - start
                if elapsed > 55 * 60:
                    raise RuntimeError("interactive job timed out")
                if elapsed > 60 and not (folder / "started").exists():
                    raise RuntimeError("interactive job did not start")
                time.sleep(1)
            return int(status.read_text())
        finally:
            subprocess.run(["launchctl", "bootout", target + "/" + label], check=True)
            if errors.exists():
                sys.stderr.write(errors.read_text())
    raise SystemExit("::error::No interactive session on this runner")


def once(folder):
    del sys.argv[1:3]
    (folder / "started").touch()
    code = 1
    try:
        normal_priority()
        if foreground():
            code = harness.main()
        else:
            print("::error::No foreground launch available. No timing samples collected.", file=sys.stderr)
            code = 3
    finally:
        sys.stderr.flush()
        harness.store(folder / "status", str(code).encode())
    return code


def main():
    if sys.argv[1:] == ["--probe"]:
        print(json.dumps(probe()))
        return 0
    if sys.argv[1:2] == ["--once"]:
        return once(Path(sys.argv[2]))
    hosted = harness.DARWIN and os.environ.get("GITHUB_ACTIONS") == "true"
    if hosted:
        normal_priority()
    if foreground():
        return harness.main()
    if not hosted:
        raise SystemExit("No foreground launch available. No timing samples collected.")
    with tempfile.TemporaryDirectory(dir=os.environ["RUNNER_TEMP"]) as folder:
        return interactive(Path(folder))


if __name__ == "__main__":
    sys.exit(main())
