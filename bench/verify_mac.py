"""Verify stage 2 on Apple Silicon and optionally deliver a short summary over SSH."""
import argparse
import fcntl
from collections import deque
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile

from extra import PHP_FLAGS
import mac_queue


def preflight():
    required = ("clang", "clang++", "rustc", "cargo", "blood", "php", "openssl")
    missing = [name for name in required if not shutil.which(name)]
    if not Path("/opt/homebrew/opt/llhttp/include/llhttp.h").is_file():
        missing.append("Homebrew llhttp")
    if missing:
        raise ValueError("Missing Mac suite dependencies: " + ", ".join(missing))
    php = subprocess.run(["php", *PHP_FLAGS, "-r", """
        if (PHP_INT_SIZE !== 8) echo "64-bit PHP ";
        foreach (['gmp', 'sqlite3', 'pdo_sqlite', 'curl', 'mbstring'] as $name)
            if (!extension_loaded($name)) echo "$name ";
        if (!function_exists('opcache_get_status') || !(opcache_get_status(false)['jit']['on'] ?? false))
            echo "OPcache tracing JIT";
    """], stdout=subprocess.PIPE, text=True)
    if php.returncode or php.stdout.strip():
        raise ValueError("Check PHP CLI dependencies: " + (php.stdout.strip() or "PHP failed"))


def deliver(args, name, summary):
    # The remote command is constant apart from the generated run name.
    # Neither the diagnostic text nor a local path is evaluated by the shell.
    if not re.fullmatch(r"verify-mac\.[A-Za-z0-9_-]+", name):
        raise ValueError("Invalid run name")
    data = summary.encode()
    remote = ("set -eu; umask 077; cd /workspace/vela; mkdir -p .build/mac-inbox; "
              "cd .build/mac-inbox; tmp=$(mktemp .incoming.XXXXXXXX); "
              """trap 'rm -f "$tmp"' EXIT; cat > "$tmp"; """
              f'test "$(wc -c < "$tmp")" -eq {len(data)}; mv "$tmp" {name}.txt')
    try:
        subprocess.run(mac_queue.ssh(args, remote), input=data,
                       check=True, timeout=40)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Cloud delivery failed ({type(error).__name__}). Check your Codex SSH profile.", file=sys.stderr)
        return False
    print(f"Sent .build/mac-inbox/{name}.txt to Cloud.", flush=True)
    return True


def verify(work, log):
    reports = work / "reports"
    stage = "preflight"
    tail = deque(maxlen=18)
    failures = []

    def run(label, *cmd):
        nonlocal stage
        stage = label
        tail.clear()
        print(f"=== {label} ===", flush=True)
        print(f"=== {label} ===", file=log, flush=True)
        with subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, errors="replace") as job:
            for line in job.stdout:
                print(line, end="", flush=True)
                log.write(line)
                if line.startswith("--- ") and line.rstrip().endswith(" ---"):
                    stage = line.strip("- \n")
                    tail.clear()
                if line.startswith(("FAIL: ", "ERROR: ")) and len(failures) < 3:
                    failures.append(line.strip()[:120])
                if line.strip():
                    tail.append(line.rstrip()[-1200:])
            log.flush()
            return job.wait()

    try:
        preflight()
        # Exercise the actual seed link before the long bootstrap. The suite
        # repeats this check with the rebuilt stage 2 driver.
        for label, cmd in (
            ("seed", ["./vela", "--version"]),
            ("target checks", [sys.executable, "-B", "packages/vela/tests/crashes.py", "Crashes.test_other_targets"]),
            ("bootstrap", ["./vela", "bootstrap"]),
        ):
            status = run(label, *cmd)
            if status:
                raise ValueError(f"{label} exited {status}")
        os.environ["VELA_STAGE"] = "2"
        status = run("suite", sys.executable, "-B", "bench/suite.py", reports,
                     "--repeat-full", "--repeat-apps", "--repeat-web")
        if status not in (0, 2) or not (reports / "full-repeat.json").is_file():
            raise ValueError(f"Incomplete suite at {stage} (exit {status})")
        if run("audit", sys.executable, "-B", "bench/audit.py", reports):
            raise ValueError("Report audit failed")
        result = "Audit passed. " + ("Strict comparisons passed." if status == 0 else
                                    "At least one strict performance comparison missed.")
    except (OSError, ValueError) as error:
        result, status = f"Stopped during {stage}. {error}", 1
    except KeyboardInterrupt:
        result, status = f"Interrupted during {stage}.", 130
    excerpt = "\n".join(tail)[-1400:]
    lines = [result, *(name for name in failures if name not in excerpt), excerpt]
    summary = "\n".join(lines).replace(str(Path.home()), "~").replace(tempfile.gettempdir(), "$TMPDIR")
    return status, summary.strip()[:1800] + "\n"


def resend(args, optional=False):
    build = mac_queue.BUILD
    saved = (p for p in build.glob("verify-mac.*/summary.txt")
             if p.is_file() and not p.is_symlink() and not p.parent.is_symlink())
    path = max(saved, key=lambda p: p.stat().st_mtime_ns, default=None)
    if path is None:
        if not optional:
            print("No saved Mac summary.", file=sys.stderr)
        return optional
    with path.open(errors="replace") as file:
        summary = file.read(2000)
    if not summary.startswith("Vela Mac arm64 · HEAD ") or path.parent.name not in summary.splitlines()[0]:
        if optional:
            print("Ignoring an unrecognized local summary.", file=sys.stderr)
            return True
        raise ValueError("Unrecognized Mac summary")
    return deliver(args, path.parent.name, summary)


def run_once(args, expected=None):
    work = Path(tempfile.mkdtemp(prefix="verify-mac.", dir=mac_queue.BUILD)).resolve()
    print(f"Verification directory {work}", flush=True)
    revision = expected or mac_queue.head(".")
    header = f"Vela Mac arm64 · HEAD {revision[:12]} · {work.name}\n"
    if args.cloud and not deliver(args, work.name, header + "Starting verification.\n"):
        print("Continuing locally. Use --resend after reconnecting.", file=sys.stderr)
    os.environ["VELA_DRIVER"] = "reference"
    os.environ["VELA_STAGE"] = "0"
    with (work / "verify.log").open("w", buffering=1) as log:
        try:
            with mac_queue.checkout(expected):
                status, result = verify(work, log)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(error, file=log)
            status, result = 1, "Could not prepare the requested main revision. Check the Mac log.\n"
    summary = header + f"Exit {status} · " + result
    (work / "summary.txt").write_text(summary)
    print(summary, end="")
    print(f"Local log and summary in {work}", flush=True)
    delivered = not args.cloud or deliver(args, work.name, summary)
    if not delivered:
        print("Use --resend to retry delivery without repeating the run.", file=sys.stderr)
    return status, delivered


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cloud", metavar="PROFILE", help="send only start and finish summaries to this SSH profile")
    parser.add_argument("--ssh-config", type=Path, help="use a dedicated OpenSSH config for the profile")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--watch", action="store_true", help="watch for requests to verify published main")
    mode.add_argument("--resend", action="store_true", help="send the latest saved summary without rerunning")
    args = parser.parse_args()
    if platform.system() != "Darwin" or platform.machine() != "arm64":
        parser.error("This verification requires native Apple Silicon macOS.")
    if (args.resend or args.watch or args.ssh_config) and not args.cloud:
        parser.error("--resend, --watch and --ssh-config require --cloud")
    if args.cloud and not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", args.cloud):
        parser.error("Use an SSH profile name")
    build = Path(".build")
    build.mkdir(exist_ok=True)
    if args.resend:
        return 0 if resend(args) else 1
    with (build / "verify-mac.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Mac verification or a watcher is already running in this checkout.")
        if args.watch:
            return mac_queue.watch(args, run_once, resend)
        return run_once(args)[0]


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(str(error))
