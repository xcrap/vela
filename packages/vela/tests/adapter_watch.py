"""Adapter-owned connections can wake a Vela reactor without surrendering I/O."""
import json
import sys
from native_case import NativeCase, VELA


ADAPTER = r"""
#include "vela.h"
#include <sys/socket.h>
#include <fcntl.h>
#include <unistd.h>
#include <stdlib.h>

static int pair[2] = {-1,-1};
vx_count vx_ext_watch(vx_socket *slot, uint64_t which) {
    if (pair[0] == -1 && socketpair(AF_UNIX, SOCK_STREAM, 0, pair)) abort();
    if (which == 9) return vx_net_watch_fd(slot, -1);
    if (which == 8) return vx_net_watch_fd(slot, pair[0]);
    if (which == 7) {
        int fd = open("/dev/null", O_RDONLY | O_NONBLOCK);
        if (fd < 0) abort();
        vx_count result = vx_net_watch_fd(slot, fd);
        close(fd);
        return result;
    }
    if (fcntl(pair[0], F_SETFL, O_NONBLOCK)) abort();
    return vx_net_watch_fd(slot, pair[0]);
}
uint64_t vx_ext_ready(void) { return write(pair[1], "A", 1) == 1; }
uint64_t vx_ext_consume(void) {
    unsigned char byte;
    return read(pair[0], &byte, 1) == 1 ? byte : 0;
}
uint64_t vx_ext_finish(void) {
    int flags = fcntl(pair[0], F_GETFL);
    close(pair[0]);
    close(pair[1]);
    return flags >= 0 && (flags & O_NONBLOCK);
}
"""


class AdapterWatch(NativeCase):
    def test_native_readiness(self):
        (self.base / "db.c").write_text(ADAPTER)
        (self.base / "db.link").write_text("input db.c\n")
        (self.base / "main.vel").write_text("""
import net
extern fn watch(mut slot: Socket, id: u64) -> Result<u64>
extern fn ready() -> u64
extern fn consume() -> u64
extern fn finish() -> u64

fn event(mut q: Reactor, mut s: Socket, mut data: u8[], mut state: u64[],
         key: u64, kind: u64) -> u64 {
    if key == 3 && kind == net.expired() {
        print("expired")
        return net.done()
    }
    if key != 1 { fail("unexpected event") }
    if kind == net.writable() {
        if ready() != 1 { fail("signal") }
        return net.readable()
    }
    if kind != net.readable() { fail("no readiness") }
    buf = bytes(1)
    readResult = net.read(mut s, mut buf, 0, 1)
    if readResult.ok { fail("direct read") }
    writeResult = net.write(mut s, buf, 0, 1)
    if writeResult.ok { fail("direct write") }
    print(consume())
    return net.done()
}

fn main() {
    q = net.reactor()
    s = net.socket()
    missing = watch(mut s, 9)
    if missing.ok { fail("negative descriptor") }
    blocking = watch(mut s, 8)
    if blocking.ok { fail("blocking descriptor") }
    watch(mut s, 1)?
    net.cancel(mut s)
    cancelled = watch(mut s, 1)
    if cancelled.ok { fail("watch after cancel") }
    net.close(mut s)
    file = watch(mut s, 7)
    if file.ok { fail("regular descriptor") }
    watch(mut s, 1)?
    busy = watch(mut s, 1)
    if busy.ok { fail("slot occupied") }
    end = net.now() + 5000
    net.schedule(mut q, mut s, 1, true, end, 0, event)?
    while net.pending(q) > 0 { net.step(mut q, end)? }
    for i in 0..1024 {
        watch(mut s, 1)?
        net.schedule(mut q, mut s, 2, false, end, 0, event)?
        net.abort(mut q, 2)?
    }
    watch(mut s, 1)?
    net.schedule(mut q, mut s, 3, false, net.now(), 0, event)?
    net.step(mut q, end)?
    print(ready())
    print(consume())
    print(finish())
}
""")
        out = self.run_cmd(VELA, "run", "main.vel", "--native", "db.link")
        self.assertEqual(out.stdout, "65\nexpired\n1\n65\n1\n")

    def test_mixed_adapter_without_network(self):
        # The same adapter may be linked from a program that never creates a Socket.
        (self.base / "db.c").write_text(ADAPTER + "\nuint64_t vx_ext_value(void) { return 7; }\n")
        (self.base / "db.link").write_text("input db.c\n")
        (self.base / "main.vel").write_text("extern fn value() -> u64\nfn main() { print(value()) }\n")
        result = self.run_cmd(VELA, "run", "main.vel", "--native", "db.link")
        self.assertEqual(result.stdout, "7\n")

    def test_plain_text_needs_no_socket_fallback(self):
        if sys.platform != "darwin":
            return  # Linux links its hosted runtime separately.
        (self.base / "main.vel").write_text('fn main() { print(arg(1) + "!") }\n')
        asm = self.run_cmd(VELA, "asm", "main.vel").stdout
        self.assertIn("_vx_concat", asm)
        self.assertNotIn("_vx_net_", asm)

    def test_checked_borrows(self):
        for proto, call, code in [
            ("fn watch(s: Socket)", "", "extern_type"),
            ("fn watch() -> Socket", "", "extern_type"),
            ("fn watch(mut s: Socket)", "watch(s)", "borrow_mode"),
            ("fn watch(mut s: Socket, mut t: Socket)", "watch(mut s, mut s)", "borrow_conflict"),
        ]:
            with self.subTest(call=call, proto=proto):
                (self.base / "main.vel").write_text(
                    f"import net\nextern {proto}\nfn main() {{\n s = net.socket()\n {call}\n}}\n")
                result = self.run_cmd(VELA, "check", "main.vel", "--json", status=1)
                self.assertEqual(json.loads(result.stdout)["code"], code)
