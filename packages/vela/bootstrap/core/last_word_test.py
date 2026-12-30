"""Typed replies belong to their reactor and survive later completions."""
from pathlib import Path
import subprocess
import tempfile
import unittest

from toolchain import ROOT


SOURCE = """
import net

fn number(s: string) -> Result<u64> {
    if s == "reject" { return failure("rejected") }
    if s == "zero" { return success(0) }
    return success(~0)
}

fn echo(s: string) -> Result { return success(s) }
fn ignore(mut q: Reactor, key: u64, reply: Result) {}

fn done(mut q: Reactor, key: u64, reply: Result<u64>) {
    last = net.lastWord(q)
    if last.ok != reply.ok || last.error != reply.error || last.value != reply.value {
        fail("reply unavailable in callback")
    }
}

fn send(mut q: Reactor, s: string) -> Result<u64> {
    end = net.now() + 5000
    net.submitWord(mut q, 1, s, end, number, done)?
    while net.pending(q) != 0 { net.step(mut q, end)? }
    return net.lastWord(q)
}

fn main() {
    a = net.reactor()
    b = net.reactor()
    blank = net.lastWord(a)
    if blank.ok || blank.error != "no word reply" { fail("unexpected result") }
    old = send(mut a, "reject")
    if old.ok || old.error != "rejected" { fail("lost provider error") }
    if send(mut b, "zero")? != 0 { fail("zero") }
    end = net.now() + 5000
    net.submit(mut b, 7, "hello", end, echo, ignore)?
    while net.pending(b) > 0 { net.step(mut b, end)? }
    if send(mut a, "max")? != ~0 { fail("max") }
    if old.error != "rejected" || net.lastWord(b)? != 0 || net.lastWord(a)? != ~0 {
        fail("reply escaped between reactors")
    }
    print("ok")
}
"""


class LastWord(unittest.TestCase):
    def invoke(self, command, source):
        with tempfile.TemporaryDirectory() as work:
            program = Path(work) / "main.vel"
            program.write_text(source)
            return subprocess.run([ROOT / "vela", command, program], text=True,
                                  capture_output=True, timeout=120)

    def test_isolation(self):
        p = self.invoke("run", SOURCE)
        self.assertEqual(p.returncode, 0, (p.stdout, p.stderr))
        self.assertEqual(p.stdout, "ok\n")

    def test_opaque_reactor(self):
        for code in ("q = array(4105)\nnet.lastWord(q)?", "take(net.lastWord)"):
            p = self.invoke("check", "import net\nfn take(f: fn(u64[]) -> Result<u64>) {}\n"
                            "fn main() {\n" + code + "\n}\n")
            self.assertNotEqual(p.returncode, 0, code)


if __name__ == "__main__":
    unittest.main()
