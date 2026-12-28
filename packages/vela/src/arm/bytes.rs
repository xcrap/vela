use super::*;

impl Asm<'_> {
    pub(super) fn count_bytes(
        &mut self,
        r: R,
        base: Val,
        len: Val,
        mask: u8,
        target: u8,
        equal: bool,
    ) {
        // x0 advances through exactly len bytes. Only load a whole vector
        // when there are at least 16 bytes remaining, even on unaligned data.
        self.mov(0, base);
        self.mov(1, len);
        self.mov(2, Reg(r));
        line!(self, "    cmp x1, #16");
        line!(self, "    b.lo 2f");
        if mask != u8::MAX {
            line!(self, "    movi v0.16b, #{mask}");
        }
        line!(self, "    movi v1.16b, #{target}");
        self.count_blocks(mask, equal);
        line!(self, "    cmp x1, #16");
        line!(self, "    b.lo 2f");
        line!(self, "1:  ldr q2, [x0], #16");
        if mask != u8::MAX {
            line!(self, "    and v2.16b, v2.16b, v0.16b");
        }
        line!(self, "    cmeq v2.16b, v2.16b, v1.16b");
        if !equal {
            line!(self, "    not v2.16b, v2.16b");
        }
        // After wide blocks, handle at most three single vectors.
        line!(self, "    ushr v2.16b, v2.16b, #7");
        line!(self, "    addv b2, v2.16b");
        line!(self, "    umov w3, v2.b[0]");
        line!(self, "    add x2, x2, x3");
        line!(self, "    sub x1, x1, #16");
        line!(self, "    cmp x1, #16");
        line!(self, "    b.hs 1b");
        line!(self, "2:  cbz x1, 4f");
        if mask != u8::MAX {
            line!(self, "    mov w4, #{mask}");
        }
        line!(self, "3:  ldrb w3, [x0], #1");
        if mask != u8::MAX {
            line!(self, "    and w3, w3, w4");
        }
        line!(self, "    cmp w3, #{target}");
        line!(self, "    cinc x2, x2, {}", if equal { "eq" } else { "ne" });
        line!(self, "    subs x1, x1, #1");
        line!(self, "    b.ne 3b");
        line!(self, "4:");
        self.write(r, 2);
    }

    // Four counters let the CPU work on independent vectors. Subtracting
    // a true comparison (0xff) adds one modulo 256, so reduce after at most
    // 255 blocks. Only v0..v7 are scratch registers in generated functions.
    fn count_blocks(&mut self, mask: u8, equal: bool) {
        line!(self, "    mov x4, #255");
        line!(self, "5:  lsr x3, x1, #6");
        line!(self, "    cbz x3, 7f");
        line!(self, "    cmp x3, x4");
        line!(self, "    csel x3, x3, x4, lo");
        line!(self, "    sub x1, x1, x3, lsl #6");
        if !equal {
            // Count non-matches as block length minus matches.
            line!(self, "    add x2, x2, x3, lsl #6");
        }
        for i in 4..8 {
            line!(self, "    movi v{i}.16b, #0");
        }
        line!(self, "6:");
        for start in [4, 6] {
            line!(self, "    ldp q2, q3, [x0], #32");
            for lane in 2..4 {
                let i = start + lane - 2;
                if mask != u8::MAX {
                    line!(self, "    and v{lane}.16b, v{lane}.16b, v0.16b");
                }
                line!(self, "    cmeq v{lane}.16b, v{lane}.16b, v1.16b");
                line!(self, "    sub v{i}.16b, v{i}.16b, v{lane}.16b");
            }
        }
        line!(self, "    subs x3, x3, #1");
        line!(self, "    b.ne 6b");
        line!(self, "    uaddlp v4.8h, v4.16b");
        line!(self, "    uaddlp v5.8h, v5.16b");
        line!(self, "    uadalp v4.8h, v6.16b");
        line!(self, "    uadalp v5.8h, v7.16b");
        line!(self, "    add v4.8h, v4.8h, v5.8h");
        line!(self, "    addv h4, v4.8h");
        line!(self, "    umov w3, v4.h[0]");
        line!(self, "    {} x2, x2, x3", if equal { "add" } else { "sub" });
        line!(self, "    b 5b");
        line!(self, "7:");
    }
}
