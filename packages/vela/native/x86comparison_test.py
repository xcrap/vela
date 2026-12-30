"""Native compare/branch fusion must retain every alternate entry and NZCV use."""
import platform
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
LINKER = ROOT / ".build/x86_64/vela-core-link"
CORE = ROOT / "packages/vela/bootstrap/core"


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class Comparisons(unittest.TestCase):
    def execute(self, body, status=0):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            kernel = folder / "kernel.s"
            kernel.write_bytes(b"".join((CORE / f"{name}.s").read_bytes() for name in
                                        ("program", "kernel", "collections", "io", "values", "checks")))
            source = folder / "probe.s"
            source.write_text(".text\nvc_main:\n" + body + "\n    ret\n")
            exe = folder / "probe"
            subprocess.run([LINKER, source, "-o", exe, "--kernel", kernel], check=True, timeout=30)
            exe.chmod(0o700)
            result = subprocess.run([exe], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, status, result.stderr)
            return exe.read_bytes()

    def test_vector_calls_keep_slow_path_and_registers(self):
        for push, load, store in (("vc_push", "ldr x9, [x12, #8]", "49 89 34 f8"),
                                  ("vc_push_byte", "ldrb w9, [x12, #1]", "41 88 34 38")):
            make = "vc_byte_vector" if push == "vc_push_byte" else "vc_vector_capacity"
            body = f"""
    stp x29, x30, [sp, #-16]!
    mov x0, #1
    bl {make}
    mov x1, #26
    bl {push}
    b.hs vc_trap
    cmp x2, #1
    b.ne vc_trap
    mov x1, #37
    bl {push}
    {load}
    cmp x9, #37
    b.ne vc_trap
    cmp x2, #2
    b.ne vc_trap
    ldp x29, x30, [sp], #16
"""
            plain = self.execute(body)
            fast = self.execute(".Lmanaged_pair_scans:\n" + body)
            self.assertGreater(fast.count(bytes.fromhex(store)), plain.count(bytes.fromhex(store)))

    def test_reserved_byte_push_still_checks_range(self):
        for value in (256, -1):
            self.execute(f"""
.Lmanaged_pair_scans:
    stp x29, x30, [sp, #-16]!
    mov x0, #8
    bl vc_byte_vector
    mov x1, #{value}
    bl vc_push_byte
    ldp x29, x30, [sp], #16
""", status=70)

    def test_hot_branch_and_set(self):
        image = self.execute("""
    mov x0, #43
    cmp x0, #42
    b.lo vc_trap
    cmp x0, #42
    cset x0, hi
    cmp x0, #1
    b.ne vc_trap
""")
        # No PUSHF, flag store, or jump over the old consumer on the hot path.
        self.assertIn(bytes.fromhex("48 83 fb 2a 0f 82"), image)
        self.assertIn(bytes.fromhex("48 83 fb 2a 0f 97 c3 0f b6 db 48 83 fb 01"), image)

    def test_independent_conditional_entries(self):
        self.execute("""
    mov x1, #2
    cmp x1, #3
    b .enter_set
    cmp x1, #1
.enter_set:
    cset x0, lo
    cbz x0, vc_trap
    cmp x1, #2
    b .enter_branch
    cmp x1, #3
.enter_branch:
    b.ne vc_trap
    cmp x1, #0
    b .taken
    cmp x1, #3
.taken:
    b.hs .ok
    b vc_trap
.ok:
    nop
""")

    def test_live_flags_on_either_edge(self):
        self.execute("""
    mov x1, #2
    cmp x1, #3
    b.hs vc_trap
    adc x9, xzr, xzr
    cbnz x9, vc_trap
    cmp x1, #2
    b.eq .check
    cmp x1, #0
    b vc_trap
.check:
    b.ne vc_trap
    cmp x1, #1
    cset x0, gt
    mov x2, #0
    adc x2, x2, xzr
    cbz x2, vc_trap
    cmp x1, #3
    b.lo .success
    b vc_trap
.success:
    ret
""")

    def test_all_conditions_and_integer_extremes(self):
        lines = []
        for a in (0, 1, (1 << 63) - 1, 1 << 63, (1 << 64) - 1):
            for b in (0, 1, 1 << 63, (1 << 64) - 1):
                sign = 1 << 63
                neg = bool((a - b) & sign)
                overflow = bool((a ^ b) & (a ^ (a - b)) & sign)
                for i, value in ((1, a), (2, b)):
                    lines.append(f"    movz x{i}, #{value & 65535}")
                    for shift in (16, 32, 48):
                        lines.append(f"    movk x{i}, #{(value >> shift) & 65535}, lsl #{shift}")
                tests = (("eq", a == b), ("ne", a != b), ("hs", a >= b), ("lo", a < b),
                         ("mi", neg), ("pl", not neg), ("vs", overflow), ("vc", not overflow),
                         ("hi", a > b), ("ls", a <= b), ("ge", neg == overflow),
                         ("lt", neg != overflow), ("gt", a != b and neg == overflow),
                         ("le", a == b or neg != overflow))
                for cond, expected in tests:
                    lines.extend(["    cmp x1, x2", f"    cset x0, {cond}",
                                  f"    cmp x0, #{int(expected)}", "    b.ne vc_trap"])
        self.execute("\n".join(lines))


if __name__ == "__main__":
    unittest.main(verbosity=2)
