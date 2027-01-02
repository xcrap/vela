"""Run the production Linux syscall adapters through the native x86-64 tools."""
from pathlib import Path
import platform
import struct
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bootstrap/core"))
import linux_test
from linux_test import call


@unittest.skipUnless(sys.platform == "linux" and platform.machine() == "x86_64",
                     "native Linux x86-64 execution")
class Kernel(linux_test.Boundary):
    @classmethod
    def setUpClass(cls):
        # Run standalone as well as under the native self-host suite.
        native = linux_test.HERE.parents[3] / ".build/x86_64"
        with patch.object(linux_test, "BIN", native):
            super().setUpClass()
        cls.runner = []

    def assemble(self, name, source):
        exe = super().assemble(name, source)
        with (self.work / exe).open("rb") as stream:
            self.assertEqual(struct.unpack_from("<HH", stream.read(20), 16), (3, 62))
        return exe

    def test_stat_layout(self):
        # Compare all 128 bytes, including normalized padding. An x86-64
        # stat written directly here would also overwrite both sentinel words.
        source = self.work / "sample"
        source.write_bytes(b"stat")
        (self.work / "alias").hardlink_to(source)
        st = source.stat()
        expected = bytearray(128)
        struct.pack_into("<QQIIIIQQQIIQ", expected, 0,
                         st.st_dev, st.st_ino, st.st_mode, st.st_nlink, st.st_uid,
                         st.st_gid, st.st_rdev, 0, st.st_size, st.st_blksize, 0, st.st_blocks)
        for i, ns in enumerate((st.st_atime_ns, st.st_mtime_ns, st.st_ctime_ns)):
            struct.pack_into("<qq", expected, 72 + 16 * i, *divmod(ns, 10**9))
        program = self.assemble("stat-layout", f"""
.text
vc_main:
    stp x29, x30, [sp, #-16]!
    {call("arg", 1)}
    mov x19, x0
    {call("bytes", 144)}
    mov x20, x0
    mov x9, #-1
    stp x9, x9, [x20, #128]
    {call("directoryEntry", -100, "x19", "x20", want=0)}
    {call("osWrite", 1, "x20", 0, 144, want=144)}
    {call("osOpen", "x19", 0)}
    tbnz x0, #63, vc_trap
    mov x21, x0
    {call("bytes", 144)}
    mov x20, x0
    mov x9, #-1
    stp x9, x9, [x20, #128]
    {call("directoryStat", "x21", "x20", want=0)}
    {call("osClose", "x21", want=0)}
    {call("directoryStat", "x21", "x20", want=-9)}
    {call("osWrite", 1, "x20", 0, 144, want=144)}
    ldp x29, x30, [sp], #16
    ret
""")
        self.assertEqual(self.invoke(program, source.name), (expected + b"\xff" * 16) * 2)

    def test_large_anonymous_map(self):
        # Advisory paging must preserve mmap's return value and the source
        # register bank, even when the kernel refuses the mapping.
        self.probe("""
    mov x0, #0
    mov x1, #8388608
    mov x2, #3
    mov x3, #34
    mov x4, #-1
    mov x5, #1
    mov x8, #222
    svc #0
    cmn x0, #22
    b.ne vc_trap
    mov x0, #0
    mov x5, #0
    svc #0
    tbnz x0, #63, vc_trap
    cmp x2, #3
    b.ne vc_trap
    cmp x3, #34
    b.ne vc_trap
    mov x9, #8388608
    cmp x1, x9
    b.ne vc_trap
    mov x10, #123
    sub x9, x9, #1
    strb w10, [x0, x9]
    ldrb w11, [x0, x9]
    cmp x11, x10
    b.ne vc_trap
    mov x8, #215
    svc #0
    cbnz x0, vc_trap
""")

    def test_drain_restore_and_unknown_numbers(self):
        self.probe(f"""
    {call("osPid")}
    mov x19, x0
    {call("osDrain", 1, want=0)}
    {call("osKill", "x19", 2, want=0)}
    {call("osDraining", want=1)}
    {call("osDrain", 0, want=0)}
    {call("osDraining", want=0)}
    {call("osDrain", 1, want=0)}
    {call("osKill", "x19", 15, want=0)}
    {call("osDraining", want=1)}
    {call("osDrain", 0, want=0)}
    mov x8, #39
    svc #0
    cmn x0, #38
    b.ne vc_trap
    mov x8, #-1
    svc #0
    cmn x0, #38
    b.ne vc_trap
""")


if __name__ == "__main__":
    unittest.main(verbosity=2)
