use super::*;

impl Asm<'_> {
    // Arithmetic right shift rounds down. Signed division rounds toward zero.
    // The correction is one exactly when both the sign bit and at least one
    // of the discarded bits are set. Fold that correction into the sum via
    // carry, and keep the quotient available to subsequent instructions.
    pub(super) fn add_quotient(&mut self, ops: &[Inst]) -> bool {
        let [Bin(q, SDiv, Reg(input), Imm(k)), Bin(sum, Add, lhs, rhs), ..] = *ops else {
            return false;
        };
        let other = match (lhs, rhs) {
            (Reg(x), Reg(y)) | (Reg(y), Reg(x)) if x == q && y != q => y,
            _ => return false,
        };
        if !k.is_power_of_two() || k < 2 || k > i64::MAX as u64 {
            return false;
        }
        let [Home::Cpu(x), Home::Cpu(y), Home::Cpu(quot), Home::Cpu(dst)] =
            [input, other, q, sum].map(|r| self.frame.homes[r])
        else {
            return false;
        };
        if dst == quot || quot == y {
            return false;
        }
        let sign = 1u64 << 63;
        let mask = sign | (k - 1);
        let shift = k.trailing_zeros();
        line!(self, "    and x2, x{x}, #{mask}");
        line!(self, "    mov x3, #{}", sign | 1);
        line!(self, "    cmp x2, x3");
        line!(self, "    asr x{quot}, x{x}, #{shift}");
        line!(self, "    add x{dst}, x{y}, x{quot}");
        line!(self, "    adc x{dst}, x{dst}, xzr");
        line!(self, "    adc x{quot}, x{quot}, xzr");
        true
    }
}
