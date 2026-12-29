"""Linux static PIE process workers, descriptor ownership and exit cleanup."""
import ctypes
import os
from pathlib import Path
import platform
import select
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

from hosted_http import ROOT, VELA, audit


PROGRAM = r"""
import net

fn send(mut channel: Socket, n: u64) {
    message = bytes(1)
    message[0] = n
    sent = net.write(mut channel, message, 0, 1)
    if !sent.ok || sent.value != 1 { fail("send byte") }
}

fn receive(mut channel: Socket, n: u64) {
    ready = net.wait(mut channel, false, net.now() + 2000)
    if !ready.ok { fail(ready.error) }
    message = bytes(1)
    got = net.read(mut channel, mut message, 0, 1)
    if !got.ok || got.value != 1 || message[0] != n { fail("receive byte") }
}

fn eof(mut channel: Socket) {
    ready = net.wait(mut channel, false, net.now() + 2000)
    if !ready.ok { fail("missing EOF") }
    message = bytes(1)
    got = net.read(mut channel, mut message, 0, 1)
    if !got.ok || got.value != 0 { fail("expected EOF") }
}

fn reply(mut channel: Socket) {
    if net.workerId() == 0 { fail("parent ran callback") }
    nested = net.socket()
    child = net.spawn(mut nested, reply)
    moved = net.dispatch(mut channel, reply)
    if child.error != "nested worker" || moved.error != "nested worker" { fail("nested callback") }
    receive(mut channel, 42)
    send(mut channel, 0)
    send(mut channel, 255)
}

fn isolated(mut channel: Socket) { fail("worker failed") }

fn transferred(mut peer: Socket) {
    host = net.peerHost(peer)
    port = net.peerPort(peer)
    if !host.ok || host.value != "127.0.0.1" || !port.ok || port.value == 0 { fail("lost peer address") }
    receive(mut peer, 9)
    send(mut peer, 10)
    // Neither this child nor its live sibling may retain a duplicate
    // of the parent side of the TCP connection.
    eof(mut peer)
}

fn park(mut channel: Socket) {
    // Independent of the owner's channel. Merely closing the parent's
    // descriptor cannot let a missed kill or wait pass as clean shutdown.
    idle = net.socket()
    bound = net.bind(mut idle, "127.0.0.1", 0)
    if !bound.ok { fail(bound.error) }
    send(mut channel, 1)
    if arg(1) == "signal" { print(net.workerId()) }
    ready = net.wait(mut idle, false, net.now() + 20000)
    fail("worker outlived its owner")
}

fn temporary() -> Result {
    owned = net.socket()
    net.spawn(mut owned, park)?
    receive(mut owned, 1)
    return success("")
}

fn finished(mut channel: Socket) {}

fn limit() -> Result {
    // An exited child still occupies one slot until join.
    old = net.socket()
    net.spawn(mut old, finished)?
    eof(mut old)
    // Other live workers
    extra = net.socket()
    full = net.spawn(mut extra, park)
    if full.ok || full.error != "worker limit" { fail("worker limit") }
    if net.join(mut old, net.now() + 2000)? != 0 { fail("exited worker") }
    net.spawn(mut extra, park)?
    receive(mut extra, 1)
    net.cancel(mut extra)
    cancelled = net.join(mut extra, net.now())
    again = net.spawn(mut extra, park)
    if cancelled.error != "cancelled" || again.error != "cancelled" { fail("cancel state") }
    net.close(mut extra)
    net.spawn(mut extra, finished)?
    if net.join(mut extra, net.now() + 2000)? != 0 { fail("reused slot") }
    return success("")
}

fn dispatch() -> Result {
    server = net.socket()
    client = net.socket()
    peer = net.socket()
    sibling = net.socket()
    net.listen(mut server, "127.0.0.1", 0)?
    bad = net.dispatch(mut server, transferred)
    if bad.error != "invalid socket state" { fail("listener dispatch") }
    until = net.now() + 2000
    net.connect(mut client, "127.0.0.1", net.port(server)?)?
    net.wait(mut client, true, until)?
    net.wait(mut server, false, until)?
    net.accept(mut server, mut peer)?
    net.spawn(mut sibling, park)?
    receive(mut sibling, 1)
    if net.dispatch(mut peer, transferred)? != 1 { fail("dispatch status") }
    bytesOut = [1]
    badWrite = net.write(mut peer, bytesOut, 0, 1)
    reused = net.spawn(mut peer, park)
    if badWrite.error != "invalid socket state" || reused.error != "invalid socket state" {
        fail("transferred stream still accessible")
    }
    send(mut client, 9)
    receive(mut client, 10)
    net.close(mut client)
    if net.join(mut peer, net.now() + 2000)? != 0 { fail("dispatched callback") }
    busy = net.join(mut sibling, net.now())
    if busy.error != "timeout" { fail("sibling did not stay alive") }
    net.close(mut sibling)
    // The parent must also drop its copy of the transferred side before
    // join. A second connection observes EOF as soon as its handler exits.
    next = net.now() + 2000
    net.connect(mut client, "127.0.0.1", net.port(server)?)?
    net.wait(mut client, true, next)?
    net.wait(mut server, false, next)?
    net.accept(mut server, mut peer)?
    net.dispatch(mut peer, finished)?
    eof(mut client)
    if net.join(mut peer, next)? != 0 { fail("transferred descriptor") }
    net.spawn(mut peer, isolated)?
    if net.join(mut peer, net.now() + 2000)? != 1 { fail("worker failure status") }
    return success("")
}

fn main() {
    if net.workerId() != 0 { fail("worker ID in parent") }
    mode = arg(1)
    if mode == "limit" { limit()? }
    else if mode == "dispatch" { dispatch()? }
    else if mode == "scope" {
        for i in 0..18 { temporary()? }
    } else {
        task = net.socket()
        if mode == "channel" {
            noJob = net.join(mut task, net.now())
            if noJob.error != "invalid socket state" { fail("join empty") }
            if net.spawn(mut task, reply)? != 1 { fail("spawn status") }
            early = net.join(mut task, net.now())
            if early.error != "timeout" { fail("expected timeout") }
            send(mut task, 42)
            if net.join(mut task, net.now() + 2000)? != 0 { fail("join retry") }
            repeated = net.join(mut task, net.now())
            stillOpen = net.spawn(mut task, reply)
            if repeated.error != "invalid socket state" || stillOpen.error != "invalid socket state" {
                fail("joined state")
            }
            receive(mut task, 0)
            receive(mut task, 255)
            eof(mut task)
        } else {
            net.spawn(mut task, park)?
            receive(mut task, 1)
            if mode == "signal" {
                result = net.join(mut task, net.now() + 5000)
                if result.ok || result.error != "worker terminated by signal" { fail("signal status") }
                eof(mut task)
            }
            if mode == "error" { fail("owner failed") }
            if mode == "propagate" { readFile("missing-worker-file")? }
            if mode == "fault" {
                data = bytes(1)
                print(data[mode.len])
            }
        }
    }
    print(net.workerId())
}
""".replace("    // Other live workers", "\n".join(
    f"    task{i} = net.socket()\n    net.spawn(mut task{i}, park)?\n    receive(mut task{i}, 1)"
    for i in range(15)
))


@unittest.skipUnless(sys.platform == "linux", "Linux process and socket ABI")
class ManagedWorkers(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.work = Path(directory.name)
        cls.runner = [] if platform.machine() == "aarch64" else ["qemu-aarch64"]
        probe = cls.work / "probe.vel"
        probe.write_text(PROGRAM)
        cls.probe = cls.build(probe)
        cls.example = cls.build(ROOT / "examples/net/workers.vel")

    @classmethod
    def build(cls, source):
        exe = cls.work / source.stem
        result = subprocess.run([VELA, "build", source, "--no-foreign", "-o", exe],
                                capture_output=True, text=True, timeout=120)
        if result.returncode:
            raise AssertionError(f"{source.name}: {result.stderr}")
        return exe

    def test_static_workers(self):
        for binary in (self.probe, self.example):
            audit(self, binary)

    def setUp(self):
        if self._testMethodName == "test_static_workers":
            return
        if self.runner and not shutil.which(self.runner[0]):
            self.skipTest("requires qemu-aarch64 on a cross host")
        # A failing implementation can leave descendants when the owner
        # exits. Adopt them in the Python supervisor so each test can
        # detect and reap them, even on a host with no working init.
        prctl = ctypes.CDLL(None, use_errno=True).prctl
        old = ctypes.c_int()
        get_subreaper, set_subreaper = 37, 36
        if prctl(get_subreaper, ctypes.byref(old), 0, 0, 0) or prctl(set_subreaper, 1, 0, 0, 0):
            raise OSError(ctypes.get_errno(), "prctl child subreaper")
        self.addCleanup(prctl, set_subreaper, old.value, 0, 0, 0)

    def stop_group(self, proc):
        # The probe owns its session. Never signal unrelated test processes.
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        proc.wait(timeout=3)
        proc.stdout.close()
        proc.stderr.close()
        until = time.monotonic() + 3
        while True:
            try:
                reaped, _ = os.waitpid(-proc.pid, os.WNOHANG)
            except ChildProcessError:
                return
            if reaped == 0:
                self.assertLess(time.monotonic(), until, "worker remained after group cleanup")
                time.sleep(.01)

    def signal_worker(self, proc):
        # The child has sent a readiness byte and is about to wait on its
        # own UDP socket. Its advertised workerId must be its actual PID.
        until = time.monotonic() + 3
        line = b""
        while not line.endswith(b"\n"):
            ready, _, _ = select.select([proc.stdout], [], [], max(0, until - time.monotonic()))
            self.assertTrue(ready, "worker did not announce its PID")
            part = os.read(proc.stdout.fileno(), 32)
            self.assertTrue(part, "worker closed before announcing its PID")
            line += part
            self.assertLess(len(line), 24)
        pid = int(line)
        self.assertGreater(pid, 1)
        self.assertNotEqual(pid, proc.pid)
        self.assertEqual(os.getpgid(pid), proc.pid)
        os.kill(pid, signal.SIGKILL)

    def exercise(self, mode, *, status=0, out=b"0\n", error=b""):
        command = [self.probe, mode] if mode else [self.example]
        proc = subprocess.Popen([*self.runner, *command], cwd=self.work, start_new_session=True,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        reaped = False
        try:
            if mode == "signal":
                self.signal_worker(proc)
            # Output is tiny. Wait for the owner first. A leaked worker
            # holding a pipe must not keep communicate() stuck on EOF.
            proc.wait(timeout=10)
            with self.assertRaises(ChildProcessError, msg="owner did not reap every worker"):
                os.waitpid(-proc.pid, os.WNOHANG)
            reaped = True
            stdout, stderr = proc.communicate(timeout=2)
            self.assertEqual(proc.returncode, status, stderr)
            self.assertEqual(stdout, out, stderr)
            if mode in ("fault", "propagate"):
                self.assertIn(error, stderr)
                self.assertNotIn(b"worker outlived its owner", stderr)
            else:
                self.assertEqual(stderr, error)
        finally:
            if not reaped:
                self.stop_group(proc)
            else:
                proc.stdout.close()
                proc.stderr.close()

    def test_example(self):
        self.exercise("", out=b"42\n0\n")

    def test_nested_timeout_join_and_final_bytes(self):
        self.exercise("channel")

    def test_transfer_sibling_eof_and_isolated_failure(self):
        self.exercise("dispatch", error=b"worker failed\n")

    def test_unjoined_limit_cancellation_and_reset(self):
        self.exercise("limit")

    def test_worker_id_and_signal(self):
        self.exercise("signal")

    def test_scope_and_normal_exit(self):
        for mode in ("scope", "return"):
            with self.subTest(mode=mode):
                self.exercise(mode)

    def test_owner_errors_reap_live_workers(self):
        for mode, status, error in (("error", 1, b"owner failed\n"),
                                    ("propagate", 1, b"missing-worker-file: No such file"),
                                    ("fault", 70, b"index 5, length 1")):
            with self.subTest(mode=mode):
                self.exercise(mode, status=status, out=b"", error=error)


if __name__ == "__main__":
    unittest.main()
