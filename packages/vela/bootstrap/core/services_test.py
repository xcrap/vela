"""Direct probes of the bootstrap directory, socket and worker boundary."""
import os
import unittest

from linux_test import Boundary, HERE, call


class Services(Boundary):
    def test_home(self):
        executable = self.assemble("home", """
.text
vc_main:
    stp x29, x30, [sp, #-16]!
    bl vc_home
    bl vc_print
    ldp x29, x30, [sp], #16
    ret
""")
        self.env = dict(self.env, HOM="short", HOME_EXTRA="unused")
        self.env.pop("HOME", None)
        self.assertEqual(self.invoke(executable), b"\n")
        for value in ("", "São Miguel/🌊", "x" * 800):
            self.env["HOME"] = value
            self.assertEqual(self.invoke(executable), value.encode() + b"\n")
        self.env["HOME"] = os.fsdecode(b"/bad/\xff")
        self.assertEqual(self.invoke(executable), b"\n")

    def test_directory(self):
        (self.work / "dir").mkdir()
        (self.work / "dir/sym").symlink_to("..")
        self.probe(f"""
    {call("bytes", 127)}
    mov x19, x0
    {call("bytes", 8192)}
    mov x20, x0
    {call("arg", 1)}
    mov x21, x0
    {call("directoryEntry", -100, "x21", "x19", want=-22)}
    {call("directoryEntry", -99, "x21", "x20", want=-22)}
    {call("directoryOpen", -100, "x21", 3, want=-22)}
    {call("directoryOpen", -100, "x21", 0)}
    tbnz x0, #63, vc_trap
    mov x22, x0
    {call("directoryStat", "x22", "x19", want=-22)}
    {call("directoryStat", "x22", "x20", want=0)}
    ldrb w9, [x20, #17]
    and w9, w9, #240
    cmp w9, #64
    b.ne vc_trap
    {call("view", "x20", 0, 2048)}
    mov x23, x0
    {call("directoryRead", "x22", "x23", want=-22)}
    {call("directoryRead", "x22", "x20")}
    cmp x0, #0
    b.le vc_trap
    adrp x23, .sym
    add x23, x23, :lo12:.sym
    {call("directoryEntry", "x22", "x23", "x20", want=0)}
    ldrb w9, [x20, #17]
    and w9, w9, #240
    cmp w9, #160
    b.ne vc_trap
    {call("directoryOpen", "x22", "x23", 1)}
    tbz x0, #63, vc_trap
    {call("directoryClose", "x22")}
    {call("directoryOpen", -100, "x21", 1)}
    tbnz x0, #63, vc_trap
    mov x22, x0
    {call("directoryRead", "x22", "x20", want=-9)}
    {call("directoryClose", "x22")}
    {call("directoryError", "x21", -2)}
    bl vc_result_error
    mov x19, x0
    {call("arg", 2)}
    mov x20, x0
    {call("equal", "x19", "x20", want=1)}
.section .rodata
.p2align 3
.quad 3
.sym:
    .ascii "sym!"
.text
""", "dir", "dir: No such file or directory")

    def test_open_walk_file(self):
        # fs.walkFile uses mode 2 to read a file relative to an open directory.
        folder = self.work / "files"
        folder.mkdir()
        (folder / "data").write_bytes(b"sample")
        (folder / "alias").symlink_to("data")
        self.probe(f"""
    {call("bytes", 128)}
    mov x19, x0
    {call("arg", 1)}
    mov x20, x0
    {call("directoryOpen", -100, "x20", 0)}
    tbnz x0, #63, vc_trap
    mov x21, x0
    {call("arg", 2)}
    mov x20, x0
    {call("directoryOpen", "x21", "x20", 2)}
    tbnz x0, #63, vc_trap
    mov x22, x0
    {call("directoryStat", "x22", "x19", want=0)}
    ldrb w9, [x19, #17]
    and w9, w9, #240
    cmp w9, #128
    b.ne vc_trap
    {call("directoryClose", "x22")}
    {call("arg", 3)}
    mov x20, x0
    {call("directoryOpen", "x21", "x20", 2, want=-40)}
    {call("directoryClose", "x21")}
""", "files", "data", "alias")

    def test_socket_ranges(self):
        self.probe(f"""
    {call("bytes", 8)}
    mov x19, x0
    {call("bytes", 28)}
    mov x20, x0
    {call("monotonicClock", "x19", want=-22)}
    {call("monotonicClock", "x20", want=0)}
    {call("osDatagramPair", "x19", want=0)}
    ldp w21, w22, [x19]
    {call("socketThreshold", "x21", 9, 0, want=-22)}
    {call("socketThreshold", "x21", 8, -1, want=-22)}
    {call("socketThreshold", "x21", 18, 1, want=0)}
    mov w9, #42
    strb w9, [x19, #3]
    {call("view", "x19", 2, 4)}
    mov x23, x0
    {call("socketSend", "x21", "x23", 1, 4, want=-22)}
    {call("socketSend", "x21", "x23", 1, 3, want=3)}
    {call("socketReceive", "x22", "x23", 0, 1, "x20", want=-22)}
    {call("socketReceive", "x22", "x19", 7, 2, "x20", want=-22)}
    {call("socketReceive", "x22", "x19", 7, 1, "x19", want=-22)}
    {call("socketReceive", "x22", "x19", 7, 1, "x20", want=3)}
    ldrb w9, [x19, #7]
    cmp w9, #42
    b.ne vc_trap
    {call("osClose", "x21")}
    {call("osClose", "x22")}
""")

    def test_owner_reuse(self):
        self.probe(f"""
    {call("array", 240)}
    mov x19, x0
    mov x20, #3
.pass:
    mov x21, #0
.add:
    {call("socket_new")}
    str x0, [x19, x21, lsl #3]
    ldur x9, [x0, #-8]
    cmp x9, #40
    b.ne vc_trap
    ldr x9, [x0, #8]
    cbnz x9, vc_trap
    str x0, [x0, #8]
    add x21, x21, #1
    cmp x21, #240
    b.lo .add
    mov x21, #0
.remove:
    ldr x0, [x19, x21, lsl #3]
    bl vc_socket_drop
    add x21, x21, #1
    cmp x21, #240
    b.lo .remove
    {call("workerCount", want=0)}
    subs x20, x20, #1
    b.ne .pass
""")

    def test_collection_and_fatal_exit(self):
        # Use the hosted allocator with a small arena to force repeated
        # collections while the registry owns a live child. The child
        # deliberately has no parent-death signal. Its delayed marker
        # would reach the inherited stdout pipe if trap cleanup was lost.
        self.kernel = self.work / "gc-kernel.s"
        common = ("hosted.s", "kernel.s", "arena.s", "collections.s", "io.s",
                  "checks.s", "values.s", "files.s")
        runtime = b"".join((HERE / f).read_bytes() for f in common)
        self.kernel.write_bytes(runtime.replace(b".skip 234881024", b".skip 65536") + self.adapters)
        executable = self.assemble("pressure", f"""
.text
vc_main:
    {call("socket_new")}
    mov x19, x0
    {call("osFork")}
    cbnz x0, .parent
    {call("bytes", 16)}
    mov x9, #5
    str x9, [x0]
    mov x1, #0
    mov x8, #101
    svc #0
    {call("empty")}
    bl vc_print
    {call("osExit", 1)}
.parent:
    tbnz x0, #63, vc_trap
    str w0, [x19, #36]
    mov x19, #0
    mov x20, #2048
.churn:
    {call("bytes", 1024)}
    str x20, [x0]
    subs x20, x20, #1
    b.ne .churn
    {call("workerCount")}
    bl vc_number
    bl vc_print
    b vc_trap
""")
        self.assertEqual(self.invoke(executable, status=70), b"1\n")

    def test_child_isolation_and_reaping(self):
        self.probe(f"""
    {call("worker_id", want=0)}
    {call("bytes", 40)}
    mov x19, x0
    {call("workerTake", "x19", want=-22)}
    {call("workerPoll", 0, "x19", want=-22)}
    {call("osSocketPair", "x19", want=0)}
    ldp w20, w21, [x19]
    {call("socket_new")}
    mov x22, x0
    str w20, [x22]
    mov w9, #3
    strb w9, [x22, #4]
    {call("socket_new")}
    mov x23, x0
    {call("osFork")}
    cbnz x0, .parent
    {call("workerTake", "x23")}
    {call("worker_id")}
    mov x24, x0
    {call("osPid", want="x24")}
    {call("osRead", "x20", "x19", 0, 1, want=-9)}
    {call("osExit", 17)}
.parent:
    tbnz x0, #63, vc_trap
    mov x24, x0
    {call("osWait", "x24", "x19", want="x24")}
    ldrb w9, [x19, #1]
    cmp w9, #17
    b.ne vc_trap
    {call("socket_drop", "x22")}
    {call("osRead", "x21", "x19", 0, 1, want=0)}
    {call("osClose", "x21")}
    {call("osFork")}
    cbnz x0, .reap
    {call("osParentSignal", 1, 9, 0, 0, 0, want=0)}
    mov x0, #3
    str x0, [x19]
    str xzr, [x19, #8]
    mov x0, x19
    mov x1, #0
    mov x8, #101
    svc #0
    {call("osExit", 1)}
.reap:
    tbnz x0, #63, vc_trap
    mov x24, x0
    str w24, [x23, #36]
    {call("workerCount", want=1)}
    {call("socket_cleanup", 70, want=70)}
    {call("workerPoll", "x24", "x19", want=-10)}
    {call("socket_drop", "x23")}
    {call("workerCount", want=0)}
""")


if __name__ == "__main__":
    unittest.main(verbosity=2)
