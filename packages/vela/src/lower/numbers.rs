// Number representations share one word. Signed and unsigned integer operations
// differ only where the sign matters. Floats never use integer optimizations.
use super::*;

pub(super) fn signed_literal(p: Pos, n: u64) -> Res<Val> {
    if n > i64::MAX as u64 {
        return err(p, "integer_overflow", "Literal exceeds the i64 maximum");
    }
    Ok(Imm(n))
}

impl Ctx<'_> {
    pub(super) fn unary(&mut self, p: Pos, op: &str, operand: &Expr) -> Res<(Ty, Val)> {
        if op == "-" {
            if let E::Num(n) = operand.1 {
                if n > 1u64 << 63 {
                    return err(p, "integer_overflow", "Literal is below the i64 minimum");
                }
                return Ok((Ty::I64, Imm(n.wrapping_neg())));
            }
        }
        let (ty, v) = self.expr(operand)?;
        let result = match (op, &ty) {
            ("-", Ty::I64) => self.binary(Sub, Imm(0), v),
            ("-", Ty::F64) => self.binary(Xor, v, Imm(1 << 63)),
            ("-", Ty::U64) => {
                return err(
                    p,
                    "unsigned_negation",
                    "Convert with i64(x) before negating a u64, or use 0 - x to wrap",
                )
            }
            ("!", Ty::Bool) => self.binary(Xor, v, Imm(1)),
            ("~", Ty::I64 | Ty::U64) => self.binary(Xor, v, Imm(u64::MAX)),
            _ => return err(p, "type_mismatch", format!("Cannot apply '{op}' to {ty}")),
        };
        Ok((ty, result))
    }

    pub(super) fn number_op(
        &mut self,
        p: Pos,
        ty: Ty,
        x: Val,
        op: Op,
        rhs: &Expr,
    ) -> Res<(Ty, Val)> {
        let result_ty = if op.comparison() {
            Ty::Bool
        } else {
            ty.clone()
        };
        if ty == Ty::I64 {
            let count = matches!(op, Shl | Shr);
            let y = self.value(rhs, if count { Ty::U64 } else { Ty::I64 })?;
            if matches!(op, Div | Rem) {
                self.guard(rhs.0, Eq, y, Imm(0), "division by zero")?;
            }
            let signed_op = match op {
                Div => SDiv,
                Rem => SRem,
                Shr => AShr,
                Lt => SLt,
                Le => SLe,
                Gt => SGt,
                Ge => SGe,
                _ => op,
            };
            return Ok((result_ty, self.binary(signed_op, x, y)));
        }
        if !op.comparison() && !matches!(op, Add | Sub | Mul | Div) {
            return err(p, "operator", "f64 supports +, -, *, / and comparisons");
        }
        let y = self.value(rhs, Ty::F64)?;
        if op == Div {
            // The sign bit distinguishes +0.0 from -0.0. Trap on either.
            let magnitude = self.binary(And, y, Imm(i64::MAX as u64));
            self.guard(rhs.0, Eq, magnitude, Imm(0), "division by zero")?;
        }
        let value = match (x, y) {
            (Imm(a), Imm(b)) => {
                let (a, b) = (f64::from_bits(a), f64::from_bits(b));
                Imm(match op {
                    Add => (a + b).to_bits(),
                    Sub => (a - b).to_bits(),
                    Mul => (a * b).to_bits(),
                    Div => (a / b).to_bits(),
                    Eq => (a == b) as u64,
                    Ne => (a != b) as u64,
                    Lt => (a < b) as u64,
                    Le => (a <= b) as u64,
                    Gt => (a > b) as u64,
                    Ge => (a >= b) as u64,
                    _ => unreachable!(),
                })
            }
            _ => {
                let r = self.reg();
                self.code.push(FloatBin(r, op, x, y));
                Reg(r)
            }
        };
        Ok((result_ty, value))
    }

    pub(super) fn convert_number(
        &mut self,
        p: Pos,
        name: &str,
        args: &[(bool, Expr)],
    ) -> Res<(Ty, Val)> {
        use Conversion::*;
        let [(false, arg)] = args else {
            return err(p, "arity", format!("{name} requires one numeric value"));
        };
        let target = match name {
            "i64" => Ty::I64,
            "u64" => Ty::U64,
            "f64" => Ty::F64,
            _ => unreachable!(),
        };
        let (source, x) = self.expr(arg)?;
        let conversion = match (&source, &target) {
            (Ty::I64, Ty::F64) => SignedToFloat,
            (Ty::U64, Ty::F64) => UnsignedToFloat,
            (Ty::F64, Ty::I64) => FloatToSigned,
            (Ty::F64, Ty::U64) => FloatToUnsigned,
            (Ty::I64 | Ty::U64 | Ty::F64, _) => return Ok((target, x)),
            _ => {
                return err(
                    arg.0,
                    "type_mismatch",
                    format!("Cannot convert {source} to {target}"),
                )
            }
        };
        let value = match x {
            Imm(bits) => Imm(match conversion {
                SignedToFloat => (bits as i64 as f64).to_bits(),
                UnsignedToFloat => (bits as f64).to_bits(),
                FloatToSigned => f64::from_bits(bits) as i64 as u64,
                FloatToUnsigned => f64::from_bits(bits) as u64,
            }),
            Reg(_) => {
                let r = self.reg();
                self.code.push(Convert(r, conversion, x));
                Reg(r)
            }
        };
        Ok((target, value))
    }

    pub(super) fn number_text(&mut self, num: &Expr, prefix: Option<Val>) -> Res<(Ty, Val)> {
        let (ty, value) = self.expr(num)?;
        let format = match ty {
            Ty::U64 => {
                if let Some(prefix) = prefix {
                    return Ok(self.new_text("vx_append_num", vec![prefix, value]));
                }
                "vx_text"
            }
            Ty::I64 => "vx_i64_text",
            Ty::F64 => "vx_f64_text",
            _ => {
                return err(
                    num.0,
                    "type_mismatch",
                    format!("text requires a number, found {ty}"),
                )
            }
        };
        let text = self.new_text(format, vec![value]);
        if let Some(prefix) = prefix {
            return Ok(self.new_text("vx_concat", vec![prefix, text.1]));
        }
        Ok(text)
    }

    pub(super) fn print_number(&mut self, ty: Ty, v: Val) {
        let format = if ty == Ty::I64 { "%lld\n" } else { "%.17g\n" };
        self.code.push(PrintNumber(v, format));
    }
}
