"""Recoverable file I/O and the length-prefixed hosted path adapters."""
import os
import subprocess
import unittest

from linux_test import Boundary, call


class Files(Boundary):
    def setUp(self):
        # Report both Result fields. A failed operation must never expose
        # partial text, and a successful write has an empty payload.
        self.exe = self.assemble(self._testMethodName + "-io", f"""
.text
vc_main:
    stp x29, x30, [sp, #-16]!
    {call("arg", 1)}
    mov x19, x0
    {call("arg", 2)}
    ldur x9, [x0, #-8]
    cbz x9, .read
    {call("arg", 3)}
    mov x1, x0
    mov x0, x19
    bl vc_write_file
    b .report
.read:
    mov x0, x19
    bl vc_read_file
.report:
    mov x19, x0
    ldr x0, [x19]
    bl vc_print
    mov x0, x19
    bl vc_result_error
    bl vc_print
    ldp x29, x30, [sp], #16
    ret
""")

    def test_roundtrip(self):
        path = self.work / "Pão"
        for value in ("Azores\n日本", "短", ""):
            self.assertEqual(self.invoke(self.exe, path.name, "write", value), b"\n\n")
            self.assertEqual(path.read_bytes(), value.encode())
            self.assertEqual(path.stat().st_mode & 0o077, 0)
            self.assertEqual(self.invoke(self.exe, path.name), value.encode() + b"\n\n")

    def test_read_path_storage(self):
        # Trap if the short read path allocates a terminated string before
        # open. Keep the ordinary kernel for names beyond the stack buffer.
        runtime = self.kernel.read_text()
        start = runtime.index(".Fpath:")
        end = runtime.index(".Fopen:", start)
        self.kernel = self.work / "names-kernel.s"
        self.kernel.write_text(runtime[:start] + runtime[start:end].replace(
            "bl .Kstring", "bl vc_trap") + runtime[end:])
        short = self.assemble("short-names", f"""
.text
vc_main:
    stp x29, x30, [sp, #-16]!
    {call("arg", 1)}
    bl vc_read_blob
    ldr x0, [x0]
    bl vc_print
    ldp x29, x30, [sp], #16
    ret
""")
        for length in (1, 15, 16, 127, 254, 255, 256, 257):
            name = "x" * length if length < 256 else "./" + "x" * (length - 2)
            (self.work / name).write_bytes(b"ok")
            if length < 256:
                self.assertEqual(self.invoke(short, name), b"ok\n")
            self.assertEqual(self.invoke(self.exe, name), b"ok\n\n")

    def test_links_and_errors(self):
        target = self.work / "regular"
        target.write_text("before")
        (self.work / "link").symlink_to(target.name)
        self.assertEqual(self.invoke(self.exe, "link"), b"before\n\n")
        self.assertEqual(self.invoke(self.exe, "link", "write", "after"),
                         b"\nlink: Too many levels of symbolic links\n")
        self.assertEqual(target.read_text(), "before")
        self.assertEqual(self.invoke(self.exe, "."), b"\n.: Is a directory\n")
        self.assertEqual(self.invoke(self.exe, "absent/雪"),
                         "\nabsent/雪: No such file or directory\n".encode())
        self.assertEqual(self.invoke(self.exe, "regular/nested", "write", "unused"),
                         b"\nregular/nested: Not a directory\n")
        self.assertEqual(self.invoke(self.exe, "x" * 4096),
                         b"\n" + b"x" * 4096 + b": File name too long\n")

    def test_size_and_utf8(self):
        path = self.work / "data"
        limit = 1 << 20
        path.write_bytes(b"a" * limit)
        self.assertEqual(self.invoke(self.exe, path.name), b"a" * limit + b"\n\n")
        path.write_bytes(b"a" * (limit + 1))
        self.assertEqual(self.invoke(self.exe, path.name), b"\ndata: File too large\n")
        for data in (b"prefix\x00tail", b"\xc0\x80", b"\xed\xa0\x80", b"\xf4\x90\x80\x80", b"\xe2"):
            path.write_bytes(data)
            self.assertEqual(self.invoke(self.exe, path.name), b"\nexpected NUL-free UTF-8 text\n")

    def test_read_directly_into_owned_storage(self):
        # A regular file of known size can bypass the shared input area.
        # Reading the second file must not change the first payload.
        path = self.work / "owned"
        path.write_bytes(b"a" * 131072)
        (self.work / "other").write_bytes(b"b" * 131072)
        self.probe(f"""
    adrp x20, .Ksource
    add x20, x20, :lo12:.Ksource
    mov x9, #67
    strb w9, [x20]
    {call("arg", 1)}
    bl vc_read_file
    ldp x19, x1, [x0]
    cbnz x1, vc_trap
    {call("arg", 2)}
    bl vc_read_blob
    ldp x2, x1, [x0]
    cbnz x1, vc_trap
    ldrb w9, [x2]
    cmp x9, #98
    b.ne vc_trap
    ldrb w9, [x19]
    cmp x9, #97
    b.ne vc_trap
    ldrb w9, [x20]
    cmp x9, #67
    b.ne vc_trap
    ldur x9, [x19, #-8]
    cmp x9, #32, lsl #12
    b.ne vc_trap
    ldrb w9, [x19, x9]
    cbnz x9, vc_trap
""", "owned", "other")
        for suffix in (b"\x00", b"\xe2", b"\xf4\x90\x80\x80"):
            path.write_bytes(b"a" * 131072 + suffix)
            self.assertEqual(self.invoke(self.exe, path.name), b"\nexpected NUL-free UTF-8 text\n")

    def test_file_size_is_a_hint(self):
        # Simulate a change between fstat and read without racing a writer.
        # Only the size in this test's private runtime is synthetic.
        runtime = self.kernel.read_text()
        size = "    ldr x10, [sp, #48]\n    add sp, sp, #128"
        self.assertEqual(runtime.count(size), 1)
        self.kernel = self.work / "size-hint.s"
        self.kernel.write_text(runtime.replace(size, "    mov x10, #65536\n    add sp, sp, #128"))
        program = self.assemble("changed-size", f"""
.text
.Lmanaged_pair_scans:
vc_main:
    stp x29, x30, [sp, #-16]!
    adrp x19, .Ksource
    add x19, x19, :lo12:.Ksource
    mov x9, #67
    strb w9, [x19]
    {call("arg", 1)}
    bl vc_read_file
    ldp x0, x1, [x0]
    cbnz x1, .error
    ldur x9, [x0, #-8]
    ldrb w10, [x0, x9]
    cbnz x10, vc_trap
    cmp x9, #16, lsl #12
    b.hi .print
    ldrb w10, [x19]
    cmp x10, #67
    b.ne vc_trap
    b .print
.error:
    mov x0, x1
.print:
    bl vc_print
    ldp x29, x30, [sp], #16
    ret
""")
        path = self.work / "changing"
        prefix = b"x" * 65536
        # The probe may hold the last byte, or even part of a UTF-8 scalar.
        for data in (b"", b"short", prefix[:-1], prefix, prefix + b"Y",
                     prefix[:-1] + "á".encode() + b"tail", b"x" * (1 << 20)):
            with self.subTest(length=len(data)):
                path.write_bytes(data)
                self.assertEqual(self.invoke(program, path.name), data + b"\n")
        path.write_bytes(prefix + b"\0tail")
        self.assertEqual(self.invoke(program, path.name), b"expected NUL-free UTF-8 text\n")
        path.write_bytes(b"x" * ((1 << 20) + 1))
        self.assertEqual(self.invoke(program, path.name), b"changing: File too large\n")

    def test_blob_ownership_and_bounds(self):
        source = self.work / "binary"
        second = self.work / "second"
        second.write_bytes(b"x" * 2048)
        name = self.assemble("blob", f"""
.text
vc_main:
    stp x29, x30, [sp, #-16]!
    {call("arg", 1)}
    bl vc_read_blob
    mov x19, x0
    {call("arg", 2)}
    bl vc_read_file
    ldr x0, [x19]
    bl vc_print
    mov x0, x19
    bl vc_result_error
    bl vc_print
    ldp x29, x30, [sp], #16
    ret
""")
        for data in (b"", bytes(range(256)) * 4096):
            source.write_bytes(data)
            self.assertEqual(self.invoke(name, source.name, second.name), data + b"\n\n")
        source.write_bytes(b"\x00" * ((1 << 20) + 1))
        self.assertEqual(self.invoke(name, source.name, second.name), b"\nbinary: File too large\n")
        self.assertEqual(self.invoke(name, "absent", second.name), b"\nabsent: No such file or directory\n")

    def test_fifo_rendezvous(self):
        os.mkfifo(self.work / "gate", 0o600)
        (self.work / "alias").symlink_to("gate")
        self.assertEqual(self.invoke(self.exe, "alias", "write", "bad"),
                         b"\nalias: Too many levels of symbolic links\n")
        command = [*self.runner, self.work / self.exe, "gate"]
        for writer_first in (True, False):
            with self.subTest(writer_first=writer_first):
                jobs = {}
                try:
                    for write in (writer_first, not writer_first):
                        args = ["write", "release"] if write else []
                        jobs[write] = subprocess.Popen([*command, *args], cwd=self.work, env=self.env,
                                                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    for write, process in jobs.items():
                        out, err = process.communicate(timeout=5)
                        self.assertEqual((process.returncode, err), (0, b""))
                        self.assertEqual(out, b"\n\n" if write else b"release\n\n")
                finally:
                    for process in jobs.values():
                        if process.poll() is None:
                            process.kill()
                        process.communicate(timeout=5)

    def test_path_and_ranges(self):
        # Both path literals are immediately followed by nonzero bytes.
        # The third contains a NUL and must never affect its prefix.
        (self.work / "old").write_bytes(b"012345")
        self.probe(f"""
    adrp x19, .old
    add x19, x19, :lo12:.old
    adrp x20, .new
    add x20, x20, :lo12:.new
    adrp x21, .bad
    add x21, x21, :lo12:.bad
    {call("osOpen", "x21", 1, want=-22)}
    {call("osUnlink", "x21", want=-22)}
    {call("osRename", "x19", "x21", want=-22)}
    {call("osRename", "x19", "x20", want=0)}
    {call("osOpen", "x20", 0)}
    tbnz x0, #63, vc_trap
    mov x22, x0
    {call("bytes", 64)}
    mov x23, x0
    {call("osFileInfo", "x22", "x23", want=0)}
    ldr x9, [x23]
    cmp x9, #6
    b.ne vc_trap
    {call("osFileRead", "x22", -1, "x23", 2, want=-22)}
    {call("osFileRead", "x22", 0, "x23", 65, want=-22)}
    {call("osFileRead", "x22", 3, "x23", 8, want=3)}
    ldrb w9, [x23, #2]
    cmp w9, #53
    b.ne vc_trap
    {call("osClose", "x22")}
    {call("osUnlink", "x20", want=0)}
    {call("osUnlink", "x20", want=-2)}
    b .done
.section .rodata
.p2align 3
    .quad 3
.old:
    .ascii "old!"
.p2align 3
    .quad 3
.new:
    .ascii "new!"
.p2align 3
    .quad 5
.bad:
    .byte 111, 108, 100, 0, 120
.text
.done:
""")
        self.assertFalse((self.work / "new").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
