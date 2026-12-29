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

    def test_reactor_stays_on_native_path(self):
        source = self.base / "reactor.vel"
        source.write_text("import net\nfn main() { q = net.reactor()\nprint(net.id(q)) }\n")
        p = subprocess.run([VELA, "build", source, "--no-foreign", "-o", self.base / "reactor"],
                           text=True, capture_output=True, timeout=30)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("vx_net_reactor", p.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
