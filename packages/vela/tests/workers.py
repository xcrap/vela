"""Isolated worker byte channels and accepted TCP streams."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class Workers(NativeCase):
    def test_channel(self):
        src = VELA.parent / "examples/net/workers.vel"
        self.assertEqual(self.run_cmd(VELA, "run", src).stdout, "42\n0\n")
        graph = json.loads(self.run_cmd(VELA, "map", src, "--json").stdout)
        entry = next(s for s in graph["symbols"] if s["name"] == "handle")
        self.assertEqual(entry["callers"], ["main"])

    def test_dispatch_and_failure(self):
        exe = self.build("""
import net
fn send(mut peer: Socket) {
    bytesOut = [255]
    sent = net.write(mut peer, bytesOut, 0, 1)
    if !sent.ok { fail(sent.error) }
}
fn crash(mut peer: Socket) { fail("isolated") }
fn main() {
    s = net.socket()
    c = net.socket()
    p = net.socket()
    net.listen(mut s, "127.0.0.1", 0)?
    deadline = net.now() + 2000
    net.connect(mut c, "127.0.0.1", net.port(s)?)?
    net.wait(mut c, true, deadline)?
    net.wait(mut s, false, deadline)?
    net.accept(mut s, mut p)?
    net.dispatch(mut p, send)?
    buf = bytes(1)
    bad = net.write(mut p, buf, 0, 1)
    print(bad.ok)
    print(net.join(mut p, deadline)?)
    net.wait(mut c, false, deadline)?
    print(net.read(mut c, mut buf, 0, 1)?)
    print(buf[0])
    net.spawn(mut p, crash)?
    print(net.join(mut p, deadline)?)
}
""")
        result = self.run_cmd(exe)
        self.assertEqual(result.stdout, "false\n0\n1\n255\n1\n")
        self.assertEqual(result.stderr, "isolated\n")

    def test_limit_timeout_and_cancellation(self):
        source = """
import net
fn wait(mut ch: Socket) {
    nested = net.socket()
    r = net.spawn(mut nested, wait)
    if r.error != "nested worker" { fail("unexpected child") }
    ready = net.wait(mut ch, false, net.now() + 5000)
}
fn main() {
"""
        for i in range(16):
            source += f"ch{i} = net.socket()\nnet.spawn(mut ch{i}, wait)?\n"
        source += """
    other = net.socket()
    full = net.spawn(mut other, wait)
    print(full.error)
    expired = net.join(mut ch0, net.now())
    print(expired.error)
    net.cancel(mut ch0)
    net.spawn(mut other, wait)?
    net.close(mut other)
}
"""
        self.assertEqual(self.run_cmd(self.build(source)).stdout, "worker limit\ntimeout\n")

    def test_bad_handler(self):
        (self.base / "bad.vel").write_text("""
import net
fn worker(s: Socket) {}
fn main() {
    s = net.socket()
    net.spawn(mut s, worker)?
}
""")
        out = self.run_cmd(VELA, "check", "bad.vel", "--json", status=1)
        self.assertEqual(json.loads(out.stdout)["code"], "type_mismatch")


if __name__ == "__main__":
    unittest.main(verbosity=2)
