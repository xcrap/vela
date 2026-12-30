"""Self-hosted fixed-address Linux ELF, syscalls and HTTP under ARM64."""
import os
from pathlib import Path
import platform
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import unittest

from toolchain import ROOT

sys.path.insert(0, str(ROOT / "packages/vela/tests"))
import freestanding
import freestanding_pair
import freestanding_udp

HTTP = ROOT / "packages/vela-http/tests"
EXECUTE = platform.machine() == "aarch64" or shutil.which("qemu-aarch64")


class StaticARM64(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.entry = self.base / "probe.vel"
        self.env = dict(os.environ, VELA_DRIVER="self-hosted", QEMU_LD_PREFIX="/")
        self.env.pop("VELA_LINKER", None)

    def invoke(self, source, *args, status=0, **env):
        cmd = [ROOT / "vela", "build", source, "--target", freestanding.TARGET, *args]
        result = subprocess.run(cmd, cwd=self.base, capture_output=True, timeout=180,
                                env={**self.env, **env})
        self.assertEqual(result.returncode, status, (cmd, result.stderr))
        return result.stderr

    def build(self, source, name="program"):
        binary = self.base / name
        self.invoke(source, "-o", binary)
        image = binary.read_bytes()
        self.assertEqual(image[:6], b"\x7fELF\x02\x01")
        self.assertEqual(struct.unpack_from("<HH", image, 16), (2, 183))
        entry, ph, sh = struct.unpack_from("<QQQ", image, 24)
        ps, pn, ss, sn = struct.unpack_from("<HHHH", image, 54)
        self.assertEqual((ps, ss), (56, 64))
        loads = {}
        for i in range(pn):
            kind, flags, offset, addr, phys, size, mem, align = struct.unpack_from(
                "<IIQQQQQQ", image, ph + i * ps)
            self.assertIn(kind, (1, 0x6474e551))  # PT_LOAD or PT_GNU_STACK only
            self.assertNotEqual(flags & 3, 3)
            if kind == 1:
                self.assertEqual(addr, 0x400000 + offset)
                self.assertEqual(addr, phys)
                self.assertEqual(addr % align, offset % align)
                self.assertLessEqual(size, mem)
                self.assertLessEqual(offset + size, len(image))
                loads[flags] = addr, addr + mem
            else:
                self.assertFalse(flags & 1)
        self.assertEqual(set(loads), {4, 5, 6})
        self.assertTrue(loads[5][0] <= entry < loads[5][1])
        sections = [struct.unpack_from("<IIQQQQIIQQ", image, sh + i * ss) for i in range(sn)]
        symbols = {}
        for _, kind, flags, addr, offset, size, link, _, _, step in sections:
            self.assertNotIn(kind, (4, 6, 9, 11))  # no relocations or dynamic linkage
            if flags & 2:
                self.assertEqual(addr, 0x400000 + offset)
                self.assertTrue(any(lo <= addr <= addr + size <= hi for lo, hi in loads.values()))
            if kind == 2:
                self.assertEqual(step, 24)
                for pos in range(offset + step, offset + size, step):
                    key, _, _, idx, val = struct.unpack_from("<IBBHQ", image, pos)
                    self.assertTrue(0 < idx < sn)  # defined, ordinary symbol
                    section = sections[idx]
                    self.assertTrue(section[3] <= val <= section[3] + section[5])
                    start = sections[link][4] + key
                    symbols[image[start:image.index(0, start)]] = val
        self.assertEqual(symbols[b"_start"], entry)
        self.assertIn(b"vc_main", symbols)
        if source.parent == HTTP.parent / "examples":
            self.assertTrue(any(key.startswith(b"user_9600_http.") for key in symbols))
        return binary

    def execute(self, binary, *args, pass_fds=()):
        if not EXECUTE:
            self.skipTest("ELF inspected, ARM64 execution requires qemu-aarch64")
        cmd = [binary, *args]
        if platform.machine() != "aarch64":
            cmd = ["qemu-aarch64", "-L", "/", *cmd]
        result = subprocess.run(cmd, capture_output=True, cwd=self.base, pass_fds=pass_fds,
                                stdin=subprocess.DEVNULL, timeout=10)
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        return result.stdout

    def test_application(self):
        binary = self.build(ROOT / "examples/freestanding/main.vel")
        self.assertEqual(self.execute(binary, "São Miguel"), "São Miguel".encode())

    def test_syscalls(self):
        self.entry.write_text(freestanding.PROBE)
        probe = self.build(self.entry, "args")
        self.entry.write_text(freestanding_pair.PROBE)
        pair = self.build(self.entry, "pair")
        self.assertEqual(self.execute(probe, "oversize", "ABCD"), b"ABCD")
        self.assertEqual(self.execute(pair), bytes([0, 255, 65]))

    def test_udp(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as server, \
                socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as first, \
                socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as second:
            fd = server.fileno()
            self.entry.write_text(freestanding_udp.PROGRAM.replace("SERVER_FD", str(fd)))
            binary = self.build(self.entry)
            server.bind(("127.0.0.1", 0))
            server.setblocking(False)
            peer = server.getsockname()
            first.settimeout(2)
            second.settimeout(2)
            first.sendto(b"\x00\xffA*", peer)
            second.sendto(b"", peer)
            first.sendto(b"abcdef", peer)
            self.assertEqual(self.execute(binary, pass_fds=(fd,)), b"")
            self.assertEqual(first.recvfrom(16), (b"\x00\xffA", peer))
            self.assertEqual(second.recvfrom(16), (b"", peer))

    def test_boundary(self):
        out = self.base / "old"
        out.write_bytes(b"keep")
        self.entry.write_text("fn main() {}\n")
        self.assertIn(b"explicit -o", self.invoke(self.entry, status=1))
        for flag in ("--native", "--sysroot"):
            self.assertIn(flag.encode(), self.invoke(self.entry, flag, self.base, "-o", out, status=1))
        error = self.invoke(self.entry, "-o", out, VELA_LINKER="/bin/true", status=1)
        self.assertIn(b"VELA_LINKER", error)
        # Standard linuxsys declarations are supplied by the compiler.
        # A user declaration, even unused or exactly matching, is not trusted.
        self.entry.write_text("import custom\nfn main() {}\n")
        for signature in ("osTime(clock: u8[]) -> u64", "osTime(mut clock: u8[]) -> u64",
                          "arbitrary() -> u64"):
            (self.base / "custom.vel").write_text(f"extern fn {signature}\n")
            self.assertIn(b"external declaration", self.invoke(self.entry, "-o", out, status=1))
        for source, reason in [
            ("fn main() { linuxsys_osExit(2) }", b"reserved identifier"),
            ("import linuxsys\nfn main() { buf = heap(16)\n linuxsys.osTime(buf) }", b"expected mut"),
            ('import sqlite\nfn main() { print(sqlite.query("x", "select 1")?) }', b"vx_sql"),
        ]:
            self.entry.write_text(source + "\n")
            self.assertIn(reason, self.invoke(self.entry, "-o", out, status=1))
        self.assertEqual(out.read_bytes(), b"keep")

    @unittest.skipUnless((HTTP / "static_api.py").exists(), "HTTP submodule is not checked out")
    def test_http(self):
        sys.path.insert(0, str(HTTP))
        self.addCleanup(sys.path.remove, str(HTTP))
        import arm64
        import static_api
        for name in ("client", "server"):
            self.build(static_api.EXAMPLES / f"{name}.vel", name)
        if not EXECUTE:
            self.skipTest("ELF inspected, ARM64 execution requires qemu-aarch64")
        with arm64.executables(self.base, ["server", "client"]) as programs:
            static_api.loopback(programs)


if __name__ == "__main__":
    unittest.main(verbosity=2)
