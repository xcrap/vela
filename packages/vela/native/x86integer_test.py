"""Compare Vela's integer lowering against the same AArch64 instructions."""
from pathlib import Path
import platform
import shutil
import struct
import subprocess
import tempfile
import unittest

import x86comparison_test


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CODE = 0x40000000
BANK = 0x60000000
SCRATCH = BANK + 4096


def execute(path, machine, text, bank, scratch):
    """Run a static ELF with a read-execute text and a separate writable bank."""
    data = struct.pack("<65Q", *bank).ljust(4096, b"\0") + scratch
    data_at = (4096 + len(text) + 4095) & -4096
    header = struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\2\1\1", 2, machine, 1,
                         CODE + 4096, 64, 0, 0, 64, 56, 2, 0, 0, 0)
    header += struct.pack("<II6Q", 1, 5, 0, CODE, CODE, 4096 + len(text), 4096 + len(text), 4096)
    header += struct.pack("<II6Q", 1, 6, data_at, BANK, BANK, len(data), max(8192, len(data)), 4096)
    path = Path(path)
    path.write_bytes((header.ljust(4096, b"\0") + text).ljust(data_at, b"\0") + data)
    path.chmod(0o700)
    runner = ["qemu-aarch64", "-L", "/"] if machine == 183 else []
    out = subprocess.run([*runner, path.resolve()], check=True, capture_output=True, timeout=10)
    return list(struct.unpack("<65Q", out.stdout))


def run_x86(path, code, bank=None, scratch=b""):
    """Run emitted instructions with R15 pointing to the bank, then return all 65 words."""
    slots = [0] * 65
    if bank is not None:
        slots[:len(bank)] = bank
    # mov r15d,BANK; ...; write(1, r15, 520); exit(0)
    text = bytes.fromhex("41 bf") + struct.pack("<I", BANK) + code
    text += bytes.fromhex("b8 01000000 89c7 4c89fe ba 08020000 0f05 31ff b8 3c000000 0f05")
    return execute(path, 62, text, slots, scratch)


PROBE = """
import encode
import x86
IMPORTS

fn main() {
    src = readFile(arg(1))?
    count = 0
    for c in src { if c == 10 { count = count + 1 } }
    data = heap(264 * (count + 2))
    filled = x86.sync(mut data, 8, false)
    x86.put(mut data, 4, 4, filled - 8)
    start = 0
    at = 264
    for i in 0..src.len {
        if src[i] == 10 {
            line = slice(src, start, i)?
            word = encode.instruction(line, 0, 0)
            if word == ~0 { fail("cannot encode " + line) }
            end = 0
            LOWER
            if end <= at + 8 || end > at + 264 { fail("cannot lower " + line) }
            for j in 0..4 {
                data[at + j] = (word >> (8 * j)) & 255
                data[at + j + 4] = ((end - at - 8) >> (8 * j)) & 255
            }
            at = at + 264
            start = i + 1
        }
    }
    spilled = x86.sync(mut data, at + 8, true)
    x86.put(mut data, at + 4, 4, spilled - at - 8)
    writeBlob(arg(2), freeze(data))?
}
"""


class Translator:
    """Build a test driver using only the standalone Vela tools."""

    def __init__(self, directory, *modules):
        self.dir = Path(tempfile.mkdtemp(dir=directory))
        main = self.dir / "main.vel"
        imports = "\n".join(f"import {m}" for m in modules)
        lower = "\n".join(f"if end == 0 {{ end = {m}.emit(word, mut data, at + 8) }}" for m in modules)
        main.write_text(PROBE.replace("IMPORTS", imports).replace("LOWER", lower))
        sources = [HERE / (name + ".vel") for name in
                   ("encode", "a64args", "a64mem", "a64simd", "x86", *modules)]
        core = HERE.parent / "bootstrap/core"
        kernel = self.dir / "kernel.s"
        kernel.write_bytes(b"".join((core / (f + ".s")).read_bytes() for f in
                                    ("program", "kernel", "collections", "io", "values", "checks")))
        asm = self.dir / "probe.s"
        native = ROOT / ".build/x86_64"
        asm.write_bytes(self.run(native / "vela-core", main, *sources))
        self.probe = self.dir / "probe"
        self.run(native / "vela-core-link", asm, "-o", self.probe, "--kernel", kernel)
        self.probe.chmod(0o700)

    def run(self, *args):
        run = subprocess.run(args, capture_output=True, timeout=30)
        if run.returncode:
            raise AssertionError(run.stderr.decode())
        return run.stdout

    def compile(self, lines):
        """Return the AArch64 and x86-64 bytes for a list of assembly instructions."""
        with tempfile.TemporaryDirectory(dir=self.dir) as temporary:
            source = Path(temporary) / "input"
            source.write_text("".join(line + "\n" for line in lines))
            dest = Path(temporary) / "output"
            self.run(self.probe, source, dest)
            raw = dest.read_bytes()
        arm, x86 = bytearray(), bytearray()
        for at in range(0, len(raw), 264):
            size = struct.unpack_from("<I", raw, at + 4)[0]
            if 0 < at < len(raw) - 264:
                arm.extend(raw[at:at+4])
            x86.extend(raw[at+8:at+8+size])
        return bytes(arm), bytes(x86)


FLAGS = ((7, 31), (6, 30), (0, 29), (11, 28))  # x86 SF/ZF/CF/OF, ARM NZCV


def run_arm(path, code, bank):
    """Keep x30 as the bank address. Save x0..x29, SP and NZCV around the test."""
    initial = bank.copy()
    initial[64] = sum(((bank[64] >> x) & 1) << a for x, a in FLAGS)

    def transfer(slot, reg, store=False):
        return (0xf9000000 if store else 0xf9400000) | (slot << 10) | (30 << 5) | reg

    def encode(words):
        return struct.pack("<%dI" % len(words), *words)

    # movz x30, #BANK>>16, lsl #16 / msr nzcv, x29 / mov sp, x29
    before = [0xd2a0001e | ((BANK >> 16) << 5), transfer(64, 29), 0xd51b421d,
              transfer(31, 29), 0x910003bf]
    before += [transfer(i, i) for i in range(30)]
    after = [transfer(i, i, True) for i in range(30)]
    # mov x29, sp / mrs x29, nzcv / write(1, x30, 520) / exit(0)
    after += [0x910003fd, transfer(31, 29, True), 0xd53b421d, transfer(64, 29, True),
              0xd2800020, 0xaa1e03e1, 0xd2804102, 0xd2800808, 0xd4000001,
              0xd2800000, 0xd2800ba8, 0xd4000001]
    result = execute(path, 183, encode(before) + code + encode(after), initial, b"")
    result[64] = sum(((result[64] >> a) & 1) << x for x, a in FLAGS)
    return result


@unittest.skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64", "Linux x86-64")
class InPlace(unittest.TestCase):
    execute = x86comparison_test.Comparisons.execute

    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.tool = Translator(cls.temp.name, "x86integer")

    def test_registers_and_flags(self):
        mask = (1 << 64) - 1
        _, empty = self.tool.compile([])
        # Compare each result and every untouched bank word. XMM and
        # memory-backed operands exercise the ordinary fallback.
        for reg in (0, 2, 6, 12, 16, 19, 20, 21, 29):
            dest = f"x{reg}"
            for line, compute, length in [
                ("and {}, {}, #65535", lambda x, y: x & 65535, 7),
                ("orr {}, {}, #0xffffffffffffff80", lambda x, y: x | (mask - 127), 4),
                ("eor {}, {}, #1", lambda x, y: x ^ 1, 4),
                ("and {}, {}, #0xffffffff", lambda x, y: x & 0xffffffff, None),
                ("eor {}, {}, x1", lambda x, y: x ^ y, 3),
                ("orr {}, {}, x1, lsr #4", lambda x, y: x | (y >> 4), None),
                ("lsl {}, {}, #63", lambda x, y: x << 63, 4),
                ("lsr {}, {}, #3", lambda x, y: x >> 3, 4),
                ("asr {}, {}, #7", lambda x, y: (x - ((x >> 63) << 64)) >> 7, 4),
                ("mul {}, {}, x1", lambda x, y: x * y, 4),
                ("madd {}, {}, x1, {}", lambda x, y: x * y + x, None),
            ]:
                with self.subTest(op=line, dest=dest):
                    _, code = self.tool.compile([line.format(dest, dest, dest)])
                    for x, y in ((0, 7), (0x8123456789abcdef, 0xabc123), (mask, mask)):
                        bank = list(range(65))
                        bank[reg], bank[1], bank[64] = x, y, 0x8c1
                        result = run_x86(self.tool.dir / "test", code, bank)
                        bank[reg] = compute(x, y) & mask
                        self.assertEqual(result, bank)
                    if reg not in (6, 16) and length is not None:
                        self.assertEqual(len(code) - len(empty), length)

    def test_scaled_add_and_displacement(self):
        # Exercise both aliases, the high SIB index, forced displacement
        # on RBP/R13, the R12 base and a stack pointer distinct from ZR.
        mask = (1 << 64) - 1
        _, empty = self.tool.compile([])
        for line, dest, compute, length in [
            ("add x0, x0, x0, lsl #1", 0, lambda b: 3 * b[0], 4),
            ("add x20, x21, x20, lsl #3", 20, lambda b: b[21] + b[20] * 8, 5),
            ("add x19, x29, x12, lsl #2", 19, lambda b: b[29] + b[12] * 4, 5),
            ("add x2, x20, x1", 2, lambda b: b[20] + b[1], 4),
            ("add x1, x6, #1", 1, lambda b: b[6] + 1, 9),
            ("sub x20, x21, #128", 20, lambda b: b[21] - 128, 4),
            ("add x0, x20, #128", 0, lambda b: b[20] + 128, 8),
            ("sub sp, x0, #4095, lsl #12", 31, lambda b: b[0] - (4095 << 12), 7),
            ("add x1, sp, #127", 1, lambda b: b[31] + 127, 4),
            ("asr x2, x0, #63", 2, lambda b: mask, 7),
            ("lsr x19, x21, #61", 19, lambda b: b[21] >> 61, 7),
            ("lsl x19, x6, #4", 19, lambda b: b[6] << 4, 9),
            ("add x2, x0, x2, lsr #61", 2, lambda b: b[0] + (b[2] >> 61), 7),
            ("add x20, x19, x20, asr #3", 20, lambda b: b[19] + ((b[20] - (1 << 64)) >> 3), 7),
            ("add x2, x2, x2, lsr #61", 2, lambda b: b[2] + (b[2] >> 61), None),
            ("add x0, xzr, x1, lsl #1", 0, lambda b: b[1] * 2, None),
            ("add x0, x1, xzr", 0, lambda b: b[1], None),
            ("add x0, x1, x2, lsl #4", 0, lambda b: b[1] + b[2] * 16, None),
            ("add x0, x1, x2, lsr #3", 0, lambda b: b[1] + (b[2] >> 3), None),
            ("add w0, w1, w2, lsl #2", 0, lambda b: (b[1] + b[2] * 4) & 0xffffffff, None),
        ]:
            with self.subTest(line=line):
                _, code = self.tool.compile([line])
                bank = [mask - i * 0x1122334455 for i in range(65)]
                bank[64] = 0x8c1
                result = run_x86(self.tool.dir / "test", code, bank)
                bank[dest] = compute(bank) & mask
                self.assertEqual(result, bank)
                if length is not None:
                    self.assertEqual(len(code) - len(empty), length)

    def test_register_branches_preserve_saved_flags(self):
        image = self.execute("""
    movz x20, #0x8000, lsl #48
    mov x0, #1
    cmp x0, #1
    cbz x20, vc_trap
    cbnz w20, vc_trap
    tbz x20, #63, vc_trap
    tbnz x0, #1, vc_trap
    cbnz xzr, vc_trap
    b.ne vc_trap
""")
        for code in ("4d 85 e4 0f 84", "45 85 e4 0f 85", "49 0f ba e4 3f 0f 83",
                     "48 0f ba e3 01 0f 82"):
            self.assertTrue(bytes.fromhex(code) in image, code)

    def test_constant_groups(self):
        # Inspect the hot instruction as well as running the translated
        # program. Try a GPR, a high GPR, an XMM home and a bank slot.
        for reg in (0, 20, 7, 16):
            image = self.execute(f"""
    cmp x0, x0
    movz x{reg}, #0xface, lsl #32
    movk x{reg}, #0xabcd, lsl #48
    movk x{reg}, #0x1234
    movk x{reg}, #0x5678, lsl #16
    b.ne vc_trap
    ubfx x1, x{reg}, #32, #16
    mov x2, #0xface
    cmp x1, x2
    b.ne vc_trap
    lsr x1, x{reg}, #48
    mov x2, #0xabcd
    cmp x1, x2
    b.ne vc_trap
""")
            opcode = {0: "48bb", 20: "49bc"}.get(reg, "48b8")
            self.assertTrue(bytes.fromhex(opcode + "34127856cefacdab") in image)

    def test_constant_entries(self):
        # Skip the initial MOVN and enter at each subsequent MOVK.
        for entry in range(4):
            jump = "" if entry == 0 else f"b .part{entry}"
            if entry == 2:
                jump = "adrp x6, .part2\n    add x6, x6, :lo12:.part2\n    br x6"
            values = [0xa000c0000b00ffff, 0xa000c0000b000000, 0xa00000000b000000, 0xa000000000000000]
            expected = values[entry]
            checks = "".join(f"""
    ubfx x1, x0, #{shift}, #16
    mov x2, #{(expected >> shift) & 65535}
    cmp x1, x2
    b.ne vc_trap
""" for shift in range(0, 64, 16))
            self.execute(f"""
    mov x0, #0
    {jump}
    movn x0, #0
.part1:
    movk x0, #0xc000, lsl #32
.part2:
    movk x0, #0xb00, lsl #16
.part3:
    movk x0, #0xa000, lsl #48
    {checks}""")

    def test_constant_width_and_fallback(self):
        self.execute("""
    movn w0, #0
    movk w0, #0x1234
    movk w0, #33
    lsr x1, x0, #32
    cbnz x1, vc_trap
    and x2, x0, #65535
    cmp x2, #33
    b.ne vc_trap
    movn x0, #0
    movk w0, #11, lsl #16
    movz x1, #44
    movk x0, #22
    cmp x1, #44
    b.ne vc_trap
    lsr x2, x0, #16
    cmp x2, #11
    b.ne vc_trap
    movz x0, #1
    add x0, x0, #5
    movk x0, #9, lsl #16
    and x0, x0, #65535
    cmp x0, #6
    b.ne vc_trap
""")


@unittest.skipUnless(platform.system() == "Linux" and platform.machine() == "x86_64"
                     and shutil.which("qemu-aarch64"), "requires x86-64 Linux and qemu-aarch64")
class IntegerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.tool = Translator(cls.temp.name, "x86integer")

    def compare(self, lines, inputs=((0x8000111180000001, 0xffffffffffffffff, 0x8c1),)):
        arm, x86 = self.tool.compile(lines)
        for a, b, flags in inputs:
            with self.subTest(a=a, b=b, flags=flags):
                bank = [0] * 65
                bank[0], bank[1], bank[31], bank[64] = a, b, SCRATCH, flags
                expected = run_arm(self.tool.dir / "arm", arm, bank)
                got = run_x86(self.tool.dir / "x86", x86, bank)
                got[64] &= 0x8c1
                self.assertEqual(expected, got)

    def test_constants_and_stack(self):
        self.compare([
            "mov x2, sp", "sub sp, sp, #496", "add x3, sp, #4095, lsl #12",
            "add x4, sp, x0, lsl #2", "add sp, sp, w0, uxtw #3", "mov x5, sp",
            "mov x6, #-1", "movk x6, #0xabcd, lsl #48", "movz x7, #0xfedc, lsl #32",
            "movn x8, #0xff, lsl #16", "mov x9, x0", "movk w9, #12, lsl #16",
            "mov w10, w0", "mov w11, #0xffff0000", "mov x12, xzr",
            "mov x16, #0x3333333333333333", "mov x29, x0", "movk x29, #0xabcd",
        ])

    def test_flags(self):
        self.compare([
            "adds x2, x1, #1", "adc x3, x1, xzr", "cset w4, eq",
            "subs x5, xzr, x0", "adc x6, x1, xzr", "cset x7, lo",
            "cmn w0, w0", "neg w8, w0", "cinc w9, w8, vs",
            "cmp x0, x1", "add x10, x0, x1, asr #7", "csinc x11, x0, x1, hi",
            "cmp w0, #1", "csel w12, w0, w1, gt", "cset x13, vs",
            "subs w14, w1, w0, lsr #3",
        ], [(0x8000000080000000, 0xffffffffffffffff, 0), (3, 5, 0x8c1), (0, 0, 0)])

    def test_conditions(self):
        names = "eq ne hs lo mi pl vs vc hi ls ge lt gt le".split()
        lines = [f"cset x{i + 2}, {cond}" for i, cond in enumerate(names)]
        lines += [f"csel w{i + 16}, w0, w1, {cond}" for i, cond in enumerate(names)]
        self.compare(lines, [(0xabc00000ff, 0xffc0000007, sum(((v >> i) & 1) << x
                             for i, (x, _) in enumerate(FLAGS))) for v in range(16)])

    def test_logic_and_mask(self):
        self.compare([
            "and x2, x0, #0xaaaaaaaaaaaaaaaa", "orr w3, w0, #0x0ff00ff0",
            "eor x4, x0, #0xff8000000000000f", "mvn w5, w0", "bic x6, x1, x0, lsr #2",
            "bics w7, w0, w1, lsl #1", "cset w8, ne", "tst x1, #0x8000000000000000",
            "cset x9, mi", "eor x10, x0, x1, asr #63", "ands x11, x0, x1",
        ])

    def test_bits(self):
        self.compare([
            "ubfx x2, x0, #4, #39", "ubfx w3, w0, #31, #1", "lsl x4, x0, #63",
            "lsr w5, w1, #0", "asr x6, x0, #57", "asr w7, w0, #17",
            "lsl w8, w0, w1", "lsr x9, x0, x1", "asr w10, w0, w1",
            "clz x11, x0", "clz w12, w0", "clz x13, xzr", "clz w14, wzr",
        ], [(0x8001000080010000, 61, 0), (0x1234, 64, 0x8c1), (0x123400000000, 32, 1)])

    def test_products_and_division(self):
        self.compare([
            "mul x2, x0, x1", "umulh x3, x0, x1", "madd w4, w0, w1, w1",
            "msub x5, x0, x1, x0", "udiv x6, x0, x1", "udiv w7, w0, w1",
            "sdiv x8, x0, x1", "sdiv w9, w0, w1",
        ], [(0x8000000000000000, 0xffffffffffffffff, 0x8c1),
            (0x80000000, 0xffffffff, 0), (1234, 0, 1), (1234, 0x100000000, 0),
            (0xffffffffffffffff, 3, 0), (0x1234567890, 0xfffffffffffffff3, 0)])

    def test_other_instruction_classes(self):
        for op in ("ldr x0, [x1]", "str w1, [x2]", "adrp x0, test", "br x1", "bl test",
                   "svc #0", "fadd d0, d1, d2"):
            with self.subTest(op=op), self.assertRaisesRegex(AssertionError, "cannot lower"):
                self.tool.compile([op])


if __name__ == "__main__":
    unittest.main()
