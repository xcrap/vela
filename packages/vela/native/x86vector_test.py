"""Counted vector loops retain scalar calls, growth and failure paths."""
import platform
import unittest

import x86comparison_test
from x86row_test import load, MASK


FINISH = bytes.fromhex("48 8b 3b 4c 8b 43 10 b8 43 00 00 00")
APPEND = bytes.fromhex("f3 41 0f 7f 02 66 0f d4 c1 49 83 c2 10")
PRODUCT = bytes.fromhex("f3 41 0f 7f 5a 30 66 0f d4 c1 49 83 c2 40 4d 39 da 72")
RAMP = bytes.fromhex("f3 41 0f 7f 02 66 0f fc c1 49 89 ca 72")
PERIODIC = bytes.fromhex("f3 41 0f 7f 02 49 89 ca 72")
MASKED = bytes.fromhex("66 48 0f 7e c0 48 21 f8 4c 01 c0")
DRAIN = bytes.fromhex("f3 41 0f 6f 4a e0 66 0f d4 c1")


def expect(reg, value):
    return [*load(5, value & MASK), f"cmp x{reg}, x5", "b.ne vc_trap"]


def vector(capacity, values, *, byte=False):
    make = "bl vc_byte_vector" if byte else "bl vc_vector_capacity"
    code = ["stp x29, x30, [sp, #-16]!", f"mov x0, #{capacity}", make,
            "mov x21, x0", "ldr x7, [x21, #16]", f"mov x5, #{len(values)}", "str x5, [x21]"]
    for i, value in enumerate(values):
        store = f"strb w5, [x7, #{i}]" if byte else f"str x5, [x7, #{8 * i}]"
        code.extend([*load(5, value & MASK), store])
    code.extend(["mov x27, sp", "mov x28, #0", "mov x24, #77", "mov x12, #123"])
    return code


def check_vector(code, length, values, *, byte=False):
    code.extend(["mov x4, sp", "cmp x4, x27", "b.ne vc_trap", *expect(24, 77),
                 "ldp x4, x6, [x21]", *expect(4, length), *expect(6, len(values)),
                 "ldr x7, [x21, #16]"])
    for i, value in enumerate(values):
        read = f"ldrb w4, [x7, #{i}]" if byte else f"ldr x4, [x7, #{8 * i}]"
        code.extend([read, *expect(4, value)])
    code.append("ldp x29, x30, [sp], #16")
    return "\n".join(code)


def product(step, changed=False):
    return ["mov x0, x23", "mov x12, x0", "mov x0, x19", *load(1, step),
            "mul x0, x0, x1", "mov x1, x0", "mov x0, x12",
            "add x0, x0, x1" if changed else "eor x0, x0, x1"]


def append(start, count, capacity, initial=(), *, alternate=False, changed=False,
           step=None, seed=MASK-11, frame=False, mask=None, offset=0):
    byte = mask is not None
    code = vector(capacity, initial, byte=byte)
    stop = start + count
    code.extend([*load(19, start), *load(20, stop)])
    if frame:
        code.extend(["sub sp, sp, #48", "mov x29, sp", "str x21, [x29, #40]"])
    value = ["add x0, x19, #1" if changed else "mov x0, x19"]
    if step is not None:
        code.extend(load(23, seed))
        value = product(step, changed)
    if byte and seed is None:
        value = ["mov x0, x19", f"and x0, x0, #{mask}"]
    elif byte:
        code.extend(load(23, seed))
        value = [f"movz x0, #{offset}", "mov x12, x0", "mov x0, x23", "mov x1, x19",
                 "add x0, x0, x1", f"and x0, x0, #{mask}", "mov x1, x0", "mov x0, x12",
                 "add x0, x0, x1"]
    verify = []
    if step is not None and len(initial) + count <= capacity:
        # Without growth both x3 and x4 must survive the packed stores.
        for reg, sentinel in ((3, 0x87654321fedcba98), (4, 0x0123456789abcdef)):
            code.extend(load(reg, sentinel))
            verify.extend(expect(reg, sentinel))
    if alternate:
        alternate_value = 77 if byte else 777
        code.extend(["mov x0, x21", f"mov x1, #{alternate_value}", "b .inside"])
    code.extend([".Lrepeat531:", *value, "mov x1, x0",
                 "ldr x0, [x29, #40]" if frame else "mov x0, x21", ".inside:",
                 "bl vc_push_byte" if byte else "bl vc_push",
                 "add x19, x19, #1", "mov x1, x20", "cmp x19, x1", "b.lo .Lrepeat531",
                 "b.ne vc_trap", "b.lo vc_trap", "b.mi vc_trap", "b.vs vc_trap",
                 "cmp x0, x21", "b.ne vc_trap", *expect(1, stop), *expect(19, stop),
                 *expect(20, stop), *expect(2, len(initial) + count),
                 *verify, "ldr x6, [x21, #16]", "cmp x12, x6", "b.ne vc_trap",
                 # Return once through the link left by the last push.
                 "cbnz x28, .checked", "mov x28, #1", "sub x19, x19, #1", "ret", ".checked:"])
    if frame:
        code.extend(["ldr x4, [x29, #40]", "cmp x4, x21", "b.ne vc_trap", "add sp, sp, #48"])
    words = list(initial) + [n + changed for n in range(start, stop)]
    if step is not None:
        code.extend(expect(23, seed))
        words = list(initial) + [seed + n*step if changed else seed ^ (n*step)
                                 for n in range(start, stop)]
    if byte:
        if seed is not None:
            code.extend(expect(23, seed))
        words = list(initial) + [offset + (((seed or 0)+n) & mask) for n in range(start, stop)]
    if alternate:
        words[len(initial)] = alternate_value
    while capacity < len(words):
        capacity = 2 * capacity or 8
    return check_vector(code, len(words), words + [0] * (capacity - len(words)), byte=byte)


def drain(length, count, *, start=3, alternate=False, changed=False):
    words = [(MASK - i) if i % 2 else (1 << 63) + i for i in range(length)]
    code = vector(length + 1, words)
    # The spare slot above the active span must stay untouched.
    code.extend(["mov x5, #117", f"str x5, [x7, #{length * 8}]"])
    stop = start + count
    seed = MASK - 17
    code.extend([*load(22, start), *load(19, stop), *load(20, seed),
                 "mov x4, #91", "stur x4, [sp, #-8]"])
    if alternate:
        seed = 49
        code.extend([f"mov x0, #{seed}", "str x0, [sp, #-16]!", "mov x0, x21", "b .inside"])
    code.extend([".Lrepeat536:", "mov x0, x20", "str x0, [sp, #-16]!", "mov x0, x21",
                 ".inside:", "bl vc_pop", "mov x1, x0", "ldr x0, [sp], #16",
                 "sub x0, x0, x1" if changed else "add x0, x0, x1", "mov x20, x0",
                 "add x0, x22, #1", "mov x22, x0", "mov x1, x19", "cmp x0, x1",
                 "b.lo .Lrepeat536"])
    if count > length:
        return "\n".join(code + ["ldp x29, x30, [sp], #16"])
    total = sum(words[length-count:])
    before_last = total - words[length-count]
    code.extend(["b.ne vc_trap", "b.lo vc_trap", "b.mi vc_trap", "b.vs vc_trap",
                 *expect(0, stop), *expect(1, stop), *expect(19, stop), *expect(22, stop),
                 *expect(20, seed - total if changed else seed + total), *expect(12, 123),
                 "ldr x4, [x21, #16]", "cmp x2, x4", "b.ne vc_trap",
                 # Re-enter the pop continuation with zero and a saved accumulator.
                 "cbnz x28, .checked", "ldur x4, [sp, #-16]",
                 *expect(4, seed - before_last if changed else seed + before_last),
                 "ldur x4, [sp, #-8]", *expect(4, 91),
                 "mov x28, #1", "sub x22, x22, #1",
                 "str x20, [sp, #-16]!", "mov x0, #0", "ret", ".checked:"])
    return check_vector(code, length-count, words[:length-count] + [0] * count + [117])


@unittest.skipUnless(platform.machine() == "x86_64", "requires the x86-64 linker")
class VectorLoops(unittest.TestCase):
    execute = x86comparison_test.Comparisons.execute

    def check_loop(self, body, signature, *, eligible=True):
        self.assertNotIn(signature, self.execute(body))
        image = self.execute(".Lmanaged_pair_scans:\n" + body)
        self.assertEqual(signature in image, eligible)

    def test_row_exchange_order_and_registers(self):
        signature = bytes.fromhex("48 8b 3b f3 0f 7e 53 08 f3 0f 7e 1e")
        for shift in range(4):
            with self.subTest(shift=shift):
                # Include equal and partially overlapping argument pointers.
                initial = [MASK-3, 5, 6, 31, 1 << 60, 33]
                left, right = initial[:3], initial[shift:shift+3]
                code = vector(6, initial)
                code.extend(["mov x0, x7", f"add x1, x0, #{8*shift}", "cmp x0, x0",
                             "bl vc_swap_row", "cbnz x28, .returned", "b.ne vc_trap",
                             "b.lo vc_trap", "b.mi vc_trap", "b.vs vc_trap"])
                code.extend(["ldr x8, [x21, #16]", "cmp x0, x8", "b.ne vc_trap",
                             f"add x8, x8, #{8*shift}", "cmp x1, x8", "b.ne vc_trap"])
                # Use x10 as comparison scratch to preserve x5 as well.
                for reg, value in enumerate([*left[:2], *right[:2], left[2], right[2]], 2):
                    code.extend([*load(10, value), f"cmp x{reg}, x10", "b.ne vc_trap"])
                code.extend(["mov x28, #1", "ret", ".returned:"])
                initial[shift:shift+2] = left[:2]
                initial[:2] = right[:2]
                initial[shift+2] = left[2]
                initial[2] = right[2]
                body = check_vector(code, 6, initial)
                self.check_loop(body, signature)
                header = b"vc_swap_row:\n"
                image = self.execute(".Lmanaged_pair_scans:\n" + body,
                                     replace=(header, header + b"    mov x0, x0\n"))
                self.assertNotIn(signature, image)

    def test_checked_vector_addresses(self):
        for byte in (False, True):
            with self.subTest(byte=byte):
                helper = "vc_byte_slot" if byte else "vc_vector_slot"
                address = "48 8d 1c 33" if byte else "48 8d 1c f3"
                signature = bytes.fromhex("48 8b 5b 10 " + address + " 48 8d 05")
                code = vector(3, (31, 72, 94), byte=byte)
                read = "ldrb w4, [x0]" if byte else "ldr x4, [x0]"
                code.extend(["mov x0, x21", "mov x1, #1", "mov x2, #68", f"bl {helper}",
                             "cbnz x28, .checked", "b.hs vc_trap", "b.eq vc_trap",
                             "b.pl vc_trap", "b.vs vc_trap", *expect(9, 3), *expect(1, 1),
                             *expect(2, 68), read, *expect(4, 72),
                             "mov x28, #1", "ret", ".checked:"])
                body = check_vector(code, 3, (31, 72, 94), byte=byte)
                self.check_loop(body, signature)
                # Same spelling and semantics, different instruction sequence.
                header = (helper + ":\n").encode()
                image = self.execute(".Lmanaged_pair_scans:\n" + body,
                                     replace=(header, header + b"    mov x0, x0\n"))
                self.assertNotIn(signature, image)
                for values, index in (((), 0), ((42,), 1), ((42,), MASK)):
                    code = vector(1, values, byte=byte)
                    code.extend(["mov x0, x21", *load(1, index), f"bl {helper}"])
                    self.execute(".Lmanaged_pair_scans:\n" + "\n".join(code), status=70)

    def test_slot_after_growth_and_clear(self):
        for byte in (False, True):
            helper = "vc_byte_slot" if byte else "vc_vector_slot"
            push = "vc_push_byte" if byte else "vc_push"
            code = vector(1, (13,), byte=byte)
            # Force a backing allocation to change between successive probes.
            code.extend(["mov x0, x21", "mov x1, #0", f"bl {helper}",
                         "mov x0, x21", "mov x1, #42", f"bl {push}",
                         "mov x0, x21", "mov x1, #1", f"bl {helper}",
                         "strb w1, [x0]" if byte else "str x1, [x0]"])
            body = check_vector(code, 2, (13, 1), byte=byte)
            self.execute(".Lmanaged_pair_scans:\n" + body)
            code.extend(["str xzr, [x21]", "mov x0, x21", "mov x1, #0", f"bl {helper}"])
            self.execute(".Lmanaged_pair_scans:\n" + "\n".join(code), status=70)

    def test_slot_read_suffix_entries(self):
        for byte in (False, True):
            helper = "vc_byte_slot" if byte else "vc_vector_slot"
            read = "ldrb w0, [x0]" if byte else "ldr x0, [x0]"
            # Every suffix is independently reachable. A return through
            # X30 must re-enter the stack restore, not skip over the load.
            signature = bytes.fromhex("49 89 76 f0 48 8b 03 48 39 c6 0f 83")
            for target in ("", "call", "pop", "read"):
                with self.subTest(byte=byte, target=target):
                    code = vector(3, (31, 72, 94), byte=byte)
                    code.extend(["mov x0, x21", "mov x1, #1", "mov x2, #1"])
                    if target:
                        if target != "read":
                            code.extend(["str x1, [sp, #-16]!", "mov x1, #2"])
                        if target != "call": code.append("ldr x0, [x21, #16]")
                        code.append(f"b .{target}")
                    code.extend(["str x1, [sp, #-16]!", ".call:", f"bl {helper}",
                                 ".pop:", "ldr x1, [sp], #16", ".read:", read])
                    if not target:
                        code.extend(["cbnz x28, .again", "b.hs vc_trap", "b.eq vc_trap",
                                     "b.pl vc_trap", "b.vs vc_trap", *expect(9, 3),
                                     *expect(0, 72), *expect(1, 1),
                                     "ldur x4, [sp, #-16]", *expect(4, 1),
                                     "ldr x0, [x21, #16]", "mov x1, #2", "mov x28, #1",
                                     "str x1, [sp, #-16]!", "mov x1, #0", "ret",
                                     ".again:", *expect(0, 31), *expect(1, 2)])
                    else:
                        code.extend([*expect(0, 94 if target == "call" else 31), *expect(1, 1)])
                    body = check_vector(code, 3, (31, 72, 94), byte=byte)
                    self.check_loop(body, signature)
                    if not target:
                        changed = body.replace("str x1, [sp,", "str x2, [sp,", 1)
                        self.check_loop(changed, signature, eligible=False)

    def test_mutation_link_elision(self):
        for swap in (False, True):
            mark = bytes.fromhex("66 0f d6 73 10" if swap else "48 ff c7 48 89 3b")
            for extra in ([], ["mov x10, x30"], ["b .again", ".again:"],
                          ["add x10, x0, x30, lsl #1"]):
                with self.subTest(swap=swap, extra=extra):
                    code = vector(3, (31, 72))
                    code.extend(["mov x0, x21", "mov x1, x21" if swap else "mov x1, #94",
                                 "bl vc_swap_row" if swap else "bl vc_push", *extra,
                                 "add x10, x0, x0, lsl #1", "bl .target", "b .done",
                                 ".target:", "ret", ".done:"])
                    body = check_vector(code, 2 if swap else 3, (31, 72, 0 if swap else 94))
                    image = self.execute(".Lmanaged_pair_scans:\n" + body)
                    self.assertIn(mark, image)
                    self.assertEqual(mark + bytes.fromhex("48 8d 05") in image, bool(extra))

    def test_slot_link_elision(self):
        read = bytes.fromhex("48 8b 5b 10 48 8b 1c f3")
        save = bytes.fromhex("48 8d 05")
        for extra in ([], ["mov x8, x30"], ["b .next", ".next:"],
                      ["str x30, [sp, #-16]!", "ldr x8, [sp], #16"]):
            with self.subTest(extra=extra):
                code = vector(3, (31, 72, 94))
                code.extend(["mov x0, x21", "mov x1, #1", "str x1, [sp, #-16]!",
                             "bl vc_vector_slot", "ldr x1, [sp], #16", "ldr x0, [x0]",
                             "mov x2, x0", *extra, "bl .target", "b .done", ".target:",
                             *expect(2, 72), "ret", ".done:"])
                body = check_vector(code, 3, (31, 72, 94))
                image = self.execute(".Lmanaged_pair_scans:\n" + body)
                self.assertIn(read, image)
                self.assertEqual(read + save in image, bool(extra))

    def test_slot_label_alias_uses_validated_width(self):
        # Both exported labels can denote one custom helper. The checked
        # address calculation, not the spelling of the BL, determines width.
        runtime = b"".join((x86comparison_test.CORE / f"{name}.s").read_bytes()
                           for name in ("collections", "io", "values"))
        for byte in (False, True):
            labels = (b"vc_vector_slot:", b"vc_byte_slot:")
            keep, move = reversed(labels) if byte else labels
            alias = runtime.replace(move, b".unused_slot:").replace(keep, move + b"\n" + keep)
            for reg in (0, 4):
                with self.subTest(byte=byte, reg=reg):
                    code = vector(3, (31, 72, 94), byte=byte)
                    read = f"ldrb w{reg}, [x0]" if byte else f"ldr x{reg}, [x0]"
                    code.extend(["mov x0, x21", "mov x1, #1", "str x1, [sp, #-16]!",
                                 "bl vc_byte_slot", "ldr x1, [sp], #16", read, *expect(reg, 72)])
                    body = check_vector(code, 3, (31, 72, 94), byte=byte)
                    self.execute(".Lmanaged_pair_scans:\n" + body, replace=(runtime, alias))

    def test_slot_spill_can_alias_header(self):
        # The saved index overwrites the length before the call. A stale
        # length would incorrectly make this slot appear to be in range.
        # There is no stack below the header for the message, so stop first.
        stop = (b".Kbad_slot:", b".Kbad_slot:\n    b vc_trap\n")
        for helper in ("vc_vector_slot", "vc_byte_slot"):
            code = vector(1, (7,), byte=helper == "vc_byte_slot")
            code.extend(["mov x0, x21", "add x8, x21, #16", "mov sp, x8",
                         "mov x1, #0", "str x1, [sp, #-16]!", f"bl {helper}",
                         "ldr x1, [sp], #16", "mov sp, x27", "ldp x29, x30, [sp], #16"])
            self.execute(".Lmanaged_pair_scans:\n" + "\n".join(code), status=70, replace=stop)

    def test_slot_state_across_exchange(self):
        # The next checked address replaces the length and flags. Either
        # can still be observed between the swap and that second call.
        for extra in ([], ["mov x10, x9"], ["b.hs vc_trap"], ["mov x1, x9"]):
            with self.subTest(extra=extra):
                code = vector(1, (0,))
                code.extend(["mov x0, #1", "bl vc_vector_capacity", "mov x22, x0",
                             "ldr x10, [x21, #16]", "str x22, [x10]",
                             "mov x0, #3", "bl vc_vector_capacity", "mov x23, x0",
                             "mov x0, x21", "mov x1, #0", "str x1, [sp, #-16]!",
                             "bl vc_vector_slot", "ldr x1, [sp], #16", "ldr x0, [x0]",
                             "mov x1, x0", "mov x0, x23", "bl vc_swap_row", *extra,
                             "movz x1, #0", "mov x0, x21", "str x1, [sp, #-16]!",
                             "bl vc_vector_slot", "ldr x1, [sp], #16", "ldr x0, [x0]",
                             "b.hs vc_trap", *expect(9, 1), "cmp x0, x22", "b.ne vc_trap",
                             "ldr x4, [x0, #8]", *expect(4, 3), "ldr x4, [x23, #8]",
                             *expect(4, 1)])
                if extra == ["mov x10, x9"]:
                    code.extend(expect(10, 1))
                code.extend(["ldp x29, x30, [sp], #16"])
                image = self.execute(".Lmanaged_pair_scans:\n" + "\n".join(code))
                pos = image.index(bytes.fromhex("48 8b 5b 10 48 8b 34 f3"))
                self.assertEqual(bytes.fromhex("f5 9c 41 8f 87 00 02 00 00") in image[pos-20:pos],
                                 bool(extra))

    def test_read_then_push_shared_header_load(self):
        for byte in (False, True):
            with self.subTest(byte=byte):
                code = vector(1, (42,), byte=byte)
                code.extend(["mov x0, x21", "mov x1, #0", "str x1, [sp, #-16]!",
                             "bl vc_byte_slot" if byte else "bl vc_vector_slot",
                             "ldr x1, [sp], #16", "ldrb w0, [x0]" if byte else "ldr x0, [x0]",
                             "mov x1, x0", "mov x0, x21", "bl vc_push_byte" if byte else "bl vc_push"])
                body = check_vector(code, 2, (42, 42), byte=byte)
                self.execute(".Lmanaged_pair_scans:\n" + body)

    def test_direct_slot_argument(self):
        for byte in (False, True):
            for frame in (False, True):
                with self.subTest(byte=byte, frame=frame):
                    code = vector(3, (31, 72, 94), byte=byte)
                    if frame:
                        code.extend(["sub sp, sp, #16", "mov x29, sp", "str x24, [x29]"])
                    code.extend(["mov x0, x21", "mov x1, #2", "str x1, [sp, #-16]!",
                                 "bl vc_byte_slot" if byte else "bl vc_vector_slot",
                                 "ldr x1, [sp], #16", "ldrb w0, [x0]" if byte else "ldr x0, [x0]",
                                 "mov x1, x0", "ldr x0, [x29]" if frame else "mov x0, x24",
                                 "b.hs vc_trap", *expect(0, 77), *expect(1, 94), *expect(9, 3)])
                    if frame:
                        code.append("add sp, sp, #16")
                    body = check_vector(code, 3, (31, 72, 94), byte=byte)
                    mark = "0f b6 34 33" if byte else "48 8b 34 f3"
                    self.check_loop(body, bytes.fromhex("48 8b 5b 10 " + mark))

    def test_direct_push_operands(self):
        for ops, expected, mark in (([], MASK, "4c 89 ce"),
                                    (["add x0, x0, #3"], 2, "49 8d 71 03"),
                                    (["sub x0, x0, #5"], MASK-5, "49 8d 71 fb"),
                                    (["mov x1, x23", "eor x0, x0, x1"], 79, "48 31 c6")):
            for capacity in (1, 2):
                with self.subTest(ops=ops, capacity=capacity):
                    code = vector(capacity, (41,))
                    code.extend([*load(19, MASK), *load(23, MASK ^ 79), "mov x0, x19", *ops,
                                 "mov x1, x0", "mov x0, x21", "bl vc_push",
                                 *expect(1, expected), *expect(2, 2), *expect(19, MASK)])
                    body = check_vector(code, 2, (41, expected))
                    self.check_loop(body, bytes.fromhex(mark + " 4c 89 eb 48 8b 3b"))

    def test_pair_push(self):
        marker = bytes.fromhex("48 8b 3b 48 83 c7 01 0f 82")
        for cap in (1, 2, 3, 5):
            for jump in (False, True):
                with self.subTest(cap=cap, alternate=jump):
                    code = vector(cap, (18,))
                    values = (18, 12) if jump else (18, 22, 12)
                    code.extend(["mov x19, #21", "mov x22, #25"])
                    if jump:
                        code.append("b .second")
                    code.extend(["mov x0, x19", "add x0, x0, #1", "mov x1, x0", "mov x0, x21",
                                 "bl vc_push", ".second:", "mov x0, x19", "mov x1, x22",
                                 "eor x0, x0, x1", "mov x1, x0", "mov x0, x21", "bl vc_push"])
                    if cap >= len(values):
                        code.extend(["b.pl vc_trap", "b.eq vc_trap", "b.hs vc_trap", "b.vs vc_trap",
                                     *expect(1, 12), *expect(2, len(values)),
                                     "ldr x4, [x21, #16]", "cmp x4, x12", "b.ne vc_trap"])
                    code.extend(["ldr x6, [x21, #8]", "ldr x7, [x21, #16]"])
                    # After growth unused words are zero-initialized.
                    newcap = cap
                    while newcap < len(values):
                        newcap *= 2
                    body = check_vector(code, len(values), values + (0,) * (newcap-len(values)))
                    self.check_loop(body, marker)

    def test_pair_push_alias(self):
        # The first store changes the data pointer, so the second one
        # must use the real payload instead of overwriting header padding.
        code = vector(3, ())
        code.extend(["mov x19, x7", "add x7, x21, #16", "str x7, [x21, #16]",
                     "mov x22, #23", "mov x0, x19", "mov x1, x0",
                     "mov x0, x21", "bl vc_push", "mov x0, x22", "mov x1, x0",
                     "mov x0, x21", "bl vc_push", "ldr x4, [x19, #8]", *expect(4, 23),
                     "ldr x4, [x21, #24]", *expect(4, 0), "ldp x29, x30, [sp], #16"])
        self.check_loop("\n".join(code), bytes.fromhex("48 8b 3b 48 83 c7 01 0f 82"))

    def test_cold_growth(self):
        guard = bytes.fromhex("48 8b 3b 48 3b 7b 08 0f 83")
        for byte in (False, True):
            for frame in (False, True):
                for alternate in (False, True):
                    with self.subTest(byte=byte, frame=frame, alternate=alternate):
                        body = append(0, 9, 2, (31,), mask=7 if byte else None,
                                      frame=frame, alternate=alternate)
                        self.check_loop(body, guard)
        for value in (256, MASK):
            code = vector(7, (), byte=True)
            code.extend([*load(1, value), "mov x0, x21", "bl vc_push_byte"])
            self.execute(".Lmanaged_pair_scans:\n" + "\n".join(code), status=70)

    def test_append_capacity_and_growth(self):
        for start, count, capacity, initial in ((2, 1, 1, ()), (4, 17, 0, ()),
                                                 (0, 40, 4, (5, 6, 9)), (7, 9, 12, (3,)),
                                                 (MASK - 11, 11, 11, ())):
            with self.subTest(start=start, count=count, capacity=capacity):
                self.check_loop(append(start, count, capacity, initial), APPEND)

    def test_complete_even_batch(self):
        # The continuation uses NZCV, the last push registers and x30.
        # Start near wrap, both within capacity and with one growth.
        for n in (2, 4, 8, 18, 32):
            for capacity in (n+1, n):
                with self.subTest(count=n, capacity=capacity):
                    self.check_loop(append(MASK-n, n, capacity, (17,), frame=True), FINISH)

    def test_odd_word_batches(self):
        for step in (None, 0, 0x8000000000000003):
            peel = "49 89 02 48 ff c0" if step is None else "48 89 c1 48 31 f9"
            signature = bytes.fromhex("f6 c2 01 74 " + ("0a " if step is None else "10 ") + peel)
            for count in (3, 5, 7, 9, 11, 33):
                for capacity in (count+2, count):
                    with self.subTest(step=step, count=count, capacity=capacity):
                        body = append(MASK-count, count, capacity, (17, 91), step=step, frame=True)
                        self.check_loop(body, signature)

    def test_product_append(self):
        for start, count, capacity, step in ((4, 1, 0, 0), (0, 19, 3, 73),
                                              (11, 13, 16, 0xabcd1234),
                                              (MASK-18, 18, 22, MASK-2),
                                              (13, 9, 8, 1 << 63)):
            for frame in (True, False):
                with self.subTest(start=start, step=step, frame=frame):
                    self.check_loop(append(start, count, capacity, step=step, frame=frame), PRODUCT)
        self.check_loop(append(7, 23, 16, (3, 4), step=33, frame=True, alternate=True), PRODUCT)
        self.check_loop(append(3, 9, 12, step=5, changed=True), PRODUCT, eligible=False)

    def test_product_pair_boundary(self):
        for count in (*range(7, 24), 62, 63, 64, 65):
            for step in (0, 1 << 63, 0xfedcba9876543211):
                with self.subTest(count=count, step=step):
                    body = append(MASK-count, count, count+3, (31,), step=step,
                                  seed=0x5a5a55aa1234abcd, frame=True)
                    self.check_loop(body, PRODUCT)

    def test_partial_product_group(self):
        # The first full group may overlap its successor. Preserve every
        # prefix word and both unused slots even when the seed wraps.
        advance = bytes.fromhex("4d 8d 14 fa 48 83 ef 08 49 0f af f8")
        for count in range(8, 24):
            for capacity in (count + 1, count + 4):
                with self.subTest(count=count, capacity=capacity):
                    code = append(MASK-count, count, capacity, (17, 91),
                                  step=0x8000000000000001, seed=MASK, frame=True)
                    self.check_loop(code, advance)

    def test_odd_byte_tails(self):
        final_byte = bytes.fromhex("f6 c2 01 74 03 41 88 02")
        for mask in (7, 60, 255):
            for count in (1, 3, 5, 7, 9, 15, 17, 33):
                with self.subTest(mask=mask, count=count):
                    body = append(MASK-count, count, count+1, (77,), mask=mask,
                                  offset=255-mask, frame=True)
                    self.check_loop(body, final_byte)

    def test_masked_byte_append(self):
        # All partial tails, full blocks, a carry at byte 255, nonzero
        # initial lengths, and the largest permitted output byte.
        for n in range(1, 21):
            with self.subTest(count=n):
                self.check_loop(append(4, n, 26, (33, 2, 1), mask=255, seed=MASK-9), RAMP)
        self.check_loop(append(0, 37, 0, mask=7, offset=248), PERIODIC)
        self.check_loop(append(MASK-25, 25, 24, mask=60, offset=19, frame=True), MASKED)
        self.check_loop(append(3, 18, 30, mask=127, offset=121, alternate=True), MASKED)

    def test_periodic_last_window(self):
        for count in (1, 8, 15, 16, 17, 31, 32, 33, 47, 48, 49, 64, 65, 127):
            with self.subTest(count=count):
                body = append(MASK-count, count, count+3, (31, 44),
                              seed=MASK-16, mask=15, offset=239)
                image = self.execute(".Lmanaged_pair_scans:\n" + body)
                self.assertIn(bytes.fromhex("f3 41 0f 7f 0b eb"), image)
                self.assertIn(bytes(range(239, 255)) * 2, image)

    def test_periodic_bytes(self):
        # Every encodable low mask and every remainder after a 16-byte
        # block. Force odd starting addresses and a carry into bit 8.
        for mask in (1, 2, 3, 4, 6, 7, 8, 12, 14, 15):
            for tail in range(16):
                with self.subTest(mask=mask, tail=tail):
                    body = append(253, 17+tail, 36, (1, 2, 3), mask=mask,
                                  offset=255-mask, seed=MASK-3, frame=True)
                    image = self.execute(".Lmanaged_pair_scans:\n" + body)
                    self.assertIn(PERIODIC, image)
        self.check_loop(append(3, 68, 0, mask=14, seed=None), PERIODIC)
        self.check_loop(append(MASK-39, 39, 40, mask=8, offset=5), PERIODIC)
        self.check_loop(append(3, 65, 80, mask=16, offset=21), PERIODIC, eligible=False)
        # Disjoint bits require a register operand on AArch64. Such an
        # AND is outside the immediate-mask proof and must stay scalar.
        for mask in (5, 9, 10, 11, 13):
            body = append(251, 33, 40, mask=mask, offset=255-mask)
            body = body.replace(f"and x0, x0, #{mask}", f"mov x6, #{mask}\nand x0, x0, x6")
            self.check_loop(body, PERIODIC, eligible=False)

    def test_byte_index_append(self):
        for count in range(1, 36):
            with self.subTest(count=count):
                body = append(253, count, 42, (14, 21, 33), seed=None, mask=255)
                self.check_loop(body, RAMP)
        self.check_loop(append(1, 279, 0, seed=None, mask=255), RAMP)
        self.check_loop(append(MASK-31, 31, 31, seed=None, mask=255, frame=True), RAMP)
        self.check_loop(append(3, 19, 20, seed=None, mask=60, alternate=True), MASKED)
        self.check_loop(append(0, 7, 9, seed=None, mask=511), MASKED, eligible=False)
        body = append(251, 10, 12, seed=None, mask=511)
        image = self.execute(".Lmanaged_pair_scans:\n" + body, status=70)
        self.assertNotIn(MASKED, image)
        self.assertNotIn(RAMP, image)

    def test_masked_byte_validation(self):
        # Even if the particular range fits, the full expression is
        # unproven. A later invalid byte still traps at the scalar push.
        self.check_loop(append(0, 9, 12, mask=15, offset=241, seed=0), PERIODIC, eligible=False)
        self.check_loop(append(0, 9, 12, mask=511, seed=0), MASKED, eligible=False)
        body = append(0, 18, 20, mask=15, offset=241, seed=0)
        image = self.execute(".Lmanaged_pair_scans:\n" + body, status=70)
        self.assertNotIn(MASKED, image)
        self.assertNotIn(PERIODIC, image)

    def test_frame_slot_alias(self):
        # The first append overwrites the frame slot holding its own
        # vector address. Subsequent trips must reload the second vector.
        code = vector(8, ())
        code.extend(["mov x0, #8", "bl vc_vector_capacity", "mov x23, x0",
                     "ldr x29, [x21, #16]", "str x21, [x29]", "mov x19, #0", "mov x20, #5",
                     ".Lrepeat712:", *product(1), "mov x1, x0", "ldr x0, [x29]", "bl vc_push",
                     "add x19, x19, #1", "mov x1, x20", "cmp x19, x1", "b.lo .Lrepeat712",
                     "ldr x4, [x21]", *expect(4, 1), "ldr x4, [x23]", *expect(4, 4),
                     "ldr x4, [x29]", "cmp x4, x23", "b.ne vc_trap", "ldp x29, x30, [sp], #16"])
        self.check_loop("\n".join(code), PRODUCT)

    def test_drain_wrap_and_clear(self):
        for length, count in ((1, 1), (12, 11), (20, 20), (35, 29)):
            with self.subTest(length=length, count=count):
                self.check_loop(drain(length, count, start=MASK-count), DRAIN)

    def test_underflow(self):
        for length in (0, 12):
            self.execute(".Lmanaged_pair_scans:\n" + drain(length, length + 1), status=70)

    def test_overlapping_registers_reject_batching(self):
        for body, signature in ((append(4, 10, 10), APPEND), (drain(12, 9), DRAIN)):
            # An aliased bound invalidates the range proof. Keep these
            # syntactically valid loops unreachable so only the shape is tested.
            loop = body[body.index(".Lrepeat"):body.index("b.ne vc_trap")]
            loop = loop.replace("x20", "x19")
            image = self.execute(".Lmanaged_pair_scans:\n    b .exit\n" + loop + ".exit:")
            self.assertNotIn(signature, image)

    def test_modified_helper_bodies(self):
        for body, signature, header in ((append(4, 10, 10), APPEND, b"vc_push:\n"),
                                        (append(2, 8, 10, step=3), PRODUCT, b"vc_push:\n"),
                                        (append(1, 8, 8, mask=7), PERIODIC, b"vc_push_byte:\n"),
                                        (drain(12, 9), DRAIN, b"vc_pop:\n")):
            # Even an equivalent replacement changes the proven runtime body.
            image = self.execute(".Lmanaged_pair_scans:\n" + body,
                                 replace=(header, header + b"    mov x0, x0\n"))
            self.assertNotIn(signature, image)

    def test_interior_entries_and_changed_operations(self):
        self.check_loop(append(2, 15, 16, alternate=True), APPEND)
        self.check_loop(drain(20, 17, alternate=True), DRAIN)
        self.check_loop(append(2, 15, 16, changed=True), APPEND, eligible=False)
        self.check_loop(drain(20, 17, changed=True), DRAIN, eligible=False)


if __name__ == "__main__":
    unittest.main()
