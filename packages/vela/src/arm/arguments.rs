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
        let (base, offset) = self.frame.stack_word(i - ARG_REGS);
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
