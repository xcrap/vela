"""Loopback only. No fixed ports, DNS, external traffic or timing assumptions."""
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class Network(NativeCase):
    def test_embedded_http_session(self):
        # Resolve the package from an unrelated directory. Checking a public
        # session call must pull in the complete embedded transport graph.
        source = self.base / "session.vel"
        source.write_text("""
import http
fn main() {
    jar = http.session()?
    http.tlsResumption(jar, true)?
    print(http.tlsResumed(jar))
    http.closeSession(jar)?
}
""")
        result = self.run_cmd(VELA, "check", source, "--json")
        self.assertTrue(json.loads(result.stdout)["ok"])

    def test_fragmented_echo(self):
        src = VELA.parent / "examples/net/main.vel"
        self.assertEqual(self.run_cmd(VELA, "run", src).stdout, "0\n255\n65\n66\n")
        graph = json.loads(self.run_cmd(VELA, "map", src, "--json").stdout)
        echo = next(f for f in graph["symbols"] if f["name"] == "echo")
        self.assertIn("mut peer: Socket", echo["signature"])
        self.assertIn("net.read", echo["builtins"])

    def test_batch_readiness_and_eof(self):
        for size in (65536, 65537, 524288):
            with self.subTest(size=size):
                self.check_batch(size)

    def check_batch(self, size):
        exe = self.build("""
import net
fn main() {
    listener = net.socket()
    sender = net.socket()
    reader = net.socket()
    udp = net.socket()
    net.bind(mut udp, "127.0.0.1", 0)?
    wrong = net.readBatch(mut udp, 1)
    if wrong.ok { fail("accepted a datagram socket") }
    net.listen(mut listener, "127.0.0.1", 0)?
    net.connect(mut reader, "127.0.0.1", net.port(listener)?)?
    zero = net.readBatch(mut reader, 0)
    large = net.readBatch(mut reader, 524289)
    if zero.ok || large.ok { fail("accepted invalid batch") }
    print(net.readBatch(mut reader, BATCH)?)
    end = net.now() + 3000
    net.wait(mut reader, true, end)?
    net.wait(mut listener, false, end)?
    net.accept(mut listener, mut sender)?
    buf = bytes(2)
    idle = net.wait(mut reader, false, net.now())
    print(idle.error)
    empty = net.read(mut reader, mut buf, 0, 2)
    print(empty.error)
    msg = [0, 255, 7]
    for i in 0..3 {
        if net.write(mut sender, msg, i, 1)? != 1 { fail("short send") }
    }
    net.close(mut sender)
    for i in 0..3 {
        net.wait(mut reader, false, end)?
        if net.read(mut reader, mut buf, 1, 1)? != 1 { fail("short final batch") }
        print(buf[1])
    }
    net.wait(mut reader, false, end)?
    print(net.read(mut reader, mut buf, 0, 2)?)
}
""".replace("BATCH", str(size)))
        expected = f"{size}\ntimeout\nwould block\n0\n255\n7\n0\n"
        self.assertEqual(self.run_cmd(exe).stdout, expected)
        if sys.platform == "darwin" and size == 524288:
            # Standard streams plus UDP, listener, reader and sender leave
            # no descriptor for kqueue. Ordinary polling must still work.
            limit = ("import os, resource, sys; "
                     "resource.setrlimit(resource.RLIMIT_NOFILE, (7, 7)); "
                     "os.execv(sys.argv[1], sys.argv[1:])")
            self.assertEqual(self.run_cmd(sys.executable, "-c", limit, exe).stdout, expected)

    def test_tcp_states_ranges_and_peer(self):
        exe = self.build("""
import net
fn main() {
    a = net.socket()
    b = net.socket()
    c = net.socket()
    invalid = net.listen(mut a, "127.0.0.1", 65536)
    print(invalid.ok)
    net.listen(mut a, "127.0.0.1", 0)?
    pending = net.accept(mut a, mut c)
    print(pending.error)
    idle = net.wait(mut a, false, net.now())
    print(idle.error)
    net.connect(mut b, "127.0.0.1", net.port(a)?)?
    end = net.now() + 2000
    net.wait(mut b, true, end)?
    net.wait(mut a, false, end)?
    net.accept(mut a, mut c)?
    print(net.peerHost(c)?)
    print(net.peerPort(c)? == net.port(b)?)
    x = [11, 0, 255, 33]
    bad = net.write(mut b, x, 2, 0xffffffffffffffff)
    print(bad.error)
    bad = net.read(mut c, mut x, 0xffffffffffffffff, 1)
    print(bad.error)
    net.write(mut b, x, 1, 2)?
    net.close(mut b)
    for i in 0..2 {
        net.wait(mut c, false, end)?
        print(net.read(mut c, mut x, 1 + i, 1)?)
        print(x[1 + i])
    }
    net.wait(mut c, false, end)?
    print(net.read(mut c, mut x, 0, 4)?)
    print(x[0] + x[3])
    net.cancel(mut a)
    cancelled = net.wait(mut a, false, end)
    print(cancelled.error)
    net.close(mut a)
    net.close(mut a)
    net.listen(mut a, "::1", 0)?
}
""")
        expected = ("false\nwould block\ntimeout\n127.0.0.1\ntrue\ninvalid byte range\n"
                    "invalid byte range\n1\n0\n1\n255\n0\n44\ncancelled\n")
        self.assertEqual(self.run_cmd(exe).stdout, expected)
        inspect = ("readelf", "-d") if sys.platform == "linux" else ("otool", "-L")
        self.assertNotIn("libcurl", self.run_cmd(*inspect, exe).stdout)

    def test_datagrams(self):
        exe = self.build("""
import net
fn main() {
    a = net.socket()
    b = net.socket()
    h = "::1"
    net.bind(mut a, h, 0)?
    net.bind(mut b, h, 0)?
    src = [0, 255, 42]
    dst = [99, 99, 99]
    for i in 0..4 {
        print(net.sendTo(mut a, src, 0, i, h, net.port(b)?)?)
        net.wait(mut b, false, net.now() + 2000)?
        part = net.read(mut b, mut dst, 1, 2)
        if part.ok { print(part.value) } else { print(part.error) }
        if net.peerPort(b)? != net.port(a)? { fail("bad port") }
        if net.peerHost(b)? != h { fail("bad host") }
    }
    print(dst[0])
    print(dst[2])
}
""")
        self.assertEqual(self.run_cmd(exe).stdout, "0\n0\n1\n1\n2\n2\n3\ndatagram truncated\n99\n255\n")

    def test_no_leak_after_propagation(self):
        exe = self.build("""
import net
fn attempt() -> Result {
    a = net.socket()
    net.listen(mut a, "127.0.0.1", 0)?
    b = move a
    net.wait(mut b, false, net.now())?
    return success("unexpected")
}
fn main() {
    for i in 0..1024 {
        r = attempt()
        if r.error != "timeout" { fail(r.error) }
    }
}
""")
        self.run_cmd(exe)

    def test_ownership_errors(self):
        for body, code in [
            ("b = a", "buffer_copy"),
            ("b = move a\nnet.close(mut a)", "use_after_move"),
            ("net.close(a)", "borrow_mode"),
            ("net.accept(mut a, mut a)?", "borrow_conflict"),
            ("net.listen(mut a, \"::1\", 0)", "unused_result"),
            ("a = net.socket()", "buffer_rebind"),
            ("net.socket()", "socket_owner"),
            ("buf = bytes(4)\nnet.read(mut a, buf, 0, 1)?", "borrow_mode"),
        ]:
            with self.subTest(body=body):
                (self.base / "x.vel").write_text("import net\nfn main() { a = net.socket()\n" + body + "\n}")
                report = self.run_cmd(VELA, "check", "x.vel", "--json", status=1)
                self.assertEqual(json.loads(report.stdout)["code"], code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
