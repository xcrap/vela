use super::*;

impl Asm<'_> {
    // Scale by a positive binary power and add. Changing the exponent of
    // a normal value is exact if the result is still normal. In that case
    // the only rounding is the final add, just as in the unfused expression.
    pub(super) fn scaled_add(&mut self, ops: &[Inst], refs: &[usize]) -> bool {
        let [FloatBin(tmp, Mul, a, b), FloatBin(dst, Add, c, d), ..] = *ops else {
            return false;
        };
        let (x, bits) = match (a, b) {
            (Reg(x), Imm(bits)) | (Imm(bits), Reg(x)) => (x, bits),
            _ => return false,
        };
        let addend = match (c, d) {
            (Reg(t), Reg(r)) | (Reg(r), Reg(t)) if t == tmp => r,
            _ => return false,
        };
        let exponent = bits >> 52;
        if refs[tmp] != 2 || !(1..2047).contains(&exponent) || bits != exponent << 52 {
            return false;
        }
        let [Home::Fpu(x), Home::Fpu(y), Home::Fpu(out)] =
            [x, addend, dst].map(|r| self.frame.homes[r])
        else {
            return false;
        };

        // Intersect [1,2046] with the same range shifted by the scale.
        // An unsigned comparison also catches exponents below the lower
        // bound. Keep both original operations on overflow, underflow,
        // zero, infinity or NaN, including original NaN operand order.
        let low = 1 + 1023u64.saturating_sub(exponent);
        let width = 2046 - exponent.abs_diff(1023);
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
