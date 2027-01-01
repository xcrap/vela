"""Hold the machine-wide benchmark lock while measuring.

Use `with lock.exclusive():` around each short batch of timed processes, or run
`python3 bench/lock.py COMMAND...` to hold it for one command. Builds and
analysis belong outside the lock. It is advisory, so it only keeps out the
programs that ask for it. An interrupted holder releases it on exit.
"""
import contextlib
import fcntl
import os
import subprocess
import sys
import time

PATH = "/tmp/vela-benchmark.lock"
_held = set()


@contextlib.contextmanager
def exclusive(path=None):
    """Wait for the lock, then hold it for the body of the `with` block."""
    path = os.path.realpath(path or PATH)
    if path in _held:
        # A second descriptor in this process would wait for itself forever.
        raise RuntimeError("the benchmark lock is already held by this process")
    with open(path, "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        _held.add(path)
        try:
            yield
        finally:
            _held.discard(path)
            fcntl.flock(f, fcntl.LOCK_UN)


def turns(items, seconds=8, path=None):
    """Yield items under the lock and let other programs in between batches.

    The lock is released once a batch has lasted the given time, so only the
    last item can exceed it. Other teams measure on the same machine, so aim
    for at most ten seconds in all.
    """
    items = iter(items)
    done = object()
    item = next(items, done)
    while item is not done:
        with exclusive(path):
            start = time.monotonic()
            while item is not done and time.monotonic() - start < seconds:
                yield item
                item = next(items, done)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("usage: lock.py COMMAND...")
    with exclusive():
        status = subprocess.run(sys.argv[1:]).returncode
    sys.exit(status if status >= 0 else 128 - status)
