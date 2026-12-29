use super::*;

impl Asm<'_> {
    pub(super) fn scaled_add(&mut self, ops: &[Inst], refs: &[usize]) -> bool {
        let Some(ScaledAdd { x, addend, dst, bits, low, width, .. }) = ScaledAdd::from_pair(ops, refs)
        else {
            return false;
        };
        let [Home::Fpu(x), Home::Fpu(y), Home::Fpu(out)] =
            [x, addend, dst].map(|r| self.frame.homes[r])
        else {
            return false;
        };

        line!(self, "    fmov x16, d{x}");
        line!(self, "    ubfx x16, x16, #52, #11");
        line!(self, "    sub x16, x16, #{low}");
        line!(self, "    cmp x16, #{width}");
        line!(self, "    b.hs 1f");
        self.literal(1, bits);
        line!(self, "    fmov d1, x1");
        line!(self, "    fmadd d{out}, d{x}, d1, d{y}");
        line!(self, "    b 2f\n1:");
        self.emit(&ops[0], false);
        self.emit(&ops[1], false);
        line!(self, "2:");
        true
    }
}
