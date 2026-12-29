"""Request verification of the published Vela main commit from a paired Mac."""
from contextlib import contextmanager
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import uuid

REPO = "https://github.com/xcrap/vela.git"
BUILD = Path(".build")
POLL = ("cd /workspace/vela && if test -f .build/mac-inbox/request; "
        "then head -c 96 .build/mac-inbox/request; fi")


def ssh(args, remote):
    command = ["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15",
               "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes"]
    if args.ssh_config:
        command.extend(["-F", args.ssh_config])
    return [*command, "--", args.cloud, remote]


def head(folder):
    return subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=folder, text=True).strip()


def request():
    revision = head(".")
    remote = subprocess.check_output(["git", "ls-remote", "--exit-code", REPO, "refs/heads/main"],
                                     text=True).split()[0]
    if revision != remote:
        sys.exit("The Cloud checkout must match published main.")
    inbox = BUILD / "mac-inbox"
    inbox.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=inbox, delete=False) as file:
        file.write(f"{revision} {uuid.uuid4().hex}\n")
    os.replace(file.name, inbox / "request")
    print(f"Requested Mac verification of {revision}. Check {inbox} for the result.")


@contextmanager
def checkout(revision):
    """Use a fresh checkout. The request only identifies a revision to compare."""
    if revision is None:
        yield
        return
    original = Path.cwd()
    with tempfile.TemporaryDirectory(prefix="vela-mac-source-") as folder:
        def git(*args):
            subprocess.run(["git", *args], cwd=folder, check=True, timeout=600,
                           env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))

        git("clone", "--quiet", "--depth=1", "--single-branch", "--branch", "main", REPO, ".")
        if head(folder) != revision:
            raise ValueError("Requested revision no longer matches published main.")
        git("submodule", "update", "--init", "--recursive", "--quiet")
        os.chdir(folder)
        try:
            yield
        finally:
            os.chdir(original)


def pending(args):
    reply = subprocess.run(ssh(args, POLL), check=True, timeout=40, stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE).stdout
    if not reply:
        return None
    if not re.fullmatch(rb"[0-9a-f]{40} [0-9a-f]{32}\n", reply):
        raise ValueError("Invalid Mac request. Expected a published commit ID.")
    return reply.decode().strip()


def watch(args, run, resend):
    # A single foreground worker. No Mac listener, shell commands from the
    # queue or background installation. Retry delivery without rerunning tests.
    seen = BUILD / "mac-cloud.last"
    latest = seen.read_text().strip() if seen.is_file() else None
    retry = True
    print("Watching for published main revisions. Ctrl-C stops the watcher.", flush=True)
    while True:
        try:
            if retry:
                retry = not resend(args, optional=True)
            job = None if retry else pending(args)
            if job and job != latest:
                revision, _ = job.split()
                with subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())]) as awake:
                    try:
                        status, delivered = run(args, revision)
                    finally:
                        awake.terminate()
                if status == 130:
                    return status
                latest, retry = job, not delivered
                seen.write_text(latest + "\n")
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            print(f"Mac watcher will retry in a minute ({type(error).__name__}).", file=sys.stderr)
        time.sleep(60)


if __name__ == "__main__":
    request()
