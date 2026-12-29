"""Verify the hosted bootstrap boundary with only the detached Vela tools."""
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
BIN = HERE.parents[3] / ".build"
RUNTIME = HERE.parents[1] / "src/runtime"


def call(name, *args, want=None):
    def operand(a):
        return f"#{a}" if isinstance(a, int) else a
    code = [f"mov x{i}, {operand(v)}" for i, v in enumerate(args)]
    code.append("bl vc_" + name)
    if want is not None:
        code.extend([f"mov x9, {operand(want)}", "cmp x0, x9", "b.ne vc_trap"])
    return "\n".join(code)


class Boundary(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(dir=BIN)
        cls.addClassCleanup(tmp.cleanup)
        cls.work = Path(tmp.name)
        cls.env = dict(os.environ, PATH="")
        cls.runner = []
        if platform.machine() not in ("aarch64", "arm64"):
            cls.runner = [shutil.which("qemu-aarch64"), "-L", "/"]
        for tool in ("vela-core", "vela-core-link"):
            shutil.copy2(BIN / tool, cls.work / tool)
        cls.adapters = subprocess.check_output(
            ["/bin/sh", HERE / "linux.sh"], cwd=cls.work, env=cls.env)
        cls.kernel = cls.work / "kernel.s"
        common = ("program.s", "kernel.s", "collections.s", "io.s", "checks.s", "values.s", "files.s")
        cls.adapters += b"".join((HERE / f).read_bytes() for f in ("services.s", "reactor.s", "jobs.s", "pool.s"))
        cls.kernel.write_bytes(b"".join((HERE / f).read_bytes() for f in common) + cls.adapters)

    def invoke(self, exe, *args, status=0):
        p = subprocess.run([*self.runner, self.work / exe, *args], env=self.env, cwd=self.work,
                           capture_output=True, timeout=30)
        self.assertEqual(p.returncode, status, p.stderr)
        self.assertEqual(p.stderr, b"")
        return p.stdout

    def assemble(self, name, source):
        asm = self.work / (name + ".s")
        asm.write_text(source)
        self.invoke("vela-core-link", asm, "-o", name, "--kernel", self.kernel)
        (self.work / name).chmod(0o700)
        return name

    def probe(self, code, *args):
        program = self.assemble(self._testMethodName, f"""
.text
vc_main:
    stp x29, x30, [sp, #-16]!
    {code}
    ldp x29, x30, [sp], #16
    ret
""")
        self.assertEqual(self.invoke(program, *args), b"")


class Linux(Boundary):
    def test_exact_signatures(self):
        # Compare the actual Vela declarations to both the compiler's
        # allowlist and the complete generated assembly API.
        names = set()
        checks = []
        tags = {"u64": "1", "string": "2", "Blob": "B", "u8[]": "9", "mut u8[]": "8",
                "u64[]": "6", "mut u64[]": "4"}
        for module in ("linuxsys", "hostsys", "services", "sockets", "reactor", "jobs"):
            data = (RUNTIME / (module + ".vel")).read_text()
            for line in data.splitlines():
                if not line.startswith("extern "):
                    continue
                name, params, result = re.fullmatch(
                    r"extern fn (\w+)\(([^)]*)\)(?: -> (\w+(?:<u64>)?))?", line).groups()
                types = "".join(tags[re.sub(r"\w+: ", "", s)] for s in params.split(", ") if s)
                tag = {None: 0, "u64": 1, "Blob": 14, "string": 2,
                       "Result": 16777218, "Result<u64>": 16777217}[result]
                names.add(name)
                checks.append(f'check("linuxsys_{name}", {tag}, "{types}")')
        # The bundle supplies the callback bridge after parsing modules.
        names.update(("reactorInstall", "jobInstall", "jobInstallWord"))
        public = r"^vc_((?:os|directory|monotonic|socket|worker|reactor|job|pool)[A-Z]\w+):"
        self.assertCountEqual(names, re.findall(public, self.adapters.decode(), re.M))
        for suffix, result in [("", 16777218), ("Word", 16777217)]:
            name = f"linuxsys_jobInstall{suffix}"
            # Validate every signature word including each callback.
            records = {0: [6, 0, 4, 1, 2, 230000, 230036, 230072],
                       230000: [1, result, 2], 230036: [3, 0, 23, 1, result],
                       230072: [6, 1, 4, 8, 8, 4, 1, 1]}
            checks.extend(f'p[{base+i}] = {field}' for base, fields in records.items()
                          for i, field in enumerate(fields, 1))
            checks.append(f'if !linux.linuxExtern("{name}", p, 0) {{ fail("{name}") }}')
            for base, fields in records.items():
                if base:
                    checks.extend([f'p[{base+35}] = 1',
                                   f'if linux.linuxExtern("{name}", p, 0) {{ fail("scoped job") }}',
                                   f'p[{base+35}] = 0'])
                checks.append(f"""for i in {base+1}..{base+1+len(fields)} {{
    p[i] = p[i] ^ 1
    if linux.linuxExtern("{name}", p, 0) {{ fail("{name}") }}
    p[i] = p[i] ^ 1
}}""")
        main = self.work / "validate.vel"
        main.write_text("""
import linux
fn check(name: string, result: u64, types: string) {
    p = array(10)
    p[3] = types.len
    p[4] = result
    for i in 0..types.len {
        p[i + 5] = types[i] - '0'
        if types[i] == 'B' { p[i + 5] = 14 }
    }
    if !linux.linuxExtern(name, p, 2) { fail(name) }
    if linux.linuxExtern(name + "x", p, 2) || linux.linuxExtern(name, p, ~0) { fail(name) }
    for i in 3..5 + types.len {
        p[i] = p[i] ^ 1
        if linux.linuxExtern(name, p, 2) { fail(name) }
        p[i] = p[i] ^ 1
    }
}
fn main() {
    p = array(230108)
    name = "linuxsys_reactorInstall"
    p[1] = 4
    p[3] = 4
    p[4] = 1
    p[5] = 8
    p[6] = 230000
    p[230001] = 6
    p[230002] = 1
    p[230003] = 23
    p[230004] = 18
    p[230005] = 8
    p[230006] = 4
    p[230007] = 1
    p[230008] = 1
    if !linux.linuxExtern(name, p, 0) { fail(name) }
    p[230035] = 1
    if linux.linuxExtern(name, p, 0) { fail("scoped reactor") }
    p[230035] = 0
    for i in 1..7 {
        p[i] = p[i] ^ 1
        if linux.linuxExtern(name, p, 0) { fail(name) }
        p[i] = p[i] ^ 1
    }
    for i in 230001..230009 {
        p[i] = p[i] ^ 1
        if linux.linuxExtern(name, p, 0) { fail(name) }
        p[i] = p[i] ^ 1
    }
""" + "\n".join(checks) + "\n}\n")
        asm = self.invoke("vela-core", main, HERE / "linux.vel")
        self.assertEqual(self.invoke(self.assemble("validate", asm.decode())), b"")

    def test_cells_and_arguments(self):
        self.probe(f"""
    {call("osCellSet", 262143, -1)}
    {call("osCellSet", 262144, 9)}
    {call("osCellGet", 262144, want=0)}
    {call("osCellGet", 262143, want=-1)}
    {call("bytes", 4)}
    mov x19, x0
    {call("osArg", 1, "x19", want=4)}
    {call("osArg", 2, "x19", want=0)}
    {call("osCellStore", 65535, "x19")}
    {call("osCellStore", 65536, "x19")}
    strb wzr, [x19]
    {call("osCellBlob", 65535)}
    mov x20, x0
    {call("osCellBlob", 65536)}
    cbz x0, vc_trap
    ldur x9, [x0, #-8]
    cbnz x9, vc_trap
    mov x1, x0
    mov x0, #65535
    bl vc_osCellStore
    {call("osCellBlob", 65535)}
    ldur x9, [x0, #-8]
    cbnz x9, vc_trap
    {call("arg", 1)}
    mov x1, x20
    bl vc_equal
    cbz x0, vc_trap
""", "test", "oversize")

    def test_socket_pair_and_views(self):
        self.probe(f"""
    {call("bytes", 8)}
    mov x19, x0
    {call("bytes", 16)}
    mov x20, x0
    {call("osTime", "x19", want=-22)}
    {call("osTime", "x20", want=0)}
    {call("osRealtime", "x20", want=0)}
    {call("osRandom", "x20", 2, want=-22)}
    {call("osRandom", "x20", 0, want=16)}
    {call("osDatagramPair", "x19", want=0)}
    ldp w21, w22, [x19]
    {call("osClose", "x21")}
    {call("osClose", "x22")}
    {call("osSocketPair", "x19", want=0)}
    ldp w21, w22, [x19]
    mov w9, #171
    strb w9, [x20, #3]
    {call("view", "x20", 2, 2)}
    mov x23, x0
    {call("osWrite", "x21", "x23", 1, 2, want=-22)}
    {call("osWrite", "x21", "x23", 1, 1, want=1)}
    {call("osRead", "x22", "x23", 0, 1, want=-22)}
    {call("osRead", "x22", "x20", -1, 2, want=-22)}
    {call("osRead", "x22", "x20", 15, 1, want=1)}
    ldrb w9, [x20, #15]
    cmp w9, #171
    b.ne vc_trap
    {call("osShutdown", "x21", 1, want=0)}
    {call("osRead", "x22", "x20", 0, 1, want=0)}
    {call("osClose", "x21")}
    {call("osClose", "x22")}
    {call("osRead", "x22", "x20", 0, 1, want=-9)}
""")

    def test_udp_loopback(self):
        self.probe(f"""
    {call("bytes", 16)}
    mov x19, x0
    mov w9, #2
    strb w9, [x19]
    mov w9, #127
    strb w9, [x19, #4]
    mov w9, #1
    strb w9, [x19, #7]
    {call("bytes", 16)}
    mov x20, x0
    {call("bytes", 16)}
    mov x21, x0
    {call("osSocket", 1, 2, 0, want=-22)}
    {call("osSocket", 2, 2050, 0)}
    tbnz x0, #63, vc_trap
    mov x22, x0
    {call("osListen", "x22", -1, want=-22)}
    {call("osAccept", "x22", -1, want=-22)}
    {call("view", "x19", 0, 4)}
    mov x23, x0
    {call("osSetOption", "x22", 1, 2, "x23", want=0)}
    {call("osSetOption", "x22", 1, 9, "x23", want=-22)}
    {call("osBind", "x22", "x19", want=0)}
    {call("osLocal", "x22", "x19", want=0)}
    {call("view", "x19", 0, 16)}
    mov x24, x0
    {call("osConnect", "x22", "x24", want=0)}
    {call("osPeer", "x22", "x20", want=0)}
    {call("equal", "x19", "x20", want=1)}
    {call("osSendTo", "x22", "x23", 5, "x24", want=-22)}
    {call("osSendTo", "x22", "x23", 4, "x24", want=4)}
    str w22, [x20]
    mov w9, #1
    str w9, [x20, #4]
    {call("osPollMany", "x20", 4097, "x21", want=-22)}
    {call("osPollMany", "x20", 3, "x21", want=-22)}
    {call("osPollMany", "x20", 1, "x21", want=1)}
    {call("osPoll", "x20", "x21", want=1)}
    {call("osRecvFrom", "x22", "x21", "x20", want=4)}
    {call("equal", "x19", "x20", want=1)}
    ldr w9, [x21]
    ldr w10, [x19]
    cmp w9, w10
    b.ne vc_trap
    {call("osError", "x22", "x20", want=0)}
    {call("osClose", "x22")}
""")

    def test_fork_and_drain(self):
        self.probe(f"""
    {call("osPid")}
    mov x19, x0
    {call("osKill", 0, 0, want=-22)}
    {call("osDrain", 2, want=-22)}
    {call("osDrain", 1, want=0)}
    {call("osDraining", want=0)}
    {call("osKill", "x19", 15, want=0)}
    {call("osDraining", want=1)}
    {call("osDrain", 0, want=0)}
    {call("osCellSet", 0, 8)}
    {call("osFork")}
    cbnz x0, .parent
    {call("osParentSignal", 1, 9, 0, 0, 0, want=0)}
    {call("osParent", want="x19")}
    {call("osCellSet", 0, 2)}
    {call("osExit", 47)}
.parent:
    tbnz x0, #63, vc_trap
    mov x20, x0
    {call("bytes", 4)}
    mov x21, x0
    {call("osWait", "x20", "x21", want="x20")}
    ldrb w9, [x21, #1]
    cmp w9, #47
    b.ne vc_trap
    {call("osCellGet", 0, want=8)}
""")


if __name__ == "__main__":
    unittest.main(verbosity=2)
