"""Bounded process jobs with asynchronous completion and socket handoff."""
import json
from pathlib import Path
import sys
import unittest

from job_pool import PoolCases
from typed_jobs import TypedJobCases

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


class Jobs(PoolCases, TypedJobCases, NativeCase):
    def program(self, job, complete, main, extra=""):
        src = f"""import net
{extra}
fn run(payload: string) -> Result {{
{job}
}}
fn complete(mut q: Reactor, key: u64, reply: Result) {{
{complete}
}}
fn main() {{
    q = net.reactor()
    end = net.now() + 5000
{main}
}}
"""
        return self.run_cmd(self.build(src))

    def test_pool_example(self):
        src = VELA.parent / "examples/async/pool.vel"
        self.assertEqual(self.run_cmd(VELA, "run", src).stdout, "Hello, Pico\nHello, Faial\n")

    def test_sqlite_to_http(self):
        src = VELA.parent / "examples/async/providers.vel"
        self.assertEqual(self.run_cmd(VELA, "run", src).stdout, "Pico\n")
        index = json.loads(self.run_cmd(VELA, "map", src, "--json").stdout)
        render = next(s for s in index["symbols"] if s["name"] == "render")
        self.assertEqual(render["calls"], ["finish", "lookup", "net.done", "net.expired",
                                          "net.park", "net.resumed", "net.writable"])

    def test_success_failure_and_crash(self):
        p = self.program("""
            if payload == "1" { return failure("missing") }
            if payload == "2" { fail("isolated") }
            if payload == "3" { return success("") }
            return success("Açores " + payload)
        """, """
            print(text(key) + ":" + reply.value + ":" + reply.error)
        """, """
            net.limit(mut q, 2)?
            for i in 0..10 {
                payload = text(i)
                net.submit(mut q, i, payload, end, run, complete)?
                payload = "reassigned"
            }
            while net.pending(q) > 0 { net.step(mut q, end)? }
            if net.running(q) != 0 { fail("unreleased job") }
        """)
        expected = [f"{i}:Açores {i}:" for i in range(10)]
        expected[1:4] = ["1::missing", "2::worker ended without a reply", "3::"]
        self.assertCountEqual(p.stdout.splitlines(), expected)
        self.assertEqual(p.stderr, "isolated\n")

    def test_queue_limit_and_cancellation(self):
        p = self.program("""
            if payload == "slow" {
                s = net.socket()
                net.bind(mut s, "127.0.0.1", 0)?
                net.wait(mut s, false, net.now() + 60000)?
            }
            return success(payload)
        """, """
            print(reply.value)
        """, """
            tooFew = net.limit(mut q, 0)
            tooMany = net.limit(mut q, 17)
            if tooFew.ok || tooMany.ok { fail("bad limit") }
            net.limit(mut q, 2)?
            net.at(mut q, 99, 0, cancel)?
            for i in 0..3 { net.submit(mut q, i, "slow", end, run, complete)? }
            net.submit(mut q, 3, "alive", end, run, complete)?
            duplicate = net.submit(mut q, 3, "", end, run, complete)
            print(duplicate.error)
            while net.pending(q) > 0 { net.step(mut q, end)? }
        """, """
            fn cancel(mut q: Reactor, mut s: Socket, mut data: u8[], mut state: u64[],
                      key: u64, event: u64) -> u64 {
                print(net.running(q))
                lower = net.limit(mut q, 1)
                print(lower.error)
                for i in 0..3 {
                    outcome = net.abort(mut q, i)
                    if !outcome.ok { fail(outcome.error) }
                }
                print(net.running(q))
                return net.done()
            }
        """)
        self.assertEqual(p.stdout, "duplicate task\n2\njobs already running\n0\nalive\n")

    def test_deadlines_and_recovery(self):
        p = self.program("""
            if payload == "expire" {
                s = net.socket()
                net.bind(mut s, "127.0.0.1", 0)?
                net.wait(mut s, false, net.now() + 60000)?
            }
            return success(payload)
        """, """
            print(text(key) + ":" + reply.value + reply.error)
        """, """
            net.limit(mut q, 1)?
            net.submit(mut q, 0, "queued", 0, run, complete)?
            net.submit(mut q, 1, "expire", net.now() + 30, run, complete)?
            net.submit(mut q, 2, "done", end, run, complete)?
            while net.pending(q) > 0 { net.step(mut q, end)? }
        """)
        self.assertEqual(p.stdout, "0:timeout\n1:timeout\n2:done\n")

    def test_large_framed_messages(self):
        p = self.program("""
            if payload.len == 65536 { return success(payload) }
            return success(payload + payload + "!")
        """, """
            if reply.ok {
                data = reply.value
                print(data.len)
            } else {
                print(reply.error)
            }
        """, """
            data = "a"
            for i in 0..15 { data = data + data }
            net.submit(mut q, 1, data + data, end, run, complete)?
            net.submit(mut q, 2, data, end, run, complete)?
            large = net.submit(mut q, 3, data + data + "!", end, run, complete)
            print(large.error)
            while net.pending(q) > 0 { net.step(mut q, end)? }
        """)
        self.assertCountEqual(p.stdout.splitlines(), [
            "65536", "job input exceeds 65536 bytes", "job output exceeds 65536 bytes"
        ])

    def test_parked_capacity_and_deadline(self):
        p = self.program('return success(payload)', '', """
            s = net.socket()
            net.bind(mut s, "127.0.0.1", 0)?
            net.schedule(mut q, mut s, 1, true, end, 2, pause)?
            early = net.resume(mut q, 1, "")
            print(early.error)
            net.step(mut q, end)?
            noSpin = net.step(mut q, net.now())
            print(noSpin.error)
            large = net.resume(mut q, 1, "abc")
            print(large.error)
            print(net.resume(mut q, 1, "é")?)
            net.step(mut q, end)?
            missing = net.resume(mut q, 1, "")
            print(missing.error)
        """, """
            fn pause(mut q: Reactor, mut s: Socket, mut data: u8[], mut state: u64[],
                     key: u64, event: u64) -> u64 {
                if event == net.writable() { return net.park() }
                if event != net.resumed() { fail("missing reply") }
                print(state[7])
                print(data[0])
                return net.done()
            }
        """)
        self.assertEqual(p.stdout, "task is not parked\ntimeout\nreply exceeds task capacity\n"
                                   "1\n2\n195\nunknown task\n")

    def test_static_callback_contracts(self):
        for run, done, code in [
            ("complete", "complete", "type_mismatch"),
            ("work", "work", "type_mismatch"),
            ("fn[](s) { return success(s) }", "complete", "closure_escape"),
            ("work", "fn[](mut q, k, reply) {}", "closure_escape"),
        ]:
            with self.subTest(run=run, done=done):
                (self.base / "x.vel").write_text(f"""
                    import net
                    fn work(s: string) -> Result {{ return success(s) }}
                    fn complete(mut q: Reactor, key: u64, reply: Result) {{}}
                    fn main() {{
                        q = net.reactor()
                        net.submit(mut q, 0, "", 0, {run}, {done})?
                    }}
                """)
                result = self.run_cmd(VELA, "check", "x.vel", "--json", status=1)
                self.assertEqual(json.loads(result.stdout)["code"], code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
