"""Exercise the bootstrap value ABI independently of compiler lowering."""
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

from toolchain import BIN, EMULATE, MACHINE

HERE = Path(__file__).resolve().parent
# Use the linker rebuilt by the self-hosted suite, even in a checkout
# that also has a reference bootstrap in .build.
LINKER = BIN / "vela-core-link"
RUN = ["qemu-aarch64", "-L", "/"] if EMULATE else []
INVALID_TEXT = b"expected NUL-free UTF-8 text"


def literal(data):
    # No trailing sentinel. In particular a length divisible by eight can
    # run right up to the header of the next string.
    body = ".byte " + ", ".join(map(str, data)) if data else ""
    return f".p2align 3\n.quad {len(data)}\n{body}\n"


def load(name, reg=0):
    return f"adrp x{reg}, {name}\nadd x{reg}, x{reg}, :lo12:{name}\nadd x{reg}, x{reg}, #8\n"


def conversion(data):
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return b"\n" + INVALID_TEXT + b"\n"
    if 0 in data:
        return b"\n" + INVALID_TEXT + b"\n"
    return data + b"\n\n"


class Values(unittest.TestCase):
    def probe(self, code, *, table=(), status=0, error=b"", **values):
        with tempfile.TemporaryDirectory(dir=BIN) as temp:
            cwd = Path(temp)
            kernel = cwd / "kernel.s"
            kernel.write_bytes(b"".join((HERE / name).read_bytes() for name in
                                        ("program.s", "kernel.s", "collections.s", "values.s")))
            asm, exe = cwd / "probe.s", cwd / "probe"
            data = "".join(f".p2align 3\n{name}:\n{literal(value)}" for name, value in values.items())
            asm.write_text(f"""
.section .rodata
{data}
.p2align 3
.cases:
{''.join(map(literal, table))}
.text
vc_main:
    stp x29, x30, [sp, #-16]!
    {code}
    ldp x29, x30, [sp], #16
    ret

.report:
    stp x0, x30, [sp, #-16]!
    ldr x0, [x0]
    bl vc_print
    ldr x0, [sp]
    bl vc_result_error
    ldr x30, [sp, #8]
    add sp, sp, #16
    b vc_print
""")
            linked = subprocess.run([*RUN, LINKER, asm, "-o", exe, "--kernel", kernel],
                                    cwd=cwd, capture_output=True, timeout=30)
            self.assertEqual(linked.returncode, 0, linked.stderr)
            exe.chmod(0o700)
            elf = exe.read_bytes()
            self.assertEqual(struct.unpack_from("<HH", elf, 16), (3, MACHINE))
            for i in range(struct.unpack_from("<H", elf, 56)[0]):
                kind, flags = struct.unpack_from("<II", elf, 64 + i * 56)
                self.assertNotIn(kind, (2, 3))  # No PT_DYNAMIC or PT_INTERP.
                self.assertNotEqual(flags & 3, 3)
            proc = subprocess.run([*RUN, exe], cwd=cwd, capture_output=True, timeout=10)
            self.assertEqual(proc.returncode, status, proc.stderr)
            self.assertEqual(proc.stderr, error)
            return proc.stdout

    def test_result_defaults(self):
        actual = self.probe(f"""
    mov x0, #0
    bl vc_success
    ldp x9, x10, [x0]
    cbnz x9, vc_trap
    cbnz x10, vc_trap
    bl vc_result_error
    bl vc_print
    bl vc_empty
    bl vc_failure
    bl .report
    {load('message')}
    mov x1, #0
    bl vc_failure_value
    ldr x9, [x0]
    cbnz x9, vc_trap
    bl vc_result_error
    bl vc_print
    {load('message')}
    bl vc_as_bytes
    bl .report
""", message=b"message")
        self.assertEqual(actual, b"\n\noperation failed\nmessage\nmessage\n\n")

    def test_nul_free_utf8(self):
        cases = [b"", b"\x00", b"a\x00z", b"prefix\x00", b"a" * 64, "a©雪🏜".encode()]
        cases.extend(bytes([i]) for i in range(256))
        for lead in (0xC0, 0xC1, 0xC2, 0xDF, 0xE0, 0xE1, 0xED, 0xEF, 0xF0, 0xF1, 0xF4, 0xF5):
            for second in (0x7F, 0x80, 0x8F, 0x90, 0x9F, 0xA0, 0xBF, 0xC0):
                tail = bytes([0x80]) * ((lead >= 0xE0) + (lead >= 0xF0))
                cases.append(b"a" + bytes([lead, second]) + tail + b"z")
        for seq in ("µ".encode(), "水".encode(), "𐀀".encode(), b"\xf4\x8f\xbf\xbf"):
            for i in range(1, len(seq)):
                cases.extend([seq[:i], seq[:i] + b"?", seq[:i] + b"\x7f" + seq[i + 1:]])
        actual = self.probe(f"""
    {load('.cases', 19)}
    mov x20, #{len(cases)}
.next_case:
    mov x0, x19
    bl vc_as_text
    bl .report
    ldur x9, [x19, #-8]
    add x19, x19, x9
    add x19, x19, #15
    and x19, x19, #-8
    subs x20, x20, #1
    b.ne .next_case
""", table=cases)
        self.assertEqual(actual, b"".join(map(conversion, cases)))

    def test_text_order_and_slices(self):
        pairs = [("a", "a"), ("a", "ab"), ("ab", "a"), ("ab", "snow"), ("snow", "ab")]
        order = "".join(f"{load(left)}{load(right, 1)}bl vc_text_less\nbl vc_print_bool\n"
                        for left, right in pairs)
        slices = "".join(f"{load('snow')}\nmov x1, #{start}\nmov x2, #{stop}\n"
                         "bl vc_slice_result\nbl .report\n"
                         for start, stop in [(0, 3), (3, 3), (0, 1), (2, 3), (3, 0), (0, -1)])
        actual = self.probe(order + slices, a=b"a", ab=b"ab", snow="雪".encode())
        self.assertEqual(actual, ("false\ntrue\nfalse\ntrue\nfalse\n雪\n\n\n\n" +
                                 "\nslice splits a UTF-8 character\n" * 2 +
                                 "\nslice index out of bounds\n" * 2).encode())

    def test_views_and_ownership(self):
        actual = self.probe(f"""
    {load('source')}
    bl vc_thaw
    mov x19, x0
    mov x1, #1
    mov x2, #4
    bl vc_view
    mov x20, x0
    mov x1, #1
    mov x2, #2
    bl vc_view
    mov x21, x0
    bl vc_byte_data
    add x9, x19, #2
    cmp x0, x9
    b.ne vc_trap
    cmp x1, #2
    b.ne vc_trap
    mov x0, x20
    bl vc_freeze
    mov x22, x0
    mov x0, x20
    bl vc_as_text
    mov x23, x0
    mov x0, x20
    mov x1, #1
    mov x2, #2
    bl vc_snapshot
    mov x24, x0
    mov w9, #33
    strb w9, [x19, #2]
    mov x0, x22
    bl vc_print
    mov x0, x23
    bl .report
    mov x0, x24
    bl .report
    mov x0, x21
    bl vc_as_text
    bl .report
    {load('source')}
    bl vc_print
    {load('snow')}
    mov x1, #0
    mov x2, #2
    bl vc_view
    bl vc_as_text
    bl .report
    {load('source')}
    mov x1, #6
    mov x2, #0
    bl vc_view
    bl vc_as_text
    bl .report
""", source=b"abcdef", snow="雪".encode())
        self.assertEqual(actual, b"bcde\nbcde\n\ncd\n\n!d\n\nabcdef\n\n" + INVALID_TEXT + b"\n\n\n")

    def test_snapshot_and_wide_load(self):
        data = bytes([0, 254, 1, 0, 3, 4, 5, 6, 255, 0])
        snapshots = "".join(f"mov x0, x19\nmov x1, #{start}\nmov x2, #{count}\n"
                            "bl vc_snapshot\nbl .report\n"
                            for start, count in [(0, 8), (8, 0), (9, 0), (8, 1), (-1, 1), (1, -1)])
        actual = self.probe(f"""
    {load('source')}
    mov x1, #1
    mov x2, #8
    bl vc_view
    mov x19, x0
    mov x1, #0
    bl vc_little64
    bl vc_number
    bl vc_print
    {snapshots}
""", source=data)
        self.assertEqual(actual, str(int.from_bytes(data[1:9], "little")).encode() + b"\n" +
                         data[1:9] + b"\n\n\n\n" + 4 * b"\ninvalid byte range\n")

    def test_copy_bytes(self):
        ranges = [(6, 4, 0), (6, 0, 1), (7, 0, 0), (0, 4, 1), (1, 5, 0), (0, -1, 1),
                  (-1, 0, 1), (1, 1, -1), (2, 0, 4), (0, 0, 4)]
        copies = "".join(f"""
    mov x0, x19
    mov x1, #{at}
    mov x2, x20
    mov x3, #{start}
    mov x4, #{size}
    bl vc_copy_bytes
    bl vc_print_bool
    mov x0, x19
    bl vc_print
""" for at, start, size in ranges)
        actual = self.probe(f"""
    {load('source')}
    bl vc_thaw
    mov x19, x0
    mov x1, #1
    mov x2, #4
    bl vc_view
    mov x20, x0
    {copies}
    mov x0, x20
    mov x1, #0
    mov x2, x19
    mov x3, #0
    mov x4, #1
    bl vc_copy_bytes
    bl vc_print_bool
    mov x0, x19
    bl vc_print
""", source=b"abcdef")
        self.assertEqual(actual, b"true\nabcdef\n" + b"false\nabcdef\n" * 7 +
                         b"true\nabbcde\ntrue\nbbcdde\nfalse\nbbcdde\n")

    def test_packed_vectors(self):
        for capacity in (0, 1, 17):
            with self.subTest(capacity=capacity):
                actual = self.probe(f"""
    mov x0, #{capacity}
    bl vc_byte_vector
    mov x19, x0
    mov x20, #0
.push:
    mov x0, x19
    mov x1, x20
    bl vc_push_byte
    add x20, x20, #1
    cmp x20, #256
    b.lo .push
    ldr x9, [x19]
    cmp x9, #256
    b.ne vc_trap
    ldr x21, [x19, #16]
    mov x20, #0
.read:
    mov x0, x19
    mov x1, x20
    bl vc_byte_slot
    add x9, x21, x20
    cmp x0, x9
    b.ne vc_trap
    ldrb w9, [x0]
    cmp x9, x20
    b.ne vc_trap
    add x20, x20, #1
    cmp x20, #256
    b.lo .read
""")
                self.assertEqual(actual, b"")

    def test_join_text(self):
        actual = self.probe(f"""
    bl vc_vector
    mov x19, x0
    {load('separator', 1)}
    bl vc_join_text
    bl vc_print
    mov x0, x19
    {load('word', 1)}
    bl vc_push
    mov x0, x19
    {load('separator', 1)}
    bl vc_join_text
    bl vc_print
    bl vc_empty
    mov x1, x0
    mov x0, x19
    bl vc_push
    mov x0, x19
    {load('word', 1)}
    bl vc_push
    mov x0, x19
    {load('separator', 1)}
    bl vc_join_text
    bl vc_print
    bl vc_empty
    mov x1, x0
    mov x0, x19
    bl vc_join_text
    bl vc_print
""", word=b"cookie", separator=b"; ")
        self.assertEqual(actual, b"\ncookie\ncookie; ; cookie\ncookiecookie\n")

    def test_out_of_bounds_traps(self):
        view = load("source") + "mov x1, #1\nmov x2, #8\nbl vc_view\n"
        for start, count in [(9, 0), (1, 8), (-1, 1), (2, -1)]:
            with self.subTest(start=start, count=count):
                self.probe(view + f"mov x1, #{start}\nmov x2, #{count}\nbl vc_view\n",
                           source=b"0123456789", status=70, error=b"byte view out of bounds\n")
        for start in (1, -1):
            with self.subTest(start=start):
                self.probe(view + f"mov x1, #{start}\nbl vc_little64\n", source=b"0123456789",
                           status=70, error=b"64-bit read out of bounds\n")
        self.probe("bl vc_vector\nmov x1, #256\nbl vc_push_byte\n", status=70,
                   error=b"byte exceeds 255\n")
        self.probe("bl vc_vector\nmov x1, #0\nbl vc_byte_slot\n", status=70,
                   error=b"index 0, length 0\n")


if __name__ == "__main__":
    unittest.main(verbosity=2)
