"""Typed Result<u64> jobs: word framing, exactly-once completion and cancellation."""
import json


class TypedJobCases:
    def typed(self, job, complete, main, extra=""):
        src = f"""import net
{extra}
fn measure(payload: string) -> Result<u64> {{
{job}
}}
fn done(mut q: Reactor, key: u64, reply: Result<u64>) {{
{complete}
}}
fn main() {{
    q = net.reactor()
    end = net.now() + 5000
{main}
}}
"""
        return self.run_cmd(self.build(src))

    def test_typed_word_boundaries_failure_and_crash(self):
        p = self.typed("""
            if payload == "" { return failure("empty") }
            if payload == "crash" { fail("isolated") }
            if payload == "zero" { return success(0) }
            if payload == "max" { return success(18446744073709551615) }
            return success(payload.len)
        """, """
            if reply.ok { print(text(key) + "=" + text(reply.value)) } else { print(text(key) + "!" + reply.error) }
        """, """
            net.limit(mut q, 1)?
            net.submitWord(mut q, 0, "Açores", end, measure, done)?
            net.submitWord(mut q, 1, "", end, measure, done)?
            net.submitWord(mut q, 2, "zero", end, measure, done)?
            net.submitWord(mut q, 3, "max", end, measure, done)?
            net.submitWord(mut q, 4, "crash", end, measure, done)?
            net.submitWord(mut q, 5, "after", end, measure, done)?
            while net.pending(q) > 0 { net.step(mut q, end)? }
            if net.running(q) != 0 { fail("unreleased job") }
        """)
        # Zero bytes inside the word must not be treated as text.
        self.assertEqual(p.stdout.splitlines(), [
            "0=7", "1!empty", "2=0", "3=18446744073709551615",
            "4!worker ended without a reply", "5=5"])
        self.assertEqual(p.stderr, "isolated\n")

    def test_typed_completion_once_abort_and_timeout(self):
        p = self.typed("""
            if payload == "stall" {
                s = net.socket()
                net.bind(mut s, "127.0.0.1", 0)?
                net.wait(mut s, false, net.now() + 60000)?
            }
            return success(payload.len)
        """, """
            print(text(key) + ":" + text(reply.value) + ":" + reply.error)
            if key == 1 {
                cancelled = net.abort(mut q, 2)
                queued = net.submitWord(mut q, 4, "tail", net.now() + 5000, measure, done)
                if !cancelled.ok || !queued.ok { fail("callback lost control") }
            }
        """, """
            net.limit(mut q, 1)?
            net.submitWord(mut q, 1, "a", end, measure, done)?
            net.submitWord(mut q, 2, "queued", end, measure, done)?
            net.submitWord(mut q, 3, "stall", net.now() + 200, measure, done)?
            again = net.submitWord(mut q, 3, "dup", end, measure, done)
            if again.ok { fail("duplicate key") }
            while net.pending(q) > 0 { net.step(mut q, end)? }
            net.submitWord(mut q, 5, "stall", end, measure, done)?
            started = net.step(mut q, net.now())
            if started.error != "timeout" { fail("stall finished") }
            if net.running(q) != 1 { fail("not running") }
            net.abort(mut q, 5)?
            if net.pending(q) != 0 || net.running(q) != 0 { fail("abort leaked") }
            net.submitWord(mut q, 6, "scope", end, measure, done)?
        """)
        # Each key completes once. Aborted jobs and scope cleanup skip completion.
        self.assertEqual(p.stdout.splitlines(), ["1:1:", "3:0:timeout", "4:4:"])

    def test_typed_pool_reuse_and_mixed_providers(self):
        p = self.typed("""
            return success(net.workerId())
        """, """
            if !reply.ok || reply.value == 0 { fail("bad worker") }
            print("w" + text(reply.value))
        """, """
            net.pool(mut q, 1)?
            for i in 0..3 { net.submitWord(mut q, i, "x", end, measure, done)? }
            net.submit(mut q, 9, "text", end, label, shown)?
            net.submitWord(mut q, 10, "x", end, measure, done)?
            while net.pending(q) > 0 { net.step(mut q, end)? }
        """, """
            fn label(s: string) -> Result { return success("t" + s) }
            fn shown(mut q: Reactor, key: u64, reply: Result) { print(reply.value + reply.error) }
        """)
        lines = p.stdout.splitlines()
        self.assertEqual(lines[3], "ttext")
        self.assertEqual(len(set(lines[:3])), 1)
        self.assertNotEqual(lines[4], lines[0])

    def test_typed_callback_signatures(self):
        bad = self.base / "bad.vel"
        bad.write_text("""import net
fn measure(payload: string) -> Result { return success(payload) }
fn done(mut q: Reactor, key: u64, reply: Result<u64>) {}
fn main() {
    q = net.reactor()
    net.submitWord(mut q, 1, "x", net.now() + 100, measure, done)?
}
""")
        from native_case import VELA
        p = self.run_cmd(VELA, "check", bad, "--json", status=1)
        found = [(d["code"], d["message"]) for d in json.loads(p.stdout)["diagnostics"]]
        self.assertEqual(len(found), 1, found)
        self.assertEqual(found[0][0], "type_mismatch")
        self.assertIn("Result<u64>", found[0][1])
