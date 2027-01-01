"""A temporary array can disappear only when it dies at the reduction."""
import operator
import platform
import subprocess
import tempfile
import unittest
from pathlib import Path

from x86comparison_test import CORE, LINKER
from x86row_test import load, MASK


JOIN = bytes.fromhex("49 8d 9f 00 04 00 00 49 8b 32 48 8b 4e f8")
FUSED = bytes.fromhex("62 f2 fd 48 55 c9 62 f1 fd 48 d4 c1")
PROBE = bytes.fromhex("31 c0 0f a2 83 f8 07 0f 82")
POPCNT = bytes.fromhex("49 89 da b8 01 00 00 00 0f a2 f7 c1 00 00 80 00 0f 84")
OPS = {"and": operator.and_, "orr": operator.or_, "eor": operator.xor,
       "add": operator.add, "sub": operator.sub}


def program(n, op="and", *, same=False, size=None):
    """Use different lengths, incoming register values and wrapping data."""
    right = n + 3
    size = n if size is None else size
    factor = 0x9E3779B97F4A7C15
    counts = []
    for i in range(n):
        a = i * factor & MASK
        b = a if same else (17 - i) & MASK
        counts.append(bin(OPS[op](a, b) & MASK).count("1"))
    lines = [".text", ".Lmanaged_pair_scans:", "vc_main:", "stp x29, x30, [sp, #-16]!",
             *load(0, n), "bl vc_array", "mov x25, x0", *load(0, right), "bl vc_array",
             "mov x22, x0", *load(21, n), *load(4, factor), "mov x5, #17", "mov x6, #0",
             "cbz x21, .ready", ".fill:", "mul x7, x6, x4", "str x7, [x25, x6, lsl #3]",
             "sub x7, x5, x6", "str x7, [x22, x6, lsl #3]", "add x6, x6, #1",
             "cmp x6, x21", "b.lo .fill", ".ready:", "adrp x27, .Kused",
             "ldr x28, [x27, :lo12:.Kused]", "mov x23, #97", "bl .combine",
             "b.ne vc_trap", "b.lo vc_trap", "cmp x23, #97", "b.ne vc_trap",
             *load(4, sum(counts)), "cmp x0, x4", "b.ne vc_trap", "cmp x1, x21",
             "b.ne vc_trap", *load(4, size), "cmp x9, x4", "b.ne vc_trap",
             *load(4, sum(counts[:-1])), "cmp x12, x4", "b.ne vc_trap"]
    if n:
        lines += [*load(4, n if same else right), "cmp x2, x4", "b.ne vc_trap"]
    lines += [".done:", "ldp x29, x30, [sp], #16", "ret", ".combine:",
              "stp x29, x30, [sp, #-16]!"]
    for reg in range(19, 27, 2):
        lines.append(f"stp x{reg}, x{reg+1}, [sp, #-16]!")
    lines += [*load(0, size), "bl vc_array", "mov x23, x0", "movz x0, #0",
              "mov x12, x0", "mov x0, x21", "mov x20, x0", "mov x0, x12",
              "mov x19, x0", "mov x1, x20", "mov x0, x19", "cmp x0, x1", "b.hs .sum",
              ".Lrepeat11:"]
    for k, reg in enumerate((23, 25, 25 if same else 22)):
        if k:
            lines.append("str x0, [sp, #-16]!")
        lines += ["mov x1, x19", f"mov x0, x{reg}", "ldur x2, [x0, #-8]",
                  "cmp x1, x2", "b.hs vc_trap", "add x0, x0, x1, lsl #3"]
        if k:
            lines.append("ldr x0, [x0]")
    lines += ["mov x1, x0", "ldr x0, [sp], #16", f"{op} x0, x0, x1", "ldr x1, [sp], #16",
              "str x0, [x1]", "add x0, x19, #1", "mov x19, x0", "mov x1, x20",
              "cmp x0, x1", "b.lo .Lrepeat11", ".sum:", "movz x0, #0", "mov x20, x0",
              "mov x0, #0", "mov x12, x0", "mov x0, x23", "ldur x0, [x0, #-8]",
              "mov x19, x0", "mov x0, x12", "mov x24, x0", "mov x1, x19",
              "mov x0, x24", "cmp x0, x1", "b.hs .finish", ".Lrepeat12:",
              "mov x1, x0", "mov x0, x23", "add x0, x0, x1, lsl #3", "ldr x0, [x0]",
              "mov x26, x0", "mov x0, x20", "mov x12, x0", "mov x0, x26", "fmov d0, x0",
              "cnt v0.8b, v0.8b", "addv b0, v0.8b", "umov w0, v0.b[0]", "mov x1, x0",
              "mov x0, x12", "add x0, x0, x1", "mov x20, x0", "add x0, x24, #1",
              "mov x24, x0", "mov x1, x19", "cmp x0, x1", "b.lo .Lrepeat12",
              ".finish:", "mov x0, x20"]
    for reg in range(25, 18, -2):
        lines.append(f"ldp x{reg}, x{reg+1}, [sp], #16")
    return "\n".join(lines + ["ldp x29, x30, [sp], #16", "ret", ""])


def join_program(fields, sep, *, allocated=False, repeat=False, walk=True):
    """Use a stack vector of unpadded literals and an order-sensitive scalar reduction."""
    body = [".text", ".Lmanaged_pair_scans:", "vc_main:", "stp x29, x30, [sp, #-16]!",
            "sub sp, sp, #240", "mov x19, sp", "add x20, x19, #32",
            f"mov x0, #{len(fields)}", "stp x0, x0, [x19]", "str x20, [x19, #16]"]
    data = [".section .rodata"]
    for i, part in enumerate([*fields, sep]):
        name = f".piece{i}"
        data += [f".quad {len(part)}", name + ":"]
        if part:
            data.append(".byte " + ", ".join(map(str, part)))
        body += [f"adrp x1, {name}", f"add x1, x1, :lo12:{name}"]
        if i < len(fields):
            body.append(f"str x1, [x20, #{8*i}]")
    body += ["mov x0, x19", "mov x23, #97", "mov x11, #59", "mov x2, #36", "mov x16, #29"]
    if repeat:
        body += ["add x20, x19, #176", "add x4, x20, #24", "mov x6, #2",
                 "stp x6, x6, [x20]", "str x4, [x20, #16]", "stp x1, x1, [x4]",
                 "mov x21, #0", "mov x22, #2"]
    joined = sep.join(fields)
    total = len(joined)
    if walk:
        for b in joined:
            total = (total * 17 + b) & MASK
    body += ["bl .combine"]
    if fields and fields[-1]:
        last = fields[-1]
        lane = min(len(last) & -len(last), 8)
        tail = int.from_bytes(last[-lane:], "little")
        name = f".piece{len(fields)-1}"
        body += ["b.ne vc_trap", "b.lo vc_trap", "b.mi vc_trap", "b.vs vc_trap",
                 f"adrp x5, {name}", f"add x5, x5, :lo12:{name}", f"add x5, x5, #{len(last)}",
                 "cmp x3, x5", "b.ne vc_trap", "cbnz x2, vc_trap", *load(5, tail),
                 "cmp x9, x5", "b.ne vc_trap", f"cmp x10, #{len(last)}", "b.ne vc_trap"]
    body += [*load(4, total), "cmp x0, x4", "b.ne vc_trap", "cmp x23, #97", "b.ne vc_trap",
             "cmp x11, #59", "b.ne vc_trap", "cmp x16, #29", "b.ne vc_trap", "adrp x5, .Kused",
             "ldr x4, [x5, :lo12:.Kused]", ("cbz" if allocated else "cbnz") + " x4, vc_trap",
             ".done:", "add sp, sp, #240", "ldp x29, x30, [sp], #16", "ret",
             ".observe:", "ret", ".combine:", "stp x29, x30, [sp, #-16]!",
             "stp x23, x24, [sp, #-16]!"]
    if repeat:
        body += [".outer:", "mov x1, x21", "mov x0, x20", "str x1, [sp, #-16]!",
                 "bl vc_vector_slot", "ldr x1, [sp], #16", "ldr x0, [x0]", "mov x1, x0", "mov x0, x19"]
    body += ["bl vc_join_text", "mov x23, x0", "mov x0, x23", "ldur x0, [x0, #-8]",
             "mov x3, x1", "mov x8, x0"]
    if walk:
        body += ["mov x7, #17", "movz x0, #0", "mov x12, x0", "mov x0, x23", "ldur x0, [x0, #-8]",
                 "mov x25, x0", "mov x0, x12", "mov x24, x0", "mov x1, x25", "mov x0, x24",
                 "cmp x0, x1", "b.hs .finish", ".Lrepeat77:", "mov x1, x0", "mov x0, x23",
                 "add x0, x0, x1", "ldrb w0, [x0]", "mul x8, x8, x7", "add x8, x8, x0",
                 "add x0, x24, #1", "mov x24, x0", "mov x1, x25", "cmp x0, x1",
                 "b.lo .Lrepeat77", ".finish:"]
    if repeat:
        body += ["add x21, x21, #1", "mov x1, x22", "cmp x21, x1", "b.lo .outer"]
    body += ["mov x0, x8", "ldp x23, x24, [sp], #16", "ldp x29, x30, [sp], #16", "ret"]
    return "\n".join([*body, *data, ""])


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class ArrayReduction(unittest.TestCase):
    def execute(self, source, *, status=0, fused=True, capacity=234881024,
                changed=None, paths=False, joined=False):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            kernel = folder / "kernel.s"
            runtime = "".join((CORE / f"{name}.s").read_text() for name in
                              ("linker", "kernel", "collections", "io", "values", "checks"))
            runtime += "\n.bss\n.p2align 3\n.Kblobs:\n.Kblobs_end:\n" + (CORE / "arena.s").read_text()
            runtime = runtime.replace(".skip 234881024", f".skip {capacity}")
            if changed:
                self.assertIn(changed[0], runtime)
                runtime = runtime.replace(*changed)
            if status:
                # If a trap is missed, return success immediately. A later
                # result check must not accidentally supply the expected trap.
                source = source.replace("bl .combine\n", "bl .combine\nb .done\n")
            kernel.write_text(runtime)
            asm = folder / "probe.s"
            asm.write_text(source)
            exe = folder / "probe"
            subprocess.run([LINKER, asm, "-o", exe, "--kernel", kernel], check=True, timeout=30)
            exe.chmod(0o700)
            result = subprocess.run([exe], capture_output=True, timeout=5)
            self.assertEqual(result.returncode, status, result.stderr)
            image = exe.read_bytes()
            self.assertEqual(FUSED in image, fused)
            self.assertEqual(JOIN in image, joined)
            if paths:
                for pattern in (PROBE, POPCNT):
                    # Preserve the displacement while forcing the scalar
                    # POPCNT path or the original allocator and loops.
                    end = image.index(pattern, image.index(POPCNT)) + len(pattern)
                    self.assertLess(end, image.index(FUSED))
                    exe.write_bytes(image[:end-2] + b"\x90\xe9" + image[end:])
                    result = subprocess.run([exe], capture_output=True, timeout=5)
                    self.assertEqual(result.returncode, status, result.stderr)

    def test_short_join(self):
        for width in range(4, 9):
            for sep in (b"|", b"::", "→".encode(), b" / /"):
                fields = [b"wide", b"more!", b"12345678"[:width]]
                self.execute(join_program(fields, sep, repeat=True), fused=False, joined=True)
        for walk in (False, True):
            self.execute(join_program([b"abcdefgh"]*16, b"long", walk=walk),
                         fused=False, joined=True, capacity=224)

    def test_join_fallback(self):
        for fields, sep in (([], b""), ([b""], b"-"), ([b"first", b"", b"head"], b"::"),
                            ([b"good", b"x", b"last"], b"/"), ([b"123456789"], b"-"),
                            ([b"abcd"]*17, b"-"), ([b"wide"], b""), ([b"wide"], b"-----")):
            source = join_program(fields, sep, allocated=bool(fields))
            self.execute(source, fused=False, joined=True)
        # Tight capacity must retain allocation failures.
        source = join_program([b"abcdefgh"]*16, b"long", allocated=True)
        self.execute(source, fused=False, capacity=208)
        self.execute(source, fused=False, capacity=192, status=70)

    def test_join_escape_and_layout(self):
        source = join_program([b"four", b"five5"], b"::", allocated=True, repeat=True)
        for change in ("mov x5, x23", "bl .observe", "str x23, [x19, #8]", "mov x23, x23"):
            self.execute(source.replace("mov x3, x1", change+"\nmov x3, x1"), fused=False)
        self.execute(source.replace(".outer:", ".outer:\nmov x4, x23"), fused=False)
        for changed in (("vc_join_text:\n", "vc_join_text:\n    mov x0, x0\n"),
                        (".Vjoin_done:\n", ".Vjoin_done:\n    mov x0, x0\n"),
                        (".quad .Karena_end - .Karena", ".quad 1048576")):
            self.execute(source, changed=changed, fused=False)
        # A branch to the ordinary consumer must see its incoming result.
        source = join_program([b"five5"], b"/", allocated=True)
        source = source.replace("bl vc_join_text", "bl vc_join_text\nb .alt\nbl vc_join_text\n.alt:")
        self.execute(source, fused=False, joined=True)

    def test_reduction(self):
        for op in OPS:
            for n in range(512, 520):
                with self.subTest(op=op, n=n):
                    self.execute(program(n, op), paths=True)
            self.execute(program(1025, op, same=True))

    def test_short_and_empty(self):
        for n in (0, 1, 3, 511):
            self.execute(program(n))

    def test_no_bump(self):
        if "popcnt" not in Path("/proc/cpuinfo").read_text().split():
            self.skipTest("allocation elision requires POPCNT")
        # A soft collection threshold must not prevent elision when the
        # physical tail has room. Check the real bump pointer on return.
        for n in (512, 513, 156250):
            source = program(n, "eor").replace(
                "bl .combine", "adrp x8, .Alimit\nstr xzr, [x8, :lo12:.Alimit]\nbl .combine")
            source = source.replace(".done:", "ldr x4, [x27, :lo12:.Kused]\ncmp x4, x28\nb.ne vc_trap\n.done:")
            self.execute(source)

    def test_failed_checks(self):
        self.execute(program(513, size=1 << 23), status=70)
        self.execute(program(513, size=512), status=70)
        for reg in (22, 25):
            source = program(513).replace("bl .combine", f"mov x4, #512\nstur x4, [x{reg}, #-8]\nbl .combine")
            self.execute(source, status=70)
        # Extents include 16 bytes of header, padding and a spare NUL.
        exact = 2 * 4128 + 4160
        self.execute(program(513), capacity=exact)
        self.execute(program(513), capacity=exact-16, status=70)

    def test_escape_and_alternate_entry(self):
        source = program(521, "sub")
        # The caller consumes the pointer itself, or can still see it
        # through a register that is no longer restored in the epilogue.
        returned = source.replace(".finish:\nmov x0, x20", ".finish:\nmov x0, x23")
        returned = returned.replace("bl .combine", "bl .combine\nldur x4, [x0, #-8]\n"
                                    "cmp x4, #521\nb.ne vc_trap\nb .done")
        self.execute(returned, fused=False)
        exposed = source.replace("ldp x23, x24", "ldp x13, x24")
        exposed = exposed.replace("cmp x23, #97", "ldur x4, [x23, #-8]\ncmp x4, #521")
        self.execute(exposed, fused=False)
        # A separate call may enter the ordinary code after the prefix.
        self.execute(source.replace("bl vc_array\nmov x23, x0", "bl vc_array\nb .other\n"
                                    "bl vc_array\n.other:\nmov x23, x0"))

    def test_changed_instructions(self):
        source = program(517)
        for before, after in (
            (".Lmanaged_pair_scans:", ""),
            ("mov x12, x0\nmov x0, x21", "mov x12, x0\nmov x0, x21\nmov x0, x0"),
            ("b.hs .sum", "b.hs .finish"),
            ("b.hs .finish", "b.hs vc_trap"),
            (".finish:", ".finish:\nmov x0, x23"),
        ):
            self.execute(source.replace(before, after), fused=False)
        for changed in (
            ("vc_array:\n", "vc_array:\n    mov x0, x0\n"),
            (".Awords:\n", ".Awords:\n    mov x0, x0\n"),
            (".quad .Karena_end - .Karena", ".quad 1048576"),
        ):
            self.execute(source, changed=changed, fused=False)


if __name__ == "__main__":
    unittest.main()
