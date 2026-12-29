"""Statically linked Linux TCP and UDP programs with independent loopback peers."""
import platform
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from hosted_http import ROOT, VELA, audit

PROGRAM = r"""
import http
import net

fn socketOpen() -> string { return "private" }
fn port(s: string) -> u64 {
    n = 0
    for c in s { n = n * 10 + c - '0' }
    return n
}
fn main() {
    owner = net.socket()
    if arg(1) == "invalid" {
        bad = net.listenReusable(mut owner, arg(2), 0)
        if bad.ok { fail("unexpected listener") }
        print(bad.error)
        net.listenReusable(mut owner, "127.0.0.1", 0)?
        net.cancel(mut owner)
        blocked = net.bind(mut owner, "127.0.0.1", 0)
        print(blocked.error)
        net.close(mut owner)
        net.bind(mut owner, "127.0.0.1", 0)?
        print(socketOpen())
        return
    }
    data = [13, 65, 0, 255, 66, 14]
    deadline = net.now() + 5000
    if arg(1) == "udp" {
        net.bind(mut owner, "127.0.0.1", 0)?
        net.sendTo(mut owner, data, 1, 4, "127.0.0.1", port(arg(2)))?
        net.wait(mut owner, false, deadline)?
        partial = net.read(mut owner, mut data, 1, 2)
        print(partial.error)
        print(net.peerHost(owner)?)
        print(net.peerPort(owner)?)
        print(data[1])
        print(data[2])
        print(data[3])
        return
    }
    net.connect(mut owner, arg(1), port(arg(2)))?
    net.wait(mut owner, true, deadline)?
    print(net.peerHost(owner)?)
    print(net.peerPort(owner)?)
    sent = 0
    while sent < 4 {
        net.wait(mut owner, true, deadline)?
        sent = sent + net.write(mut owner, data, sent + 1, 4 - sent)?
    }
    net.wait(mut owner, false, deadline)?
    print(net.read(mut owner, mut data, 2, 1)?)
    print(data[2])
    net.wait(mut owner, false, deadline)?
    print(net.read(mut owner, mut data, 2, 1)?)
}
"""


@unittest.skipUnless(sys.platform == "linux", "Linux socket ABI")
class ManagedSockets(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        work = tempfile.TemporaryDirectory()
        cls.addClassCleanup(work.cleanup)
        cls.base = Path(work.name)
        cls.runner = [] if platform.machine() == "aarch64" else ["qemu-aarch64"]
        if cls.runner and not shutil.which(cls.runner[0]):
            raise unittest.SkipTest("requires qemu-aarch64 on a cross host")
        probe = cls.base / "probe.vel"
        probe.write_text(PROGRAM)
        for source in (probe, ROOT / "examples/net/main.vel"):
            p = subprocess.run([VELA, "build", source, "--no-foreign", "-o", cls.base / source.stem],
                               text=True, capture_output=True, timeout=120)
            if p.returncode:
                raise AssertionError(p.stderr)

    def test_fragmented_echo(self):
        for name in ("probe", "main"):
            audit(self, self.base / name)
        p = subprocess.run([*self.runner, self.base / "main"], text=True, capture_output=True, timeout=10)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout, "0\n255\n65\n66\n")

    def launch(self, mode, port):
        p = subprocess.Popen([*self.runner, self.base / "probe", mode, str(port)], text=True,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        return p

    def test_python_tcp_peer(self):
        for host in ("127.0.0.1", "::ffff:127.0.0.1"):
            with self.subTest(host=host), socket.socket() as listener:
                listener.bind(("127.0.0.1", 0))
                listener.listen(1)
                listener.settimeout(8)
                port = listener.getsockname()[1]
                p = self.launch(host, port)
                peer, _ = listener.accept()
                with peer:
                    peer.settimeout(5)
                    self.assertEqual(peer.recv(4, socket.MSG_WAITALL), b"A\0\xffB")
                    peer.sendall(b"\x91")
                out, err = p.communicate(timeout=10)
                self.assertEqual(p.returncode, 0, err)
                self.assertEqual(out, f"{host}\n{port}\n1\n145\n0\n")

    def test_python_udp_peer(self):
        with socket.socket(type=socket.SOCK_DGRAM) as peer:
            peer.bind(("127.0.0.1", 0))
            peer.settimeout(8)
            port = peer.getsockname()[1]
            p = self.launch("udp", port)
            data, sender = peer.recvfrom(1024)
            self.assertEqual(data, b"A\0\xffB")
            peer.sendto(b"\x83\x01\x04", sender)
            out, err = p.communicate(timeout=10)
            self.assertEqual(p.returncode, 0, err)
            self.assertEqual(out, f"datagram truncated\n127.0.0.1\n{port}\n131\n1\n255\n")

    def test_numeric_addresses_and_reset(self):
        for host in ("", "localhost", "127.00.0.1", "127.1", "127.0.0.256", "0:0:0:0:0:0:0:0::",
                     "1::1::2", ":::1", "fe80::1%1", "::ffff:127.00.0.1", "[::1]", "1:2:3:"):
            with self.subTest(host=host):
                p = self.launch("invalid", host)
                out, err = p.communicate(timeout=10)
                self.assertEqual(p.returncode, 0, err)
                self.assertEqual(out, "expected a numeric IP and port 0..65535\ncancelled\nprivate\n")

    def test_reactor_services(self):
        for sample, expected in (("main", "served 2\nserved 1\n"), ("jobs", "42\n42\n")):
            program = self.base / ("async-" + sample)
            source = ROOT / "examples/async" / (sample + ".vel")
            subprocess.run([VELA, "build", source, "--no-foreign", "-o", program], check=True, timeout=120)
            audit(self, program)
            run = subprocess.run([*self.runner, program], text=True, capture_output=True, timeout=10)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual(run.stdout, expected)

    def test_reactor_limits_and_resume(self):
        source = self.base / "reactor.vel"
        source.write_text("""
import net
import http
fn handle(mut q: Reactor, mut s: Socket, mut data: u8[], mut state: u64[], key: u64, event: u64) -> u64 {
    if event == net.timer() { return net.done() }
    if event == net.writable() { return net.park() }
    if event != net.resumed() || state[7] != 2 || data[0] != 195 || data[1] != 169 {
        fail("resumed payload")
    }
    return net.done()
}
fn main() {
    q = net.reactor()
    id = net.id(q)
    if id == 0 { fail("missing identity") }
    s = net.socket()
    end = net.now() + 5000
    for i in 0..16 {
        net.bind(mut s, "127.0.0.1", 0)?
        net.schedule(mut q, mut s, i, true, end, 1048576, handle)?
    }
    net.bind(mut s, "127.0.0.1", 0)?
    before = net.port(s)?
    over = net.schedule(mut q, mut s, 16, true, end, 1, handle)
    if over.error != "task buffer limit" || net.port(s)? != before { fail("limit or owner") }
    for i in 0..16 { net.abort(mut q, i)? }
    net.schedule(mut q, mut s, 16, true, end, 2, handle)?
    net.step(mut q, end)?
    wait = net.step(mut q, net.now())
    large = net.resume(mut q, 16, "abc")
    if wait.error != "timeout" || large.error != "reply exceeds task capacity" { fail("parked") }
    net.resume(mut q, 16, "é")?
    print(net.step(mut q, end)?)
    for i in 0..256 { net.at(mut q, i, 0, handle)? }
    extra = net.at(mut q, 256, 0, handle)
    if extra.error != "task limit" { fail("task limit") }
    for i in 0..256 { if net.step(mut q, 0)? != i { fail("timer order") } }
    print(net.pending(q))
}
""")
        program = self.base / "reactor"
        subprocess.run([VELA, "build", source, "--no-foreign", "-o", program], check=True, timeout=120)
        audit(self, program)
        run = subprocess.run([*self.runner, program], text=True, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, "16\n0\n")

    def test_reactor_borrow_checks(self):
        source = self.base / "invalid.vel"
        for bad in (
            "q = net.reactor()\nprint(q[0])",
            "q = net.reactor()\nother = q",
            "q = net.reactor()\nnet.step(q, 0)?",
            "q = net.reactor()\nprint(net.id(mut q))",
            "q = net.reactor()\nnet.at(mut q, 1, 0, main)?",
            "q = array(4104)\nnet.step(mut q, 0)?",
            "q = net.socket()\nprint(net.pending(q))",
            "net.reactor()",
            "print(net.reactorInstall())",
        ):
            with self.subTest(bad=bad):
                source.write_text("import net\nfn main() {\n" + bad + "\n}\n")
                run = subprocess.run([VELA, "check", source, "--self-hosted"],
                                     text=True, capture_output=True, timeout=30)
                self.assertNotEqual(run.returncode, 0, run.stdout)
                self.assertEqual(run.stdout, "")

    def test_isolated_job_providers(self):
        source = self.base / "providers.vel"
        source.write_text("""
import net
import http
fn work(s: string) -> Result {
    if net.workerId() == 0 { fail("parent executed work") }
    return success(s + "!")
}
fn measure(s: string) -> Result<u64> {
    if s == "" { return failure("empty") }
    return success(~0)
}
fn complete(mut q: Reactor, key: u64, reply: Result) {
    if net.running(q) != 0 { fail("worker slot") }
    busy = net.abort(mut q, key)
    if busy.error != "job already completing" { fail("reentrant abort") }
    print(reply.value)
}
fn counted(mut q: Reactor, key: u64, reply: Result<u64>) {
    print(text(reply.value) + reply.error)
}
fn main() {
    q = net.reactor()
    end = net.now() + 5000
    net.limit(mut q, 1)?
    net.submit(mut q, 1, "São", end, work, complete)?
    net.submitWord(mut q, 2, "one", end, measure, counted)?
    net.submitWord(mut q, 3, "", end, measure, counted)?
    net.submit(mut q, 4, "cancelled", end, work, complete)?
    net.abort(mut q, 4)?
    while net.pending(q) > 0 { net.step(mut q, end)? }
}
""")
        program = self.base / "providers"
        subprocess.run([VELA, "build", source, "--no-foreign", "-o", program], check=True, timeout=120)
        audit(self, program)
        run = subprocess.run([*self.runner, program], text=True, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout, "São!\n18446744073709551615\n0empty\n")
        original = source.read_text()
        for invalid in ("work, counted", "measure, complete", "fn[](s) { return success(s) }, complete"):
            source.write_text(original.replace("work, complete", invalid))
            run = subprocess.run([VELA, "build", source, "--no-foreign", "-o", program],
                                 text=True, capture_output=True, timeout=30)
            self.assertNotEqual(run.returncode, 0, invalid)

    def test_pool_ownership(self):
        source = self.base / "pool.vel"
        source.write_text("""
import net
import http
fn identify(s: string) -> Result<u64> {
    if s != "São" { fail("lost input") }
    return success(net.workerId())
}
fn finish(mut q: Reactor, key: u64, reply: Result<u64>) {
    if !reply.ok || reply.value == 0 || net.running(q) != 0 { fail("bad worker") }
    print(reply.value)
}
fn submit(mut q: Reactor) -> Result<u64> {
    end = net.now() + 5000
    net.submitWord(mut q, 1, "São", end, identify, finish)?
    return net.step(mut q, end)
}
fn main() {
    first = net.reactor()
    second = net.reactor()
    net.pool(mut first, 1)?
    net.pool(mut second, 1)?
    submit(mut first)?
    submit(mut second)?
    submit(mut first)?
    net.pool(mut first, 0)?
    submit(mut first)?
    submit(mut second)?
}
""")
        program = self.base / "pool"
        subprocess.run([VELA, "build", source, "--no-foreign", "-o", program], check=True, timeout=120)
        audit(self, program)
        run = subprocess.run([*self.runner, program], text=True, capture_output=True, timeout=10)
        self.assertEqual(run.returncode, 0, run.stderr)
        one, two, again, single, other = run.stdout.splitlines()
        self.assertEqual((one, two), (again, other))
        self.assertEqual(len({one, two, single}), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
