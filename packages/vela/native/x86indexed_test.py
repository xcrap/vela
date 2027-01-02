"""Checked byte and word updates preserve bounds, register state and ordering."""
import platform
import unittest

import x86comparison_test
from x86row_test import load, MASK

# MOV [R14-16],R13 keeps the actual spill without changing SP on success.
FOLD = bytes.fromhex("4d 89 6e f0")
# A second identical check lets the linker subtract the memory operand in place.
REUSE = bytes.fromhex("4c 2b 2b")
DIRECT = bytes.fromhex("49 89 d8 4c 89 0b")
# Four ordered ADD byte ptr [r10+rdi],imm8 operations per group.
HISTOGRAM = bytes.fromhex("4c 21 df 41 80 04 3a")
ROLLING = bytes.fromhex("49 0f af c1 4c 01 e0 49 89 d8 4d 21 d8")
PAIR = bytes.fromhex("48 85 ff 0f 85")


def probe(length, iterations, mask, addend, subtract=True, destination=21, entry="", self_add=False,
          *, stream=None, incoming="add", fold="add", spill=""):
    """Build a checked update with a changing index and five non-GPR locals."""
    words = [MASK - 5, 19, 0x8000000000000000, 0, 177]
    body = ["sub sp, sp, #64", "mov x25, sp", "add x25, x25, #8"]
    body += load(0, length) + ["stur x0, [x25, #-8]"]
    for i, value in enumerate(words):
        body += load(0, value) + [f"str x0, [x25, #{8*i}]"]
    initial = 0 if spill == "header" else MASK - 16
    offset = {"": 0, "header": 16, "slot": 32}[spill]
    if offset:
        body.append(f"add sp, sp, #{offset}")
    step = []
    bound = mask
    masking = "mov x1, x24"
    if stream is not None:
        factor, bias = stream
        step = ["mov x0, x19", *load(1, factor), "mul x0, x0, x1", *load(1, bias),
                "add x0, x0, x1", "mov x19, x0"]
        bound = (mask + 1) & MASK
        masking = "sub x1, x24, #1"
    body += load(21, initial) + load(24, bound) + load(19, addend)
    body += load(22, 0) + load(20, 0) + load(28, iterations)
    op = "sub" if subtract else "add"
    update = "\n".join(step)
    reduction = f"mov x0, x22\nmov x1, x21\n{fold} x0, x0, x1\nmov x22, x0" if fold else ""
    body.append(f"""
    {entry}
.Lrepeat21:
    {update}
    mov x0, x20
    {masking}
    and x0, x0, x1
    mov x26, x0
.body:
    mov x0, x21
    str x0, [sp, #-16]!
    mov x1, x26
    mov x0, x25
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .bad
    add x0, x0, x1, lsl #3
    ldr x0, [x0]
    mov x1, x0
    ldr x0, [sp], #16
    {op} x0, x0, x1
    mov x1, x{21 if self_add else 19}
    {incoming} x0, x0, x1
    mov x{destination}, x0
    mov x1, x26
    mov x0, x25
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .bad
    add x0, x0, x1, lsl #3
    mov x12, x0
    mov x0, x19
    mov x1, x12
    str x0, [x1]
    {reduction}
    add x20, x20, #1
    mov x1, x28
    cmp x20, x1
    b.lo .Lrepeat21
""")
    total = initial
    score = 0
    for i in range(iterations):
        if stream is not None:
            addend = (addend * factor + bias) & MASK
        slot = i & mask
        before = total
        if spill == "header":
            length = before
        if spill == "slot":
            words[1] = before
        if slot >= length:
            break
        rhs = total if self_add else addend
        if incoming == "sub":
            rhs = -rhs
        value = (total + (-words[slot] if subtract else words[slot]) + rhs) & MASK
        if destination == 26:
            slot = value
            if slot >= length:
                break
        else:
            total = value
        words[slot] = addend
        if fold:
            score = {"add": score + total, "sub": score - total, "eor": score ^ total}[fold] & MASK
    failed = slot >= length
    if failed:
        body += ["b vc_trap", ".bad:", "b.lo vc_trap", "cmp x0, x25", "b.ne vc_trap",
                 "cmp x1, x26", "b.ne vc_trap"]
        if destination == 21:
            body += ["ldr x0, [sp], #16", "cmp x0, x21", "b.ne vc_trap"]
    else:
        body += ["b.ne vc_trap", "b.lo vc_trap", "b .ok", ".bad:", "b vc_trap", ".ok:"]
    body += ["mov x0, sp", f"sub x0, x0, #{offset}", "add x0, x0, #8", "cmp x0, x25", "b.ne vc_trap",
             "ldur x0, [sp, #-16]"]
    for reg, value in [(0, before), (2, length), (20, i if failed else iterations),
                       (19, addend), (21, total), (22, score), (26, slot), (28, iterations)]:
        body += load(4, value) + [f"cmp x{reg}, x4", "b.ne vc_trap"]
    for i, value in enumerate(words):
        body += load(4, value) + [f"ldr x0, [x25, #{8*i}]", "cmp x0, x4", "b.ne vc_trap"]
    body.append(f"add sp, sp, #{64-offset}")
    return "\n".join(body)


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class IndexedLoops(unittest.TestCase):
    execute = x86comparison_test.Comparisons.execute

    def test_rolling_updates(self):
        for count in (1, 2, 3, 4, 5, 37, 91):
            for mask, factor, bias in ((0, 3, 1), (2, MASK, 0), (3, 0x12345678, 0x80123456),
                                       (4, 0x1234567890abcedf, MASK - 2)):
                image = self.execute(probe(5, count, mask, MASK - 2, stream=(factor, bias)))
                self.assertIn(ROLLING, image)

    def test_rolling_directions_and_fallbacks(self):
        for subtract in (True, False):
            for incoming in ("add", "sub"):
                for fold in ("add", "sub", "eor", None):
                    image = self.execute(probe(4, 23, 3, 505, subtract, stream=(7, 9), incoming=incoming, fold=fold))
                    self.assertIn(ROLLING, image)
        for length, mask in ((1, 3), (0, 3), (3, MASK), (5, 1 << 60)):
            self.execute(probe(length, 13, mask, 33, stream=(5, 91)))
        self.assertNotIn(ROLLING, self.execute(probe(4, 11, 3, 211, stream=(11, 3), self_add=True)))

    def test_rolling_spill_aliases(self):
        # Header alias changes the first bounds verdict. A slot alias
        # changes each old word read and the final contents of the array.
        for spill in ("header", "slot"):
            image = self.execute(probe(4, 13, 3, 77, stream=(31, 801), spill=spill))
            self.assertIn(ROLLING, image)

    def test_indexed_arguments(self):
        # The second spill can replace the second length. A branch into
        # the middle must still execute the original load and pops.
        signature = bytes.fromhex("4c 89 d6 48 89 d3 4d 8d 76 20")
        for mode in ("word", "byte", "alternate", "first", "second", "alias", "changed"):
            first = mode == "first"
            second = mode in ("second", "alias")
            byte = mode == "byte"
            alias = mode == "alias"
            code = ["sub sp, sp, #64", "mov x25, sp", "add x20, x25, #8",
                    "mov x0, #2", "str x0, [x25]", f"mov x0, #{0 if alias else 513}",
                    "str x0, [x20]", "mov x0, #721", "str x0, [x20, #8]",
                    "mov x22, x20", "mov x26, #1", "mov x0, #67"]
            if alias:
                code += ["sub x22, x25, #24", "mov x4, #2", "stur x4, [x22, #-8]"]
            if first:
                code += ["mov x26, #0"]
            if mode == "alternate":
                code += ["str x0, [sp, #-16]!", "mov x1, #0", "mov x0, x20", "b .inside"]
            code += ["str x0, [sp, #-16]!", "mov x0, x26", "sub x0, x0, #1",
                     "mov x1, x0", "mov x0, x20", ".inside:", "ldur x2, [x0, #-8]",
                     "cmp x1, x2", "b.hs .bad1"]
            code += (["add x0, x0, x1", "ldrb w0, [x0]"] if byte else
                     ["add x0, x0, x1, lsl #3", "ldr x0, [x0]"])
            code += ["str x0, [sp, #-16]!", "mov x1, x26", "mov x0, x22",
                     "ldur x2, [x0, #-8]", "cmp x1, x2", "b.hs .bad2",
                     "add x0, x0, x1, lsl #3", "ldr x0, [x0]", "mov x2, x0",
                     "ldr x1, [sp], #16", "ldr x0, [sp], #16"]
            if mode == "second":
                code[code.index("mov x1, x26"):code.index("mov x1, x26")+1] = [
                    "mov x0, x26", "add x0, x0, #1", "mov x1, x0"]
            if mode == "changed":
                code.insert(code.index("mov x2, x0"), "add x0, x0, #1")
            if first or second:
                code += ["b vc_trap", ".bad1:", "b.lo vc_trap"]
                if first:
                    code += ["cmp x0, x20", "b.ne vc_trap", "add x1, x1, #1", "cbnz x1, vc_trap",
                             "ldr x0, [sp], #16", "b .done"]
                else:
                    code += ["b vc_trap"]
                code += [".bad2:", "b.lo vc_trap"]
                if second:
                    code += ["cmp x0, x22", "b.ne vc_trap", f"cmp x2, #{0 if alias else 2}",
                             "b.ne vc_trap", "ldr x1, [sp], #16", f"cmp x1, #{0 if alias else 513}",
                             "b.ne vc_trap", "ldr x0, [sp], #16"]
                else:
                    code += ["b vc_trap"]
            else:
                code += ["b.hs vc_trap", f"cmp x1, #{1 if byte else 513}", "b.ne vc_trap",
                         f"cmp x2, #{722 if mode == 'changed' else 721}", "b.ne vc_trap",
                         "b .done", ".bad1:", ".bad2:", "b vc_trap"]
            code += [".done:", "cmp x0, #67", "b.ne vc_trap", "mov x0, sp", "cmp x0, x25",
                     "b.ne vc_trap", "add sp, sp, #64"]
            image = self.execute("\n".join(code))
            self.assertEqual(signature in image, mode != "changed", mode)

    def descent(self, words, index, limit, value, *, shift=1, signed=True, reverse=False,
                invert=False, length=None, entry=False, changed=False):
        """Check both exits, the captured index and word, and every store."""
        def key(n):
            return n - (1 << 64) if signed and n >> 63 else n

        def keep(a, b):
            return key(a) <= key(b) if reverse else key(a) >= key(b)

        if signed:
            condition, opposite = ("le", "gt") if reverse else ("ge", "lt")
        else:
            condition, opposite = ("ls", "hi") if reverse else ("hs", "lo")
        length = len(words) if length is None else length
        data = words.copy()
        code = ["sub sp, sp, #256", "mov x19, sp", "add x19, x19, #8"]
        code += load(0, length) + ["stur x0, [x19, #-8]"]
        for k, word in enumerate(data):
            code += load(0, word) + [f"str x0, [x19, #{8*k}]"]
        code += load(26, index) + load(20, limit) + load(23, value)
        code += ["mov x2, #77", "mov x12, #18", "mov x21, #91", "mov x13, #92", "mov x24, #93"]
        if entry:
            code += ["b .inside"]
        code += [".walk:", "mov x0, x26", "mov x1, x20", "cmp x0, x1", "cset x0, ls",
                 "cbz x0, .end", ".inside:", "mov x0, x26", f"lsl x0, x0, #{shift}", "mov x21, x0"]
        check = ["mov x0, x19", "ldur x2, [x0, #-8]", "cmp x1, x2", "b.hs .bad",
                 "add x0, x0, x1, lsl #3"]
        code += ["mov x1, x21", *check, "ldr x0, [x0]", "mov x13, x0", "mov x0, x21",
                 "add x0, x0, #1", "mov x1, x0", *check, "ldr x0, [x0]", "mov x24, x0"]
        for a, b in ((13, 24), (23, 13)):
            code += [f"mov x0, x{a}", "mov x12, x0", f"mov x0, x{b}", "mov x1, x0",
                     "mov x0, x12", "cmp x0, x1"]
            if a == 13:
                code += [f"b.{condition} .select", "mov x0, x24", "mov x13, x0", "mov x0, x21",
                         "add x0, x0, #1", "mov x21, x0", ".select:"]
        code += [f"cset x0, {opposite if invert else condition}",
                 "cbnz x0, .copy" if invert else "cbz x0, .copy", f"b.{opposite} vc_trap",
                 "mov x17, #2", "b .check", ".copy:", "mov x1, x26", *check, "mov x12, x0",
                 "mov x0, x13", "mov x1, x12", "str x0, [x1]", "mov x0, x21", "mov x26, x0",
                 "b .walk", ".end:", "b.ls vc_trap", "mov x17, #1", "b .check", ".bad:",
                 "b.lo vc_trap", "cmp x0, x19", "b.ne vc_trap", "mov x17, #3", ".check:"]
        if changed == "alias":
            code[code.index("mov x0, x23")] = "mov x0, x13"
        elif changed:
            code.insert(code.index(".select:"), "mov x13, x13")
        child, best, other, size = 91, 92, 93, 77
        address = None
        status = 1
        while entry or index <= limit:
            entry = False
            child = (index << shift) & MASK
            size = length
            if child >= length:
                status, operand = 3, child
                break
            best = data[child]
            if child + 1 >= length:
                status, operand = 3, child + 1
                break
            other = data[child+1]
            if not keep(best, other):
                best, child = other, child + 1
            if keep(value, best):
                status = 2
                break
            data[index] = best
            address = index
            index = child
        expected = [(2, size), (13, best), (17, status), (20, limit), (21, child), (23, value),
                    (24, other), (26, index)]
        if status == 1:
            expected += [(0, 0), (1, limit)]
        elif status == 2:
            expected += [(0, int(not invert)), (1, best), (12, value)]
        else:
            expected += [(1, operand)]
        if status != 2:
            if address is None:
                expected += [(12, 18)]
            else:
                code += [f"add x4, x19, #{8*address}", "cmp x12, x4", "b.ne vc_trap"]
        for reg, word in expected:
            code += load(4, word) + [f"cmp x{reg}, x4", "b.ne vc_trap"]
        for i, word in enumerate(data):
            code += load(4, word) + [f"ldr x0, [x19, #{8*i}]", "cmp x0, x4", "b.ne vc_trap"]
        return self.execute("\n".join(code + ["add sp, sp, #256"]))

    def test_checked_descent_signed_unsigned_and_bounds(self):
        pair = bytes.fromhex("49 8b 1c cb 49 8b 74 cb 08")
        data = [1, 3, MASK, 9, 4, 5, 6, 8, 11, 12, 13, 14, 15, 16, 17, 18]
        for index, limit, value, kwargs in (
            (1, 7, 0, {}), (1, 7, 0, {"signed": False}), (1, 7, MASK, {"signed": False}),
            (1, 7, 8, {"invert": True}), (1, 7, 10, {"reverse": True}), (1, 7, 1, {"entry": True}),
            (2, 1, 0, {"entry": True}), (1, 3, 0, {"shift": 2}), (1, 1, 0, {"shift": 3}),
            (2, 1, 0, {"length": 0}), (1 << 63, 1 << 63, 10, {}),
            (1 << 62, 1 << 62, 10, {"shift": 2}), (MASK-1, MASK, 10, {}),
            (1, 7, 0, {"length": 7}), (1, 7, 0, {"length": 2}), (1, MASK, 10, {}),
        ):
            with self.subTest(index=index, limit=limit, value=value, options=kwargs):
                image = self.descent(data, index, limit, value, **kwargs)
                self.assertIn(pair, image)
                self.assertEqual(bytes.fromhex("43 0f 18 0c c3") in image, kwargs.get("shift", 1) == 1)
        self.assertNotIn(pair, self.descent(data, 2, 1, 0, changed="alias"))
        equal = [0, 0, 7, 7, 9, 8, 21, 22]
        self.assertIn(pair, self.descent(equal, 1, 3, 0))
        self.assertNotIn(pair, self.descent(data, 1, 7, 0, changed=True))

    def histogram(self, count, factor, bias, shift, amount, *, size=8, length=8, start=3,
                  entry=False, byte_mask=255, shared=False, copied=False, compare_local=False):
        seed = MASK - 17
        state = seed
        data = bytearray.fromhex("ff 03 87 09 7f 35 03 01")
        for counter in range(start, start + count):
            state = (state * factor + bias) & MASK
            slot = (state >> shift) & ((size - 1) & MASK)
            if slot >= length:
                break
            data[slot] = (data[slot] + amount) & byte_mask
        failed = slot >= length
        end = start + count
        inc = ([f"add x0, x0, #{bias}"] if bias < 4096 else
               [*load(1, bias), "add x0, x0, x1"])
        op = "add" if amount >= 0 else "sub"
        step = ["add x21, x21, #1"]
        if copied:
            step = ["add x0, x21, #1", "mov x21, x0"]
        compare = 0 if copied and not compare_local else 21
        code = ["sub sp, sp, #16", "add x22, sp, #8", f"mov x0, #{length}", "str x0, [sp]",
                *load(0, 0x0103357f098703ff), "str x0, [x22]", *load(23, seed),
                *load(12, factor), *load(20, end), *load(21, start), *load(25, size),
                "mov x0, x23", "b .inside" if entry else "", ".Lrepeat11:", "mov x0, x23",
                ".inside:", "mul x0, x0, x12", *inc, "mov x23, x0", f"lsr x0, x0, #{shift}",
                f"sub x1, x{20 if shared else 25}, #1", "and x0, x0, x1", "mov x19, x0", "mov x1, x19",
                "mov x0, x22", "ldur x2, [x0, #-8]", "cmp x1, x2", "b.hs .bad",
                "add x0, x0, x1", "mov x1, x0", "ldrb w0, [x0]", f"{op} x0, x0, #{abs(amount)}",
                f"and x0, x0, #{byte_mask}", "strb w0, [x1]", *step, "mov x1, x20",
                f"cmp x{compare}, x1", "b.lo .Lrepeat11"]
        if failed:
            code += ["b vc_trap", ".bad:", "b.lo vc_trap", "cmp x0, x22", "b.ne vc_trap",
                     "cmp x1, x19", "b.ne vc_trap"]
        else:
            code += ["b.ne vc_trap", "b.lo vc_trap", f"cmp x0, #{end if copied else data[slot]}", "b.ne vc_trap",
                     "cmp x1, x20", "b.ne vc_trap", "b .done", ".bad:", "b vc_trap", ".done:"]
        for reg, value in ((2, length), (12, factor), (19, slot), (20, end),
                           (21, counter if failed else end), (23, state), (25, size)):
            code += [*load(4, value), f"cmp x{reg}, x4", "b.ne vc_trap"]
        code += ["ldr x0, [sp, #8]", *load(4, int.from_bytes(data, "little")), "cmp x0, x4",
                 "b.ne vc_trap", "add sp, sp, #16"]
        return self.execute("\n".join(code))

    def test_histogram_wrapping_and_ordered_collisions(self):
        for count in (1, 4, 5, 6, 7, 8, 9, 47, 1053):
            with self.subTest(count=count):
                image = self.histogram(count, 0x1112334455, 14917, 15, 1)
                self.assertEqual(image.count(HISTOGRAM), 4)

    def test_histogram_copied_counter(self):
        # The temporary must contain the incremented counter on exit.
        for count, bias, options in [
            (4, 3, {}),
            (5, 147, dict(size=1, length=1)),
            (57, 14917, {}),
            (69, 5, dict(length=2)),
        ]:
            with self.subTest(count=count):
                image = self.histogram(count, 2, bias, 0, 71, copied=True, **options)
                self.assertEqual(image.count(HISTOGRAM), 4)
        for option in (dict(compare_local=True), dict(shared=True), dict(byte_mask=127)):
            image = self.histogram(5, 7, 147, 2, 19, copied=True, **option)
            self.assertNotIn(HISTOGRAM, image)

    def test_histogram_guards_and_alternate_entry(self):
        for factor, bias, shift, amount, options in [
            (0, 0, 63, -4095, dict(size=1, length=1)),
            (MASK, 65535, 40, -1, dict(size=6, entry=True)),
            (MASK-3, 5, 1, 257, dict(start=MASK-69)),
            (2, 5, 0, 71, dict(length=2)),  # write to 1, fault at 7
            (19, 3, 17, -255, dict(length=0)),
            (7, 147, 2, 19, dict(size=0)),
            (1, 1, 62, 9, dict(size=8, length=4)),  # all actual slots valid
        ]:
            with self.subTest(factor=factor, bias=bias, **options):
                image = self.histogram(69, factor, bias, shift, amount, **options)
                self.assertEqual(image.count(HISTOGRAM), 4)
        for changes in (dict(byte_mask=127), dict(shared=True)):
            image = self.histogram(5, 173, 95, 4, 101, **changes)
            self.assertNotIn(HISTOGRAM, image)

    def test_forward_result_pair_preserves_stack_flags_and_entries(self):
        for error in (0, 1, 1 << 42):
            for alternate, changed in ((False, False), (True, False), (False, True)):
                with self.subTest(error=error, alternate=alternate, changed=changed):
                    prefix = ["mov x20, sp", "mov x0, #711", "mov x1, #921", *load(2, error),
                              "mov x23, #331", "cmp x1, x0"]
                    push = "stp x0, x1, [sp, #-32]!"
                    if alternate:
                        prefix += [push, "b .inside"]
                    code = [*prefix, push, ".inside:", "mov x0, sp", "stp x0, x2, [sp, #16]",
                            "add x0, sp, #16", "mov x22, x0", "mov x0, x22", "ldr x0, [x0, #8]",
                            "cbnz x0, .failed", "mov x0, x22", "ldr x0, [x0]",
                            "ldp x0, x1, [x0]", "stp x0, x1, [sp, #-16]!", "mov x0, sp",
                            "mov x24, x0" if changed else "mov x23, x0"]
                    if error:
                        code += ["b vc_trap", ".failed:", "b.ls vc_trap", "cmp x0, x2", "b.ne vc_trap",
                                 "cmp x23, #331", "b.ne vc_trap"]
                    else:
                        code += ["b.ls vc_trap", "b .ok", ".failed:", "b vc_trap", ".ok:",
                                 "cmp x0, x24" if changed else "cmp x0, x23", "b.ne vc_trap",
                                 "mov x5, sp", "cmp x0, x5", "b.ne vc_trap", "ldr x5, [sp]",
                                 "cmp x5, #711", "b.ne vc_trap", "ldr x5, [sp, #8]", "cmp x5, x1",
                                 "b.ne vc_trap", "add sp, sp, #16"]
                    code += ["mov x5, sp", "ldr x6, [x22]", "cmp x5, x6", "b.ne vc_trap",
                             "ldr x6, [x22, #8]", "cmp x6, x2", "b.ne vc_trap",
                             "ldr x6, [sp]", "cmp x6, #711", "b.ne vc_trap",
                             "ldr x6, [sp, #8]", "cmp x6, x1", "b.ne vc_trap", "cmp x1, #921",
                             "b.ne vc_trap", "add sp, sp, #32", "mov x5, sp", "cmp x5, x20", "b.ne vc_trap"]
                    body = "\n".join(code)
                    self.assertIn(PAIR, self.execute(body))
                    if not alternate and not changed:
                        # Both changed sequences still return the same data but
                        # need the ordinary code. A bank local is legal too.
                        self.assertNotIn(PAIR, self.execute(body.replace(
                            "ldp x0, x1, [x0]", "ldr x0, [x0]")))
                        self.assertNotIn(PAIR, self.execute(body.replace(
                            "mov x0, x22", "nop\nmov x0, x22")))
                        self.assertIn(PAIR, self.execute(body.replace("x23", "x28")))

    def test_frame_transfers_with_five_temporary_registers(self):
        for slot in (0, 120, 128, 1272):
            image = self.execute(f'''
    sub sp, sp, #1280
    mov x29, sp
    mov x6, #0
    mov x7, #11
    mov x8, #2
    mov x9, #3
    mov x10, #4
    mov x2, #71
    mov x0, #7
    str x0, [x29, #{slot}]
.Lrepeat310:
    add x2, x2, #1
    ldr x1, [x29, #{slot}]
    add x0, x1, x8
    add x0, x0, x9
    add x0, x0, x10
    str x0, [x29, #{slot}]
    add x6, x6, #1
    cmp x6, x7
    b.lo .Lrepeat310
    b.ne vc_trap
    cmp x2, #82
    b.ne vc_trap
    cmp x1, #97
    b.ne vc_trap
    ldr x0, [x29, #{slot}]
    cmp x0, #106
    b.ne vc_trap
    mov x1, sp
    cmp x29, x1
    b.ne vc_trap
    add sp, sp, #1280
''')
            # The register loop holds a guest value in RBP. Both
            # transfers must fetch the saved frame base from native RSP.
            self.assertIn(bytes.fromhex("48 8b 04 24 48 8b"), image)
            self.assertIn(bytes.fromhex("48 8b 04 24 48 89"), image)

    def test_byte_update_wraps_and_preserves_neighbors(self):
        for start, amount, count in ((255, 1, 1), (0, -1, 1), (128, 128, 3),
                                     (0, 511, 5), (128, -4095, 6), (17, -256, 2)):
            for mask, prefix in ((255, ""), (127, ""), (255, "b .checked")):
                with self.subTest(start=start, amount=amount, count=count, mask=mask, prefix=prefix):
                    contents = 0x9000776600cc6633 | (start << 24)
                    final = start
                    for _ in range(count):
                        final = (final + amount) & mask
                    expected = (contents & ~(255 << 24)) | (final << 24)
                    op = "add" if amount > 0 else "sub"
                    code = ["sub sp, sp, #16", "add x19, sp, #8", "mov x0, #4", "str x0, [sp]",
                            *load(0, contents), "str x0, [sp, #8]", "mov x7, #0", f"mov x8, #{count}",
                            ".Lrepeat9:", "mov x0, x19", "mov x1, #3", "ldur x2, [x0, #-8]",
                            "cmp x1, x2", "b.hs .bad", prefix, ".checked:",
                            "add x0, x0, x1", "mov x1, x0", "ldrb w0, [x0]",
                            f"{op} x0, x0, #{abs(amount)}", f"and x0, x0, #{mask}", "strb w0, [x1]",
                            "add x7, x7, #1", "cmp x7, x8", "b.lo .Lrepeat9", "b .ok", ".bad:", "b vc_trap", ".ok:",
                            "b.ne vc_trap",
                            "b.lo vc_trap", f"cmp x0, #{final}", "b.ne vc_trap", "add x19, x19, #3",
                            "cmp x1, x19", "b.ne vc_trap", "cmp x2, #4", "b.ne vc_trap",
                            "ldr x0, [sp, #8]", *load(4, expected), "cmp x0, x4", "b.ne vc_trap",
                            "add sp, sp, #16"]
                    self.execute("\n".join(code))

    def test_checked_updates_and_external_entry(self):
        for count, mask, value, subtract in [(1, 0, MASK, True), (7, 3, 83, True),
                                             (27, 1, 0, False), (50, 3, MASK-7, True)]:
            for entry in ("", "mov x26, #0\n    b .body"):
                image = self.execute(probe(4, count, mask, value, subtract, entry=entry))
                self.assertIn(FOLD, image)
                self.assertIn(DIRECT, image)
                if subtract:
                    self.assertIn(REUSE, image)

    def test_failure_after_writes_preserves_sp_and_registers(self):
        for length in (0, 1, 3):
            image = self.execute(probe(length, 11, 3, 43))
            self.assertIn(FOLD, image)

    def test_spill_aliases_the_header_before_the_check(self):
        for length in (0, 1):
            # The push changes an out-of-range access into an in-range
            # one, or vice versa. A bounds exit must expose the pushed SP.
            code = f"""
    sub sp, sp, #32
    add x25, sp, #8
    mov x0, #{1-length}
    str x0, [sp]
    mov x0, #46
    str x0, [sp, #8]
    add sp, sp, #16
    mov x21, #{length}
    mov x26, #0
    mov x7, #0
    mov x8, #1
.Lrepeat43:
    mov x0, x21
    str x0, [sp, #-16]!
    mov x1, x26
    mov x0, x25
    ldur x2, [x0, #-8]
    cmp x1, x2
    b.hs .bad
    add x0, x0, x1, lsl #3
    ldr x0, [x0]
    mov x1, x0
    ldr x0, [sp], #16
    add x0, x0, x1
    add x7, x7, #1
    cmp x7, x8
    b.lo .Lrepeat43
    b.ne vc_trap
    cmp x0, #47
    b.ne vc_trap
    b .done
.bad:
    b.lo vc_trap
    b.ne vc_trap
    cmp x0, x25
    b.ne vc_trap
    mov x0, sp
    add x0, x0, #8
    cmp x0, x25
    b.ne vc_trap
    ldr x0, [sp], #16
    cbnz x0, vc_trap
.done:
    cmp x7, #{length}
    b.ne vc_trap
    mov x0, sp
    sub x0, x0, #8
    cmp x0, x25
    b.ne vc_trap
    ldur x0, [x25, #-8]
    cmp x0, x21
    b.ne vc_trap
    add sp, sp, #16
"""
            self.assertIn(FOLD, self.execute(code))

    def test_second_operand_needs_old_accumulator(self):
        image = self.execute(probe(4, 17, 3, 5, self_add=True))
        self.assertIn(DIRECT, image)
        self.assertNotIn(REUSE, image)

    def test_store_preserves_live_address(self):
        source = probe(4, 17, 3, 5)
        image = self.execute(source.replace("mov x0, x22", "mov x0, x1\n    mov x0, x22"))
        self.assertIn(REUSE, image)
        self.assertNotIn(DIRECT, image)

    def test_changed_index_must_check_again(self):
        image = self.execute(probe(4, 9, 3, 42, destination=26))
        self.assertIn(FOLD, image)
        self.assertNotIn(REUSE, image)


if __name__ == "__main__":
    unittest.main()
