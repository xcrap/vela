"""Reusable worker coverage for the native jobs runner."""


class PoolCases:
    def test_pool_reuses_only_matching_provider_and_reactor(self):
        p = self.program('return success(text(net.workerId()) + ":" + payload)', """
            if !reply.ok || net.running(q) != 0 { fail("unexpected result") }
            print(reply.value)
        """, """
            if net.workerId() != 0 { fail("parent has worker ID") }
            over = net.pool(mut q, 17)
            if over.ok { fail("too many workers") }
            net.pool(mut q, 1)?
            for i in 0..3 {
                value = "é" + text(i)
                net.submit(mut q, i, value, end, run, complete)?
                value = "changed"
            }
            while net.pending(q) > 0 { net.step(mut q, end)? }
            other = net.reactor()
            net.pool(mut other, 1)?
            net.submit(mut other, 1, "other", end, run, complete)?
            net.step(mut other, end)?
            net.submit(mut q, 1, "again", end, run, complete)?
            net.step(mut q, end)?
            net.submit(mut q, 1, "swap", end, different, complete)?
            net.step(mut q, end)?
            net.pool(mut q, 0)?
            for i in 0..2 {
                net.submit(mut q, i, "single", end, different, complete)?
                net.step(mut q, end)?
            }
        """, """
            fn different(s: string) -> Result { return success(text(net.workerId()) + ":alt-" + s) }
        """)
        ids, values = zip(*(line.split(":") for line in p.stdout.splitlines()))
        self.assertEqual(values, ("é0", "é1", "é2", "other", "again", "alt-swap",
                                  "alt-single", "alt-single"))
        self.assertNotIn("0", ids)
        self.assertEqual([ids[i] for i in (1, 2, 4)], [ids[0]] * 3)
        self.assertEqual(len(set(ids)), 5)

    def test_pool_replacement_and_no_replay(self):
        p = self.program("""
            if payload == "crash" { fail("isolated") }
            if payload == "error" { return failure("handled") }
            if payload == "stall" {
                s = net.socket()
                net.bind(mut s, "127.0.0.1", 0)?
                net.wait(mut s, false, net.now() + 60000)?
            }
            child = net.reactor()
            nested = net.pool(mut child, 1)
            if nested.error != "nested worker" { fail("unexpected pool") }
            return success(text(net.workerId()))
        """, """
            print(reply.value + reply.error)
        """, """
            net.pool(mut q, 1)?
            net.submit(mut q, 1, "first", end, run, complete)?
            net.submit(mut q, 2, "error", end, run, complete)?
            net.submit(mut q, 3, "second", end, run, complete)?
            net.submit(mut q, 4, "crash", end, run, complete)?
            net.submit(mut q, 5, "third", end, run, complete)?
            while net.pending(q) > 0 { net.step(mut q, end)? }
            net.submit(mut q, 6, "stall", net.now() + 40, run, complete)?
            net.submit(mut q, 7, "last", end, run, complete)?
            while net.pending(q) > 0 { net.step(mut q, end)? }
        """)
        a, error, b, crash, c, timeout, d = p.stdout.splitlines()
        self.assertEqual((error, crash, timeout), ("handled", "worker ended without a reply", "timeout"))
        self.assertEqual(p.stderr, "isolated\n")
        self.assertEqual(a, b)
        self.assertEqual(len(set((a, c, d))), 3)

    def test_pool_partial_frames_and_aborts(self):
        p = self.program("""
            if payload == "block" {
                s = net.socket()
                net.bind(mut s, "127.0.0.1", 0)?
                net.wait(mut s, false, net.now() + 60000)?
            }
            return success(payload)
        """, """
            if !reply.ok { fail(reply.error) }
            data = reply.value
            for b in data { if b != 97 { fail("corrupt payload") } }
            print(data.len)
        """, """
            net.pool(mut q, 1)?
            data = "a"
            for i in 0..16 { data = data + data }
            net.submit(mut q, 1, "", end, run, complete)?
            for i in 2..6 { net.submit(mut q, i, data, end, run, complete)? }
            net.submit(mut q, 6, "", end, run, complete)?
            while net.pending(q) > 0 { net.step(mut q, end)? }
            net.at(mut q, 20, 0, cancel)?
            net.submit(mut q, 7, "block", end, run, complete)?
            net.submit(mut q, 8, "block", end, run, complete)?
            net.submit(mut q, 9, "a", end, run, complete)?
            while net.pending(q) > 0 { net.step(mut q, end)? }
        """, """
            fn cancel(mut q: Reactor, mut s: Socket, mut data: u8[], mut state: u64[],
                      key: u64, event: u64) -> u64 {
                if net.running(q) != 1 { fail("wrong active count") }
                change = net.pool(mut q, 0)
                if change.error != "jobs already running" { fail("changed live pool") }
                active = net.abort(mut q, 7)
                queued = net.abort(mut q, 8)
                if !active.ok || !queued.ok || net.running(q) != 0 { fail("cancel failed") }
                return net.done()
            }
        """)
        self.assertEqual(p.stdout.splitlines(), ["0"] + ["65536"] * 4 + ["0", "1"])

    def test_pool_shares_the_process_limit_with_channels(self):
        p = self.program('return success(text(net.workerId()))', """
            if !reply.ok { fail(reply.error) }
            print(reply.value)
        """, """
            net.pool(mut q, 16)?
            for i in 0..16 { net.submit(mut q, i, "", end, run, complete)? }
            while net.pending(q) > 0 { net.step(mut q, end)? }
            s = net.socket()
            net.spawn(mut s, channel)?
            if net.join(mut s, end)? != 0 { fail("spawn failed") }
            net.limit(mut q, 1)?
            net.submit(mut q, 17, "", end, run, complete)?
            net.step(mut q, end)?
        """, "fn channel(mut s: Socket) {}")
        ids = p.stdout.splitlines()
        self.assertEqual(len(set(ids[:16])), 16)
        self.assertIn(ids[16], ids[:16])

    def test_pool_slow_provider_keeps_udp_responsive(self):
        p = self.program("""
            if payload == "block" {
                s = net.socket()
                net.bind(mut s, "127.0.0.1", 0)?
                net.wait(mut s, false, net.now() + 60000)?
            }
            return success(payload)
        """, "print(reply.value)", """
            net.pool(mut q, 1)?
            net.submit(mut q, 1, "block", end, run, complete)?
            net.submit(mut q, 2, "replacement", end, run, complete)?
            sender = net.socket()
            receiver = net.socket()
            net.bind(mut sender, "127.0.0.1", 0)?
            net.bind(mut receiver, "127.0.0.1", 0)?
            message = [42]
            net.sendTo(mut sender, message, 0, 1, "127.0.0.1", net.port(receiver)?)?
            net.schedule(mut q, mut receiver, 3, false, end, 1, receive)?
            while net.pending(q) > 0 { net.step(mut q, end)? }
        """, """
            fn receive(mut q: Reactor, mut s: Socket, mut data: u8[], mut state: u64[],
                       key: u64, event: u64) -> u64 {
                if event != net.readable() || net.running(q) != 1 { fail("blocked") }
                part = net.read(mut s, mut data, 0, 1)
                if !part.ok || part.value != 1 { fail("missing datagram") }
                print(data[0])
                cancelled = net.abort(mut q, 1)
                if !cancelled.ok { fail(cancelled.error) }
                return net.done()
            }
        """)
        self.assertEqual(p.stdout, "42\nreplacement\n")
