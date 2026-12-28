use super::*;

impl Asm<'_> {
    pub(super) fn arguments(&mut self, args: &[Val]) {
        for (i, &v) in args.iter().enumerate() {
            if i < ARG_REGS {
                self.mov(i as u8, v);
            } else {
                // x16 is reserved for spills, never an argument or home.
                let src = self.read(v, 16);
                line!(self, "    str x{src}, [sp, #{}]", (i - ARG_REGS) * 8);
            }
        }
    }

    pub(super) fn incoming(&mut self, r: R, i: usize) {
        if i < ARG_REGS {
            self.write(r, i as u8);
            return;
        }
        // A non-leaf sets x29 before saving registers. A leaf has no
        // frame record, so walk back over spills, locals and saved pairs.
        let (base, saved) = if self.frame.calls {
            ("x29", 16)
        } else {
            ("sp", self.frame.bytes + self.frame.saved.len().div_ceil(2) * 16)
        };
        let offset = saved + (i - ARG_REGS) * 8;
        let dst = self.dst(r);
        if offset <= 32760 {
            line!(self, "    ldr x{dst}, [{base}, #{offset}]");
        } else {
            self.literal(17, offset as u64);
            line!(self, "    ldr x{dst}, [{base}, x17]");
        }
        self.write(r, dst);
    }
}
