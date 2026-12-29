"""Loopback HTTP, process channels and cooperative cancellation."""
from pathlib import Path
import json
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA


HANDLER = """fn handle(mut q: Reactor, mut s: Socket, mut data: u8[], mut state: u64[],
                    key: u64, event: u64) -> u64"""
ARGS = "fn(mut Reactor, mut Socket, mut u8[], mut u64[], u64, u64) -> u64"


class Reactor(NativeCase):
    def program(self, body, main, extra=""):
        src = f"import net\n{extra}\n{HANDLER} {{\n{body}\n}}\nfn main() {{\n{main}\n}}\n"
        return self.run_cmd(self.build(src)).stdout

    def test_identity_is_stable_across_moves_and_callbacks(self):
        out = self.program("""
            print(net.id(q) == key)
            return net.done()
        """, """
            a = net.reactor()
            b = net.reactor()
            first = identify(a)
            if first == 0 || first == net.id(b) { fail("reactor collision") }
            net.at(mut a, first, net.now(), handle)?
            net.at(mut b, first, net.now(), handle)?
            q = move a
            if net.id(q) != first { fail("identity lost on move") }
            net.abort(mut b, first)?
            print(net.pending(q))
            net.step(mut q, net.now() + 100)?
            previous = net.id(b)
            for i in 0..2048 {
                fresh = net.reactor()
                current = net.id(fresh)
                if current == previous || current == first { fail("reused reactor identity") }
                previous = current
            }
        """, "fn identify(q: Reactor) -> u64 { return net.id(q) }")
        self.assertEqual(out, "1\ntrue\n")

    def test_fragmented_http(self):
        src = VELA.parent / "examples/async/main.vel"
        self.assertEqual(self.run_cmd(VELA, "run", src).stdout, "served 2\nserved 1\n")
        index = json.loads(self.run_cmd(VELA, "map", src, "--json").stdout)
        symbols = {s["name"]: s for s in index["symbols"]}
        self.assertEqual(symbols["routes.incoming"]["callers"], ["main"])
        self.assertEqual(symbols["routes.health"]["callers"], ["routes.incoming"])
        self.assertIn("mut q: Reactor", symbols["routes.health"]["signature"])
        self.assertIn("net.schedule", symbols["routes.incoming"]["builtins"])

    def test_worker_results(self):
        src = VELA.parent / "examples/async/jobs.vel"
        self.assertEqual(self.run_cmd(VELA, "run", src).stdout, "42\n42\n")

    def test_deadlines_move_and_forwarding(self):
        out = self.program("""
            print(event == net.timer())
            print(data.len)
            print(state.len)
            return net.done()
        """, """
            a = net.reactor()
            deadline = net.now() + 10
            arm(mut a, handle, deadline)?
            q = move a
            print(net.step(mut q, deadline)?)
            print(net.pending(q))
            empty = net.step(mut q, deadline)
            print(empty.error)
        """, f"""
            fn arm(mut q: Reactor, handler: {ARGS}, end: u64) -> Result<u64> {{
                return net.at(mut q, 0xffffffffffffffff, end, handler)
            }}
        """)
        self.assertEqual(out, "true\n0\n8\n18446744073709551615\n0\nempty reactor\n")

    def test_task_fairness_and_persistent_storage(self):
        out = self.program("""
            if event == net.timer() { return net.done() }
            if event != net.writable() { fail("unexpected event") }
            if state[7] == 0 {
                if data[7] != 0 { fail("dirty task buffer") }
                state[7] = key
                data[7] = key
                return net.writable()
            }
            if state[7] != key || data[7] != key { fail("lost task state") }
            return net.done()
        """, """
            q = net.reactor()
            end = net.now() + 5000
            s = net.socket()
            for i in 1..4 {
                net.bind(mut s, "127.0.0.1", 0)?
                net.schedule(mut q, mut s, i, true, end, 8, handle)?
            }
            net.at(mut q, 4, net.now(), handle)?
            while net.pending(q) > 0 { print(net.step(mut q, end)?) }
        """)
        self.assertEqual(out, "1\n2\n3\n4\n1\n2\n3\n")

    def test_ready_stream_rotation_and_key_reuse(self):
        # All three streams are already readable. Cancel the second and
        # reuse its key for a timer while the remaining read hints are live.
        out = self.program("""
            if event == net.timer() {
                print(99)
                return net.done()
            }
            if event != net.readable() { fail("unexpected event") }
            received = net.read(mut s, mut data, 0, 1)
            if !received.ok || received.value != 1 { fail("missing payload") }
            print(key * 10 + data[0])
            if key == 1 && data[0] == 1 {
                removed = net.abort(mut q, 2)
                if !removed.ok { fail(removed.error) }
                timer = net.at(mut q, 2, net.now(), handle)
                if !timer.ok { fail(timer.error) }
            }
            if data[0] == 1 { return net.readable() }
            return net.done()
        """, """
            q = net.reactor()
            listen = net.socket()
            net.listen(mut listen, "127.0.0.1", 0)?
            end = net.now() + 5000
            payload = [1, 2]
            for i in 1..4 {
                sender = net.socket()
                peer = net.socket()
                net.connect(mut sender, "127.0.0.1", net.port(listen)?)?
                net.wait(mut sender, true, end)?
                net.wait(mut listen, false, end)?
                net.accept(mut listen, mut peer)?
                net.write(mut sender, payload, 0, 2)?
                net.wait(mut peer, false, end)?
                net.schedule(mut q, mut peer, i, false, end, 1, handle)?
            }
            while net.pending(q) > 0 { net.step(mut q, end)? }
        """)
        self.assertEqual(out, "11\n31\n99\n12\n32\n")

    def test_batch_rotation_and_reuse(self):
        # The second and third registrations can already have readiness
        # hints when the first is removed. Reuse descriptors in a new round.
        out = self.program("""
            if event != net.readable() { fail("unexpected event") }
            part = net.read(mut s, mut data, 0, 1)
            if !part.ok { fail(part.error) }
            if part.value == 0 {
                print(key * 100 + state[0])
                return net.done()
            }
            state[0] = state[0] + data[0]
            return net.readable()
        """, """
            q = net.reactor()
            listen = net.socket()
            net.listen(mut listen, "127.0.0.1", 0)?
            end = net.now() + 5000
            payload = [0, 0]
            for round in 0..2 {
                for key in 1..4 {
                    sender = net.socket()
                    peer = net.socket()
                    net.connect(mut sender, "127.0.0.1", net.port(listen)?)?
                    net.wait(mut sender, true, end)?
                    net.wait(mut listen, false, end)?
                    net.accept(mut listen, mut peer)?
                    net.readBatch(mut peer, 32768)?
                    net.schedule(mut q, mut peer, key, false, end, 1, handle)?
                    payload[0] = key
                    payload[1] = round
                    if net.write(mut sender, payload, 0, 2)? != 2 { fail("short send") }
                    net.close(mut sender)
                }
                while net.pending(q) > 0 { net.step(mut q, end)? }
            }
        """)
        self.assertEqual(sorted(out.splitlines()), ["101", "102", "202", "203", "303", "304"])

    @unittest.skipUnless(sys.platform == "darwin", "Darwin TCP read filter")
    def test_short_batch_and_queue_exhaustion(self):
        # The sender stays open after writing two bytes. A reactor that
        # insists on a full batch will miss the byte before the deadline.
        exe = self.build("import net\n" + HANDLER + """ {
            if event != net.readable() { fail("missing readiness") }
            part = net.read(mut s, mut data, 0, 1)
            if !part.ok || part.value != 1 { fail("missing byte") }
            print(data[0])
            if state[0] == 0 {
                state[0] = 1
                hint = net.readBatch(mut s, 65536)
                if !hint.ok { fail(hint.error) }
                return net.readable()
            }
            return net.done()
        }
        fn main() {
            q = net.reactor()
            listener = net.socket()
            sender = net.socket()
            reader = net.socket()
            net.listen(mut listener, "127.0.0.1", 0)?
            end = net.now() + 3000
            net.connect(mut sender, "127.0.0.1", net.port(listener)?)?
            net.wait(mut sender, true, end)?
            net.wait(mut listener, false, end)?
            net.accept(mut listener, mut reader)?
            net.readBatch(mut reader, 32768)?
            net.schedule(mut q, mut reader, 7, false, end, 1, handle)?
            idle = net.step(mut q, net.now())
            print(idle.error)
            payload = [255, 61]
            if net.write(mut sender, payload, 0, 2)? != 2 { fail("short send") }
            print(net.step(mut q, end)?)
            print(net.step(mut q, end)?)
            print(net.pending(q))
        }
        """)
        expected = "timeout\n255\n7\n61\n7\n0\n"
        self.assertEqual(self.run_cmd(exe).stdout, expected)
        # Standard streams plus three sockets leave no descriptor for
        # a kqueue. The poll fallback still has to dispatch the byte.
        limit = ("import os, resource, sys; "
                 "resource.setrlimit(resource.RLIMIT_NOFILE, (6, 6)); "
                 "os.execv(sys.argv[1], sys.argv[1:])")
        self.assertEqual(self.run_cmd(sys.executable, "-c", limit, exe).stdout, expected)

    @unittest.skipUnless(sys.platform == "darwin", "Darwin TCP read filter")
    def test_partial_batch_beside_busy_reader(self):
        # Both senders stay open. Request one byte from the already
        # full reader on each turn. The other reader never fills a batch.
        out = self.program("""
            if event != net.readable() { fail("starved reader") }
            part = net.read(mut s, mut data, 0, 1)
            if !part.ok || part.value != 1 { fail("missing payload") }
            if key == 1 { return net.readable() }
            print(data[0])
            return net.done()
        """, """
            q = net.reactor()
            listen = net.socket()
            net.listen(mut listen, "127.0.0.1", 0)?
            end = net.now() + 3000
            busy = net.socket()
            slow = net.socket()
            fill(mut listen, mut busy, mut q, 1, 8192, end)?
            fill(mut listen, mut slow, mut q, 2, 1, end)?
            turns = 0
            while turns < 64 && net.pending(q) == 2 {
                net.step(mut q, end)?
                turns = turns + 1
            }
            if net.pending(q) != 1 { fail("partial batch starved") }
            net.abort(mut q, 1)?
        """, """
            fn fill(mut listen: Socket, mut sender: Socket, mut q: Reactor, key: u64,
                    count: u64, end: u64) -> Result<u64> {
                reader = net.socket()
                net.connect(mut sender, "127.0.0.1", net.port(listen)?)?
                net.wait(mut sender, true, end)?
                net.wait(mut listen, false, end)?
                net.accept(mut listen, mut reader)?
                payload = heap(count)
                payload[0] = 77
                if net.write(mut sender, payload, 0, count)? != count { fail("short send") }
                net.wait(mut reader, false, end)?
                net.readBatch(mut reader, 1024)?
                return net.schedule(mut q, mut reader, key, false, end, 1, handle)
            }
        """)
        self.assertEqual(out, "77\n")

    def test_registration_is_transactional(self):
        out = self.program("""
            print(event == net.expired())
            return net.readable()
        """, """
            q = net.reactor()
            s = net.socket()
            bad = net.schedule(mut q, mut s, 0, false, 0, 0, handle)
            print(bad.error)
            net.bind(mut s, "127.0.0.1", 0)?
            port = net.port(s)?
            net.at(mut q, 0, 0, handle)?
            duplicate = net.schedule(mut q, mut s, 0, false, 0, 0, handle)
            print(duplicate.error)
            large = net.schedule(mut q, mut s, 1, false, 0, 0xffffffffffffffff, handle)
            print(large.error)
            print(net.port(s)? == port)
            net.schedule(mut q, mut s, 1, false, 0, 0, handle)?
            reset = net.port(s)
            print(reset.error)
            net.abort(mut q, 0)?
            print(net.step(mut q, 0)?)
            print(net.pending(q))
            net.bind(mut s, "127.0.0.1", port)?
        """)
        self.assertEqual(out, "invalid socket state\nduplicate task\ntask buffer limit\n"
                              "true\ninvalid socket state\ntrue\n1\n0\n")

    def test_cancel_during_step_and_reentrant_calls(self):
        out = self.program("""
            again = net.step(mut q, 0)
            print(again.error)
            bad = net.abort(mut q, key)
            print(bad.error)
            cancelled = net.abort(mut q, 2)
            print(cancelled.value)
            return net.done()
        """, """
            q = net.reactor()
            net.at(mut q, 1, 0, handle)?
            net.at(mut q, 2, 0, handle)?
            net.step(mut q, 0)?
            missing = net.abort(mut q, 2)
            print(missing.error)
            print(net.pending(q))
        """)
        self.assertEqual(out, "reactor already running\nreturn net.done() to stop this task\n"
                              "2\nunknown task\n0\n")

    def test_limit_timeout_and_invalid_action(self):
        out = self.program("""
            return 888
        """, """
            q = net.reactor()
            end = 0xffffffffffffffff
            for i in 0..256 { net.at(mut q, i, end, handle)? }
            full = net.at(mut q, 256, end, handle)
            print(full.error)
            expired = net.step(mut q, net.now())
            print(expired.error)
            print(net.pending(q))
            for i in 0..256 { net.abort(mut q, i)? }
            s = net.socket()
            net.bind(mut s, "127.0.0.1", 0)?
            net.schedule(mut q, mut s, 0, true, end, 0, handle)?
            bad = net.step(mut q, net.now() + 5000)
            print(bad.error)
            print(net.pending(q))
        """)
        self.assertEqual(out, "task limit\ntimeout\n256\ninvalid task action\n0\n")

    def test_error_path_releases_descriptors(self):
        out = self.program("return net.done()", """
            for i in 0..1024 {
                result = attempt()
                if result.error != "timeout" { fail(result.error) }
            }
        """, """
            fn attempt() -> Result<u64> {
                q = net.reactor()
                s = net.socket()
                net.bind(mut s, "127.0.0.1", 0)?
                net.schedule(mut q, mut s, 1, false, 0xffffffffffffffff, 1024, handle)?
                return net.step(mut q, net.now())
            }
        """)
        self.assertEqual(out, "")

    def test_worker_cancel_reclaims_slots(self):
        out = self.program("""
            fail("cancelled callback ran")
            return net.done()
        """, """
            q = net.reactor()
            s = net.socket()
            for i in 0..18 {
                net.spawn(mut s, child)?
                net.schedule(mut q, mut s, i, false, net.now() + 5000, 0, handle)?
                net.abort(mut q, i)?
            }
            print(net.pending(q))
        """, """
            fn child(mut s: Socket) { r = net.wait(mut s, false, net.now() + 5000) }
        """)
        self.assertEqual(out, "0\n")

    def test_checked_loans_and_callbacks(self):
        for body, code in [
            ("fn f() -> Reactor { return net.reactor() }", "reactor_escape"),
            ("fn f() { net.reactor() }", "reactor_owner"),
            ("fn f(q: Reactor) { r = net.step(mut q, 0) }", "read_only"),
            ("fn f(q: Reactor) { other = q }", "buffer_copy"),
            ("fn f(q: Reactor) { other = move q }", "move_scope"),
            ("fn f(mut q: Reactor) { r = net.step(q, 0) }", "borrow_mode"),
            ("fn f(mut q: Reactor) { r = net.pending(mut q) }", "borrow_mode"),
            ("fn f(q: Socket) { r = net.pending(q) }", "type_mismatch"),
            ("fn f(q: Reactor) { r = net.port(q) }", "type_mismatch"),
            ("fn f(mut q: Reactor) { r = net.at(mut q, 1, 0, f) }", "type_mismatch"),
            ("fn f(mut q: Reactor, other: Reactor) { f(mut q, q) }", "borrow_conflict"),
        ]:
            with self.subTest(body=body):
                (self.base / "x.vel").write_text(f"import net\n{body}\n")
                result = self.run_cmd(VELA, "check", "x.vel", "--json", status=1)
                self.assertEqual(json.loads(result.stdout)["code"], code)


if __name__ == "__main__":
    unittest.main(verbosity=2)
