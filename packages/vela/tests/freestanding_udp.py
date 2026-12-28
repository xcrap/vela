"""Verify the bounded Linux IPv4 datagram ABI with two independent peers."""
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA

LINUX = sys.platform == "linux"
LINK = LINUX or shutil.which("ld.lld") or Path("/opt/homebrew/opt/lld@22/bin/ld.lld").is_file()

PROGRAM = """
import linuxsys

fn main() {
    fd = SERVER_FD
    wide = fd + 4294967296
    bad = 0 - 22
    data = bytes(4)
    peer = bytes(16)
    small = bytes(15)
    large = bytes(17)
    small[0] = 2
    large[0] = 2

    // Rejected receives must leave the first datagram queued.
    if linuxsys.osRecvFrom(wide, mut data, mut peer) != bad { fail("wide receive fd") }
    if linuxsys.osRecvFrom(fd, mut data, mut small) != bad { fail("short receive address") }
    if linuxsys.osRecvFrom(fd, mut data, mut large) != bad { fail("long receive address") }
    if linuxsys.osRecvFrom(fd, mut data, mut peer) != 4 { fail("receive count") }
    if peer[0] != 2 || peer[1] != 0 || peer[4] != 127 || peer[7] != 1 { fail("IPv4 peer") }
    if data[3] != 42 { fail("payload tail") }

    if linuxsys.osSendTo(wide, data, 1, peer) != bad { fail("wide send fd") }
    if linuxsys.osSendTo(fd, data, 5, peer) != bad { fail("oversize count") }
    if linuxsys.osSendTo(fd, data, ~0, peer) != bad { fail("wrapping count") }
    if linuxsys.osSendTo(fd, data, 1, small) != bad { fail("short send address") }
    if linuxsys.osSendTo(fd, data, 1, large) != bad { fail("long send address") }
    peer[1] = 1
    if linuxsys.osSendTo(fd, data, 1, peer) != bad { fail("invalid address family") }
    peer[1] = 0
    if linuxsys.osSendTo(fd, data, 3, peer) != 3 { fail("binary reply") }

    // Empty UDP packets are messages. They still carry the new sender's address.
    if linuxsys.osRecvFrom(fd, mut data, mut peer) != 0 { fail("empty datagram") }
    if linuxsys.osSendTo(fd, data, 0, peer) != 0 { fail("empty reply") }
    if linuxsys.osRecvFrom(fd, mut data, mut peer) != 4 { fail("truncated packet length") }
    if data[0] != 97 || data[3] != 100 { fail("truncated packet bytes") }
    peer[0] = 77
    if linuxsys.osRecvFrom(fd, mut data, mut peer) != 0 - 11 { fail("expected EAGAIN") }
    if peer[0] != 77 { fail("peer modified on error") }
}
"""


class FreestandingUDP(NativeCase):
    @unittest.skipUnless(LINK, "Cross-linking from macOS requires ld.lld")
    def test_receive_and_reply(self):
        source = self.base / "udp.vel"
        program = self.base / "udp"
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server:
            fd = server.fileno()
            source.write_text(PROGRAM.replace("SERVER_FD", str(fd)))
            self.run_cmd(VELA, "build", source, "--target", "aarch64-linux-freestanding",
                         "-o", program)
            if not LINUX:
                return

            # Bind once, queue in order and pass the live descriptor to Vela.
            server.bind(("127.0.0.1", 0))
            server.setblocking(False)
            address = server.getsockname()
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as first, \
                    socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as second:
                first.settimeout(2)
                second.settimeout(2)
                first.sendto(b"\x00\xffA*", address)
                second.sendto(b"", address)
                first.sendto(b"abcdef", address)
                result = subprocess.run([program], pass_fds=(fd,), capture_output=True, timeout=5)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(first.recvfrom(16), (b"\x00\xffA", address))
                self.assertEqual(second.recvfrom(16), (b"", address))


if __name__ == "__main__":
    unittest.main(verbosity=2)
