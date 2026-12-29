"""Freestanding ELF link contracts on both hosts and execution on Linux ARM64."""
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import sys
import time
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))
from native_case import NativeCase, VELA
from freestanding_pair import FreestandingPair
from freestanding_udp import FreestandingUDP

TARGET = "aarch64-linux-freestanding"
LINUX = sys.platform == "linux"
LINK = LINUX or shutil.which("ld.lld") or Path("/opt/homebrew/opt/lld@22/bin/ld.lld").is_file()

PROBE = """
import linuxsys

fn start(n: u64) -> u64 { return n + 1 }
fn apply(f: fn(u64) -> u64, n: u64) -> u64 { return f(n) }
fn main() {
    a = bytes(257)
    b = heap(4)
    if a[256] != 0 || b[3] != 0 || apply(start, 5) != 6 { linuxsys.osExit(10) }
    b[0] = 90
    if linuxsys.osArg(1, mut b) != 0 || b[0] != 90 { linuxsys.osExit(11) }
    if linuxsys.osArg(2, mut b) != 4 { linuxsys.osExit(12) }
    if !linuxsys.copy(mut a, 0, b, 0, 4) { linuxsys.osExit(13) }
    if !linuxsys.moveWithin(mut a, 1, 0, 4) || a[3] != 67 { linuxsys.osExit(14) }
    if !linuxsys.moveWithin(mut a, 0, 1, 4) || a[1] != 66 { linuxsys.osExit(15) }
    if linuxsys.copy(mut a, ~0, b, 0, 2) || linuxsys.moveWithin(mut a, 1, 0, ~0) {
        linuxsys.osExit(16)
    }
    if !linuxsys.copy(mut a, 257, b, 4, 0) || a[0] != 65 { linuxsys.osExit(17) }
    linuxsys.zeroBytes(mut b)
    if b[3] != 0 { linuxsys.osExit(18) }
    bad = 0 - 22
    if linuxsys.osRead(0, mut b, 4, 1) != bad { linuxsys.osExit(19) }
    if linuxsys.osWrite(1, b, ~0, 2) != bad { linuxsys.osExit(20) }
    if linuxsys.osWrite(1, b, 1, ~0) != bad { linuxsys.osExit(21) }
    if linuxsys.osTime(mut b) != bad || linuxsys.osPoll(mut a, mut b) != bad { linuxsys.osExit(22) }
    if linuxsys.osError(0, mut b) != bad || linuxsys.osBind(0, b) != bad { linuxsys.osExit(23) }
    if linuxsys.osParentSignal(0, 0, 0, 0, 0) != bad { linuxsys.osExit(24) }
    if linuxsys.osSetOption(0, 1, 0, b) != bad { linuxsys.osExit(25) }
    if linuxsys.osWrite(1, a, 0, 4) != 4 { linuxsys.osExit(26) }
}
"""


class Freestanding(NativeCase):
    def setUp(self):
        super().setUp()
        self.src = self.base / "probe.vel"
        self.src.write_text(PROBE)
        self.out = self.base / "program"

    def compile(self, *args, status=0):
        return self.run_cmd(VELA, "build", self.src, "--target", TARGET, *args,
                            "-o", self.out, status=status)

    def test_assembly_without_runtime(self):
        asm = self.run_cmd(VELA, "asm", self.src, "--no-runtime").stdout
        self.run_cmd(VELA, "asm", "--no-runtime", self.src, "-o", self.out)
        self.assertEqual(self.out.read_text(), asm)
        for label in ["_main:", "_vx_user.start:", "_apply:", "_linuxsys.copy:",
                      "bl _vx_ext_osArg", "bl _bzero",
                      ".section .text.Ltraps,", ".section .rodata.Lfaults,", ":lo12:"]:
            self.assertIn(label, asm)
        for hosted in ["_vx_retain:", "_vx_ext_osArg:", "_bzero:", "\n_start:", "svc #", "@PAGE", "__TEXT"]:
            self.assertNotIn(hosted, asm)

    def test_reject_foreign_abi_and_hosted_flags(self):
        self.out.write_bytes(b"keep")
        for signature, code in [
            ("osTime(clock: u8[]) -> u64", "freestanding_signature"),
            ("osRealtime(clock: u8[]) -> u64", "freestanding_signature"),
            ("osWrite(fd: u64, ptr: u64) -> u64", "freestanding_signature"),
            ("osExit(code: u64) -> u64", "freestanding_signature"),
            ("osSocketPair(fds: u8[]) -> u64", "freestanding_signature"),
            ("osShutdown(fd: u64) -> u64", "freestanding_signature"),
            ("osRecvFrom(fd: u64, mut data: u8[], peer: u8[]) -> u64", "freestanding_signature"),
            ("osSendTo(fd: u64, data: u8[], peer: u8[]) -> u64", "freestanding_signature"),
            ("arbitrary() -> u64", "freestanding_extern"),
        ]:
            (self.base / "custom.vel").write_text(f"extern fn {signature}\n")
            self.src.write_text("import custom\nfn main() {}\n")
            err = self.compile(status=1).stderr
            self.assertIn(f"custom.vel:1:11 [{code}]", err)
        for flag in ["--native", "--sysroot"]:
            self.assertIn(flag, self.compile(flag, self.base, status=1).stderr)
        err = self.run_cmd(VELA, "build", self.src, "--target", TARGET, status=1).stderr
        self.assertIn("explicit -o", err)
        err = self.run_cmd(VELA, "build", self.src, "-o", self.out, status=1).stderr
        self.assertIn("extern_link", err)
        self.assertEqual(self.out.read_bytes(), b"keep")

    @unittest.skipUnless(LINK, "Cross-linking from macOS requires ld.lld")
    def test_static_executable(self):
        self.compile()
        data = self.out.read_bytes()
        self.assertEqual(data[:6], b"\x7fELF\x02\x01")
        self.assertEqual(struct.unpack_from("<HH", data, 16), (2, 183))
        entry, base = struct.unpack_from("<QQ", data, 24)
        stride, count = struct.unpack_from("<HH", data, 54)
        segments = [struct.unpack_from("<IIQQQQQQ", data, base + i * stride) for i in range(count)]
        self.assertTrue(any(p[0] == 1 and p[1] & 1 and p[3] <= entry < p[3] + p[6] for p in segments))
        for kind, flags, *_ in segments:
            self.assertNotIn(kind, (2, 3))  # PT_DYNAMIC and PT_INTERP
            self.assertNotEqual(flags & 3, 3)
        # GNU ld can share the suffix of __bss_start with _start. Resolve
        # each symbol through its string-table offset, as an ELF reader does.
        base, = struct.unpack_from("<Q", data, 40)
        stride, count = struct.unpack_from("<HH", data, 58)
        sections = [struct.unpack_from("<IIQQQQIIQQ", data, base + i * stride) for i in range(count)]
        symbols = {}
        for _, kind, _, _, offset, size, link, _, _, step in sections:
            self.assertNotIn(kind, (6, 11))  # SHT_DYNAMIC and SHT_DYNSYM
            if kind == 2:
                for pos in range(offset + step, offset + size, step):
                    name, _, _, index, value = struct.unpack_from("<IBBHQ", data, pos)
                    self.assertNotEqual(index, 0)  # SHN_UNDEF
                    start = sections[link][4] + name
                    symbols[data[start:data.index(0, start)]] = value
        self.assertEqual(symbols[b"_start"], entry)
        for name in (b"_main", b"_bzero", b"_vx_ext_osArg"):
            self.assertIn(name, symbols)
        self.assertNotIn(b"_vx_ext_osFork", symbols)
        self.assertNotIn(b"_vx_ext_osRealtime", symbols)
        self.assertNotIn(b"_vx_sum_bytes", symbols)
        if LINUX:
            result = self.run_cmd(self.out, "oversize", "ABCD")
            self.assertEqual((result.stdout, result.stderr), ("ABCD", ""))

    @unittest.skipUnless(LINK, "Cross-linking from macOS requires ld.lld")
    def test_thaw_blob(self):
        # The private helper must not resolve to the user's same-named function.
        self.src.write_text("""
fn thawBlob(x: u64) -> u64 { return x + 1 }
fn main() {
    input = [0, 255, 66]
    frozen = freeze(input)
    copy = thaw(frozen)
    if copy.len != 3 || copy[0] != 0 || copy[1] != 255 || copy[2] != 66 { fail("copy") }
    copy[1] = 9
    if frozen[1] != 255 || thawBlob(copy[1]) != 10 { fail("alias") }
    empty = heap(0)
    zero = thaw(freeze(empty))
    if zero.len != 0 { fail("empty") }
}
""")
        self.compile()
        self.assertIn(b"_vx_thaw", self.out.read_bytes())
        if LINUX and platform.machine() == "aarch64":
            self.run_cmd(self.out)

    @unittest.skipUnless(LINK, "Cross-linking from macOS requires ld.lld")
    def test_reductions(self):
        self.src.write_text("""
import linuxsys

// A user function can have the same source name as a private helper.
fn sumBytes(month: u64) -> u64 {
    lengths = [31, 28, 31]
    days = 1
    for i in 0..month - 1 { days = days + lengths[i] }
    return days
}

fn span(data: u8[], start: u64, stop: u64) -> u64 {
    total = ~0
    for i in start..stop { total = total + data[i] }
    return total
}

fn main() {
    if sumBytes(1) != 1 || sumBytes(3) != 60 { fail("prefix sum") }
    data = [7, 255, 1, 2]
    if span(data, 1, 4) != 257 || span(data, 8, 7) != ~0 { fail("subrange") }
    empty = heap(0)
    total = 17
    for b in empty { total = total + b }
    for b in data { total = total + b }
    if total != 282 { fail("byte sum") }
    words = array(3)
    words[0] = ~0
    words[1] = 2
    words[2] = 1 << 63
    sum = ~0
    for w in words { sum = sum + w }
    if sum != (1 << 63) { fail("word sum") }
    bits = ~0
    for w in words { bits = bits + popcount(w) }
    if bits != 65 { fail("bit sum") }
    if linuxsys.osArg(1, mut data) > 0 { linuxsys.osExit(sumBytes(5)) }
}
""")
        asm = self.run_cmd(VELA, "asm", self.src, "--no-runtime").stdout
        for symbol in ("_vx_sum_bytes", "_vx_sum_words", "_vx_sum_bits"):
            self.assertIn(f"bl {symbol}", asm)
            self.assertNotIn(f"{symbol}:", asm)
        self.compile()
        if LINUX:
            self.run_cmd(self.out)
            trap = self.run_cmd(self.out, "bad", status=70)
            self.assertIn("byte index out of bounds", trap.stderr)

    @unittest.skipUnless(LINK, "Cross-linking from macOS requires ld.lld")
    def test_realtime(self):
        self.src.write_text("""
import linuxsys
fn main() {
    short = bytes(15)
    short[0] = 77
    if linuxsys.osRealtime(mut short) != 0 - 22 || short[0] != 77 { fail("short buffer") }
    exact = bytes(16)
    if linuxsys.osRealtime(mut exact) != 0 { fail("read realtime") }
    wide = bytes(17)
    wide[16] = 77
    if linuxsys.osRealtime(mut wide) != 0 || wide[16] != 77 { fail("timespec span") }
    if linuxsys.osWrite(1, exact, 0, 16) != 16 { fail("write timespec") }
}
""")
        self.compile()
        if LINUX:
            before = time.time_ns()
            result = subprocess.run([self.out], capture_output=True, timeout=5)
            after = time.time_ns()
            self.assertEqual(result.returncode, 0, result.stderr)
            seconds, nanos = struct.unpack("<qq", result.stdout)
            self.assertTrue(0 <= nanos < 1_000_000_000)
            self.assertTrue(before <= seconds * 1_000_000_000 + nanos <= after)

    @unittest.skipUnless(LINK, "Cross-linking from macOS requires ld.lld")
    def test_no_hosted_fallback(self):
        self.out.write_bytes(b"keep")
        # Text and unsigned words have their own syscall-based output.
        self.src.write_text("fn main() { print(42) }")
        self.compile()
        self.assertNotIn(b"_printf", self.out.read_bytes())
        if LINUX:
            self.assertEqual(self.run_cmd(self.out).stdout, "42\n")
        self.out.write_bytes(b"keep")
        self.src.write_text("fn main() { print(1.25) }")
        self.assertIn("freestanding link failed", self.compile(status=1).stderr)
        self.assertEqual(self.out.read_bytes(), b"keep")

    @unittest.skipUnless(LINUX, "Run the trap on native ARM64 Linux")
    def test_trap(self):
        self.src.write_text("""
import linuxsys
fn main() {
    data = bytes(2)
    n = linuxsys.osArg(1, mut data)
    linuxsys.osExit(data[n])
}
""")
        self.compile()
        result = self.run_cmd(self.out, "xx", status=70)
        self.assertIn("byte index out of bounds", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
