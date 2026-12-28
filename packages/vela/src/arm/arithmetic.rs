use super::*;

impl Asm<'_> {
    pub(super) fn alu(&mut self, r: R, op: Op, mut a: Val, mut b: Val) {
        let dst = self.dst(r);
        if op.comparison() {
            let cc = self.compare(op, a, b);
            line!(self, "    cset x{dst}, {cc}");
            self.write(r, dst);
            return;
        }
        if matches!(a, Imm(_)) && matches!(op, Add | Mul | And | Or | Xor) {
            std::mem::swap(&mut a, &mut b)
        }
        if op == Sub && a == Imm(0) {
            let y = self.read(b, 1);
            line!(self, "    neg x{dst}, x{y}");
            self.write(r, dst);
            return;
        }
        let x = self.read(a, 0);
        let mnemonic = match op {
            Add => "add",
            Sub => "sub",
            Mul => "mul",
            Div => "udiv",
            SDiv => "sdiv",
            Shl => "lsl",
            Shr => "lsr",
            AShr => "asr",
            And => "and",
            Or => "orr",
            Xor => "eor",
            Rem | SRem => "msub",
            _ => unreachable!(),
        };
        match (op, b) {
            (Add | Sub, Imm(k @ 0..=4095)) => line!(self, "    {mnemonic} x{dst}, x{x}, #{k}"),
            (Shl | Shr | AShr, Imm(k)) => line!(self, "    {mnemonic} x{dst}, x{x}, #{}", k & 63),
            (Add | Sub, Imm(k)) if k < (1 << 24) && k & 4095 == 0 => {
                line!(self, "    {mnemonic} x{dst}, x{x}, #{}, lsl #12", k >> 12)
            }
            (Rem, Imm(1)) => line!(self, "    mov x{dst}, #0"),
            (Rem, Imm(k)) if k.is_power_of_two() => line!(self, "    and x{dst}, x{x}, #{}", k - 1),
            (Div, Imm(k)) if k.is_power_of_two() => {
                line!(self, "    lsr x{dst}, x{x}, #{}", k.trailing_zeros())
            }
            (Mul, Imm(k)) if k.is_power_of_two() => {
                line!(self, "    lsl x{dst}, x{x}, #{}", k.trailing_zeros())
            }
            (Mul, Imm(k)) if k >= 3 && (k - 1).is_power_of_two() => line!(
                self,
                "    add x{dst}, x{x}, x{x}, lsl #{}",
                (k - 1).trailing_zeros()
            ),
            (Xor, Imm(u64::MAX)) => line!(self, "    mvn x{dst}, x{x}"),
            (And | Or | Xor, Imm(k))
                if k != 0 && (k.wrapping_add(1).is_power_of_two() || k.is_power_of_two()) =>
            {
                line!(self, "    {mnemonic} x{dst}, x{x}, #{k}")
            }
            (SDiv | SRem, Imm(k)) if k.is_power_of_two() && k > 1 && k <= i64::MAX as u64 => {
                // Bias negative dividends by k-1 before the arithmetic
                // shift. This rounds toward zero, even for i64::MIN.
                let shift = k.trailing_zeros();
                if k <= 4096 {
                    // Independent compare and addition shorten the dependency
                    // chain when the bias fits an immediate.
                    line!(self, "    cmp x{x}, #0");
                    line!(self, "    add x2, x{x}, #{}", k - 1);
                    line!(self, "    csel x2, x{x}, x2, ge");
                } else {
                    line!(self, "    asr x2, x{x}, #63");
                    line!(self, "    add x2, x{x}, x2, lsr #{}", 64 - shift);
                }
                if op == SDiv {
                    line!(self, "    asr x{dst}, x2, #{shift}");
                } else {
                    line!(self, "    asr x2, x2, #{shift}");
                    line!(self, "    sub x{dst}, x{x}, x2, lsl #{shift}");
                }
            }
            (SRem, _) => {
                let y = self.read(b, 1);
                line!(self, "    sdiv x2, x{x}, x{y}");
                line!(self, "    msub x{dst}, x2, x{y}, x{x}");
            }
            (Rem, _) => {
                // The reciprocal depends only on the divisor. A CPU can prepare
                // it while waiting for the dividend from an earlier iteration.
                // floor((2^64-1)/y) * x / 2^64 underestimates x/y by < 1.
                // Thus the provisional remainder needs at most one subtraction.
                let y = self.read(b, 1);
                if let Imm(k) = b {
                    self.literal(3, u64::MAX / k);
                } else {
                    line!(self, "    movn x2, #0");
                    line!(self, "    udiv x3, x2, x{y}");
                }
                line!(self, "    umulh x4, x{x}, x3");
                line!(self, "    msub x5, x4, x{y}, x{x}");
                line!(self, "    subs x6, x5, x{y}");
                line!(self, "    csel x{dst}, x6, x5, hs")
            }
            _ => {
                let y = self.read(b, 1);
                line!(self, "    {mnemonic} x{dst}, x{x}, x{y}")
            }
        }
        self.write(r, dst)
    }
    // The Vela ABI passes all scalar values as one word, including f64.
    // d0..d1 are volatile scratch registers for native FP instructions.
    fn read_float(&mut self, v: Val, scratch: u8) -> u8 {
        if let Reg(r) = v {
            if let Home::Fpu(x) = self.frame.homes[r] {
                return x;
            }
        }
        let x = self.read(v, scratch);
        line!(self, "    fmov d{scratch}, x{x}");
        scratch
    }

    fn float_dst(&self, r: R) -> u8 {
        if let Home::Fpu(x) = self.frame.homes[r] {
            x
        } else {
            0
        }
    }

    fn save_float(&mut self, r: R, d: u8) {
        if !matches!(self.frame.homes[r], Home::Fpu(_)) {
            let dst = self.dst(r);
            line!(self, "    fmov x{dst}, d{d}");
            self.write(r, dst);
        }
    }

    pub(super) fn sqrt(&mut self, r: R, value: Val) {
        let x = self.read_float(value, 0);
        let d = self.float_dst(r);
        line!(self, "    fsqrt d{d}, d{x}");
        self.save_float(r, d);
    }

    pub(super) fn popcount(&mut self, r: R, value: Val) {
        let x = self.read_float(value, 0);
        let d = self.dst(r);
        // Sum eight byte counts. Even an all-ones word totals at most 64.
        line!(self, "    cnt v0.8b, v{x}.8b");
        line!(self, "    addv b0, v0.8b");
        line!(self, "    umov w{d}, v0.b[0]");
        self.write(r, d);
    }

    pub(super) fn float_alu(&mut self, r: R, op: Op, a: Val, b: Val) {
        let x = self.read_float(a, 0);
        let y = self.read_float(b, 1);
        if op.comparison() {
            // FCMP sets NZCV=0011 for unordered, so only NE must be true.
            let cc = match op {
                Eq => "eq",
                Ne => "ne",
                Lt => "mi",
                Le => "ls",
                Gt => "gt",
                Ge => "ge",
                _ => unreachable!(),
            };
            let d = self.dst(r);
            line!(self, "    fcmp d{x}, d{y}");
            line!(self, "    cset x{d}, {cc}");
            self.write(r, d);
        } else {
            let mnemonic = match op {
                Add => "fadd",
                Sub => "fsub",
                Mul => "fmul",
                Div => "fdiv",
                _ => unreachable!(),
            };
            let d = self.float_dst(r);
            line!(self, "    {mnemonic} d{d}, d{x}, d{y}");
            self.save_float(r, d);
        }
    }

    pub(super) fn convert(&mut self, r: R, conversion: Conversion, a: Val) {
        use Conversion::*;
        match conversion {
            SignedToFloat | UnsignedToFloat => {
                let mnemonic = if matches!(conversion, SignedToFloat) {
                    "scvtf"
                } else {
                    "ucvtf"
                };
                let d = self.float_dst(r);
                let x = self.read(a, 0);
                line!(self, "    {mnemonic} d{d}, x{x}");
                self.save_float(r, d);
            }
            FloatToSigned | FloatToUnsigned => {
                let mnemonic = if matches!(conversion, FloatToSigned) {
                    "fcvtzs"
                } else {
                    "fcvtzu"
                };
                let x = self.read_float(a, 0);
                let d = self.dst(r);
                line!(self, "    {mnemonic} x{d}, d{x}");
                self.write(r, d);
            }
        }
    }
}

// Vector pairs prefer v2..v7 and may borrow additional volatile registers
// from the top of the scalar pool. The scratch registers d0..d1 stay free.
impl Asm<'_> {
    pub(super) fn float_pair(&mut self, op: Pair) {
        match op {
            Pair::Load(q, base, slot) | Pair::Store(base, slot, q) => {
                let ptr = self.read(Reg(base), 0);
                let name = match (op, slot & 1) {
                    (Pair::Load(..), 0) => "ldr",
                    (Pair::Load(..), _) => "ldur",
                    (_, 0) => "str",
                    _ => "stur",
                };
                line!(self, "    {name} q{q}, [x{ptr}, #{}]", slot * 8);
            }
            Pair::Arithmetic(d, op, a, b) => {
                let name = match op {
                    Add => "fadd",
                    Sub => "fsub",
                    Mul => "fmul",
                    _ => unreachable!(),
                };
                line!(self, "    {name} v{d}.2d, v{a}.2d, v{b}.2d");
            }
            Pair::Scale(d, a, scalar, left) => {
                let k = self.read_float(scalar, 0);
                if left {
                    // Preserve operand order, including for two NaN payloads.
                    line!(
                        self,
                        "    dup v0.2d, v{k}.d[0]\n    fmul v{d}.2d, v0.2d, v{a}.2d"
                    );
                } else {
                    line!(self, "    fmul v{d}.2d, v{a}.2d, v{k}.d[0]");
                }
            }
            Pair::Sum(r, a) => {
                let d = self.float_dst(r);
                line!(self, "    faddp d{d}, v{a}.2d");
                self.save_float(r, d)
            }
        }
    }
}

// An even wrapping index i = n * 2^k cannot be u64::MAX. Therefore
// i + 1 < len implies i < len, and either failed check has the same
// diagnostic. Form the pair address directly from n with the same low
// 64 bits as base + (i << 3). The load still follows the bounds check.
impl Asm<'_> {
    pub(super) fn adjacent_words(&mut self, ops: &[Inst]) -> Option<()> {
        let [Bin(i, Mul, Reg(n), Imm(scale)), Guard(Ge, Reg(a), Reg(len), first), LoadWord(x, Reg(base), Reg(b)), Bin(j, Add, Reg(c), Imm(1)), Guard(Ge, Reg(d), Reg(size), second), LoadWord(y, Reg(ptr), Reg(e)), ..] =
            ops
        else {
            return None;
        };
        if !scale.is_power_of_two()
            || !(2..=(1 << 60)).contains(scale)
            || i != a
            || i != b
            || i != c
            || j != d
            || j != e
            || len != size
            || base != ptr
            || first != second
        {
            return None;
        }
        let [Home::Cpu(i), Home::Cpu(j), Home::Cpu(len), Home::Cpu(base), Home::Cpu(x), Home::Cpu(y), Home::Cpu(n)] =
            [i, j, len, base, x, y, n].map(|r| self.frame.homes[*r])
        else {
            return None;
        };
        let mut used = 0u32;
        for r in [i, j, len, base, x, y] {
            if used & (1 << r) != 0 {
                return None;
            }
            used |= 1 << r;
        }
        let next = self.traps.len();
        let trap = *self.traps.entry(first).or_insert(next);
        let shift = scale.trailing_zeros();
        line!(self, "    add x0, x{base}, x{n}, lsl #{}", shift + 3);
        line!(self, "    lsl x{i}, x{n}, #{shift}\n    add x{j}, x{i}, #1");
        line!(
            self,
            "    cmp x{j}, x{len}\n    b.hs Ltrap{trap}\n    ldp x{x}, x{y}, [x0]"
        );
        Some(())
    }
}

// Fold an adjacent, single-use shift into the second input of an ARM ALU
// operation. A reversed subtraction must still execute in its source order.
impl Asm<'_> {
    pub(super) fn shifted_alu(&mut self, ops: &[Inst], refs: &[usize]) -> bool {
        let [Bin(t, shift, src, Imm(k)), Bin(r, op, x, y), ..] = ops else {
            return false;
        };
        if refs[*t] != 2 {
            return false;
        }
        let mode = match shift {
            Shl => "lsl",
            Shr => "lsr",
            AShr => "asr",
            _ => return false,
        };
        let mnemonic = match op {
            Add => "add",
            Sub => "sub",
            And => "and",
            Or => "orr",
            Xor => "eor",
            _ => return false,
        };
        let lhs = if *y == Reg(*t) {
            *x
        } else if *x == Reg(*t) && *op != Sub {
            *y
        } else {
            return false;
        };
        let d = self.dst(*r);
        // Keep the low bits of a logical right shift as one extract. Bits
        // above the end of the word would have been zero after the shift.
        if let (Shr, And, Imm(mask)) = (shift, op, lhs) {
            if mask != 0 && mask & mask.wrapping_add(1) == 0 {
                let start = k & 63;
                let width = u64::from(mask.trailing_ones()).min(64 - start);
                let b = self.read(*src, 1);
                line!(self, "    ubfx x{d}, x{b}, #{start}, #{width}");
                self.write(*r, d);
                return true;
            }
        }
        let a = self.read(lhs, 0);
        let b = self.read(*src, 1);
        line!(self, "    {mnemonic} x{d}, x{a}, x{b}, {mode} #{}", k & 63);
        self.write(*r, d);
        true
    }
}
