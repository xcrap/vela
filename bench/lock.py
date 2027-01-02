"""Hold the machine-wide benchmark lock while measuring.

Use `with lock.exclusive():` around each short batch of timed processes, or run
`python3 bench/lock.py COMMAND...` to hold it for one command. Builds and
analysis belong outside the lock. It is advisory, so it only keeps out the
programs that ask for it. An interrupted holder releases it on exit.

Call `refuse_held_back()` before timing anything. It stops a program that was
started with a lowered priority. `refuse_taken()` stops one that should only
start on a quiet machine, instead of waiting for the lock.
"""
import atexit
import contextlib
import ctypes
import fcntl
import os
import subprocess
import sys
import time

PATH = "/tmp/vela-benchmark.lock"
_held = set()
# Seconds that this process has waited for others.
waited = 0.0


@contextlib.contextmanager
def exclusive(path=None):
    """Wait for the lock, then hold it for the body of the `with` block."""
    path = os.path.realpath(path or PATH)
    if path in _held:
        # A second descriptor in this process would wait for itself forever.
        raise RuntimeError("the benchmark lock is already held by this process")
    global waited
    with open(path, "a") as f:
        before = time.monotonic()
        fcntl.flock(f, fcntl.LOCK_EX)
        waited += time.monotonic() - before
        _held.add(path)
        try:
            yield
        finally:
            _held.discard(path)
            fcntl.flock(f, fcntl.LOCK_UN)


def turns(items, seconds=8, path=None):
    """Yield items under the lock and let other programs in between batches.

    The lock is released before an item that would exceed the given time if it
    takes as long as the longest one so far. Other teams measure on the same
    machine, so aim for at most ten seconds in all.
    """
    items = iter(items)
    done = object()
    item = next(items, done)
    longest = 0
    while item is not done:
        with exclusive(path):
            start = before = time.monotonic()
            while item is not done and (before == start or before - start + longest <= seconds):
                yield item
                now = time.monotonic()
                longest = max(longest, now - before)
                before = now
                item = next(items, done)


def priority():
    """How the system schedules this process. Every program started from here
    inherits all of it. zsh starts commands with & at nice 5."""
    found = {"nice": os.getpriority(os.PRIO_PROCESS, 0)}
    if sys.platform == "darwin":
        libc = ctypes.CDLL(None, use_errno=True)
        classes = {0x21: "user interactive", 0x19: "user initiated", 0x15: "default", 0x11: "utility", 9: "background", 5: "maintenance"}
        disk = ("default", "important", "passive", "throttle", "utility", "standard")
        policy = libc.getiopolicy_np(0, 0)  # IOPOL_TYPE_DISK, IOPOL_SCOPE_PROCESS
        found.update(background=libc.getpriority(4, 0) == 1,  # PRIO_DARWIN_PROCESS
                     qos=classes.get(libc.qos_class_self(), "unspecified"), disk=disk[policy] if 0 <= policy < len(disk) else str(policy))
    return found


def lowered(state):
    """What holds back a process in this state from priority(), or ""."""
    wrong = [f"nice {state['nice']}"] if state.get("nice") else []
    if state.get("background"):
        wrong.append("the background state of taskpolicy -b")
    if state.get("qos") in ("utility", "background", "maintenance"):
        wrong.append(f"the {state['qos']} QoS class")
    if state.get("disk") in ("throttle", "utility", "standard"):
        wrong.append(f"the {state['disk']} disk policy")
    return " and ".join(wrong)


def held_back():
    """Why nothing should be timed from this process, or ""."""
    wrong = lowered(priority())
    return wrong and (f"this process has {wrong}, and so has every program it starts. That slows some programs more than others. "
                      "Start the run in the foreground or from bash. Before starting it with & from zsh, run: setopt nobgnice")


def refuse_held_back():
    """Leave with status 3 instead of timing anything at a lowered priority.

    Otherwise the program says at its end how long it waited for the lock.
    """
    if reason := held_back():
        print("not timing anything: " + reason, file=sys.stderr)
        raise SystemExit(3)
    atexit.register(lambda: print(f"waited {waited:.0f} s for the benchmark lock", flush=True))


def refuse_taken(path=None):
    """Leave with status 4 if another program holds the lock right now."""
    with open(os.path.realpath(path or PATH), "a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("not timing anything: another program holds the benchmark lock", file=sys.stderr)
            raise SystemExit(4) from None


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: lock.py COMMAND...")
    with exclusive():
        status = subprocess.run(sys.argv[1:]).returncode
    sys.exit(status if status >= 0 else 128 - status)
