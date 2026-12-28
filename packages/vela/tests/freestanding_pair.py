"""Check nonblocking local streams and half-close behavior without libc."""
import os
from pathlib import Path
import select
import shutil
import struct
import subprocess
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA

LINUX = sys.platform == "linux"
LINK = LINUX or shutil.which("ld.lld") or Path("/opt/homebrew/opt/lld@22/bin/ld.lld").is_file()

PROBE = """
import linuxsys

fn descriptor(fds: u8[], offset: u64) -> u64 {
    fd = 0
    for i in 0..4 { fd = fd * 256 + fds[offset + 3 - i] }
    return fd
}

fn main() {
    invalid = 0 - 22
    short = bytes(7)
    if linuxsys.osSocketPair(mut short) != invalid { fail("short buffer") }
    fds = bytes(9)
    fds[8] = 77
    if linuxsys.osSocketPair(mut fds) != 0 || fds[8] != 77 { fail("descriptor span") }
    a = descriptor(fds, 0)
    b = descriptor(fds, 4)
    if a == b || a < 3 || b < 3 { fail("descriptor layout") }
    if linuxsys.osShutdown(a, 3) != invalid { fail("invalid shutdown mode") }
    if linuxsys.osShutdown(a, 4294967297) != invalid { fail("truncated shutdown mode") }
    if linuxsys.osShutdown(a + 4294967296, 1) != invalid { fail("truncated fd") }

    data = bytes(3)
    if linuxsys.osRead(a, mut data, 0, 3) != 0 - 11 { fail("first endpoint EAGAIN") }
    if linuxsys.osRead(b, mut data, 0, 3) != 0 - 11 { fail("second endpoint EAGAIN") }
    payload = [0, 255, 65]
    if linuxsys.osWrite(a, payload, 0, 3) != 3 { fail("send payload") }
    if linuxsys.osShutdown(a, 1) != 0 { fail("shutdown write half") }
    if linuxsys.osRead(b, mut data, 0, 3) != 3 { fail("drain before EOF") }
    if linuxsys.osRead(b, mut data, 0, 3) != 0 { fail("missing EOF") }
    if linuxsys.osWrite(a, payload, 0, 3) != 0 - 32 { fail("expected EPIPE") }
    if linuxsys.osWrite(b, data, 0, 3) != 3 { fail("reply after half-close") }
    if linuxsys.osRead(a, mut data, 0, 3) != 3 { fail("read reply") }
    if linuxsys.osWrite(1, data, 0, 3) != 3 { fail("report binary result") }
    linuxsys.osClose(a)
    linuxsys.osClose(b)
    if linuxsys.osShutdown(a, 2) != 0 - 9 { fail("closed fd should return EBADF") }

    exact = bytes(8)
    if linuxsys.osSocketPair(mut exact) != 0 { fail("exact descriptor span") }
    linuxsys.osClose(descriptor(exact, 0))
    linuxsys.osClose(descriptor(exact, 4))
}
"""


class FreestandingPair(NativeCase):
    @unittest.skipUnless(LINUX and Path("/proc/self/fdinfo").is_dir(), "Needs Linux procfs")
    def test_descriptor_flags(self):
        source = self.base / "flags.vel"
        source.write_text("""
import linuxsys
fn main() {
    fds = bytes(8)
    if linuxsys.osSocketPair(mut fds) != 0 { fail("socketpair") }
    if linuxsys.osWrite(1, fds, 0, 8) != 8 { fail("write descriptors") }
    linuxsys.osRead(0, mut fds, 0, 1)
}
""")
        program = self.base / "flags"
        self.run_cmd(VELA, "build", source, "--target", "aarch64-linux-freestanding",
                     "-o", program)
        with subprocess.Popen([program], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
            try:
                self.assertTrue(select.select([child.stdout], [], [], 5)[0])
                for fd in struct.unpack("<ii", child.stdout.read(8)):
                    info = Path(f"/proc/{child.pid}/fdinfo/{fd}").read_text()
                    flags = int(next(line.split()[1] for line in info.splitlines()
                                     if line.startswith("flags:")), 8)
                    self.assertTrue(flags & os.O_NONBLOCK)
                    self.assertTrue(flags & os.O_CLOEXEC)
            finally:
                child.stdin.close()
                if child.poll() is None:
                    try:
                        child.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        child.kill()
                        raise
            self.assertEqual(child.returncode, 0)

    @unittest.skipUnless(LINK, "Cross-linking from macOS requires ld.lld")
    def test_nonblocking_half_close(self):
        source = self.base / "pair.vel"
        source.write_text(PROBE)
        program = self.base / "pair"
        self.run_cmd(VELA, "build", source, "--target", "aarch64-linux-freestanding",
                     "-o", program)
        if LINUX:
            # Restore SIGPIPE so a missing MSG_NOSIGNAL cannot go unnoticed.
            result = subprocess.run([program], capture_output=True, stdin=subprocess.DEVNULL,
                                    timeout=5, restore_signals=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((result.stdout, result.stderr), (bytes([0, 255, 65]), b""))


if __name__ == "__main__":
    unittest.main(verbosity=2)
