// Number representations share one word. Signed and unsigned integer operations
// differ only where the sign matters. Floats never use integer optimizations.
use super::*;

#[cfg_attr(vela_bootstrap, path = "number_stage.rs")]
#[cfg_attr(not(vela_bootstrap), path = "number_seed.rs")]
mod rules;

enum Unary {
    Negate,
    Toggle(u64),
    Unsigned,
    Invalid,
}

enum Rule {
    Same,
    Comparison,
    Shift,
    Division,
}

enum Cast {
    Identity,
    Convert(Conversion, u64),
    Invalid,
}

pub(super) fn signed_literal(p: Pos, n: u64) -> Res<Val> {
    match rules::literal(n, false) {
        Some(bits) => Ok(Imm(bits)),
        None => err(p, "integer_overflow", "Literal exceeds the i64 maximum"),
    }
}

impl Ctx<'_> {
    pub(super) fn unary(&mut self, p: Pos, op: &str, operand: Expr) -> Res<(Ty, Val)> {
        if op == "-" {
            if let E::Num(n) = operand.node() {
                return match rules::literal(n, true) {
                    Some(bits) => Ok((Ty::I64, Imm(bits))),
                    None => err(p, "integer_overflow", "Literal is below the i64 minimum"),
                };
            }
        }
        let (ty, v) = self.expr(operand)?;
        let result = match rules::unary(op, &ty) {
            Unary::Negate => self.binary(Sub, Imm(0), v),
            Unary::Toggle(bits) => self.binary(Xor, v, Imm(bits)),
            Unary::Unsigned => {
                return err(
                    p,
                    "unsigned_negation",
                    "Convert with i64(x) before negating a u64, or use 0 - x to wrap",
                )
            }
            Unary::Invalid => {
                return err(p, "type_mismatch", format!("Cannot apply '{op}' to {ty}"))
            }
        };
        Ok((ty, result))
    }

    pub(super) fn number_op(
        &mut self,
        p: Pos,
        ty: Ty,
        x: Val,
        op: Op,
        rhs: Expr,
    ) -> Res<(Ty, Val)> {
        // Reject unsupported operators before evaluating a possibly invalid RHS.
        let Some((rule, op)) = rules::binary(&ty, op) else {
            return err(p, "operator", "f64 supports +, -, *, / and comparisons");
        };
        let rhs_ty = if matches!(rule, Rule::Shift) {
            Ty::U64
        } else {
            ty.clone()
        };
        let result_ty = if matches!(rule, Rule::Comparison) {
            Ty::Bool
        } else {
            ty.clone()
        };
        let y = self.value(rhs, rhs_ty)?;
        if matches!(rule, Rule::Division) {
            // The sign bit distinguishes +0.0 from -0.0. Trap on either.
            let divisor = if ty == Ty::F64 {
                self.binary(And, y, Imm(i64::MAX as u64))
            } else {
                y
            };
            self.guard(rhs.pos(), Eq, divisor, Imm(0), "division by zero")?;
        }
        if ty == Ty::I64 {
            return Ok((result_ty, self.binary(op, x, y)));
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
        args: Args,
    ) -> Res<(Ty, Val)> {
        let Some([(false, arg)]) = args.exact() else {
            return err(p, "arity", format!("{name} requires one numeric value"));
        };
        let target = match name {
            "i64" => Ty::I64,
            "u64" => Ty::U64,
            "f64" => Ty::F64,
            _ => unreachable!(),
        };
        let (source, x) = self.expr(arg)?;
        if matches!((&source, &target), (Ty::Enum(_), Ty::U64)) {
            return Ok((target, x));
        }
        let bits = match x {
            Imm(bits) => bits,
            Reg(_) => 0,
        };
        let (conversion, folded) = match rules::cast(&source, &target, bits) {
            Cast::Identity => return Ok((target, x)),
            Cast::Convert(op, bits) => (op, bits),
            Cast::Invalid => {
                return err(
                    arg.pos(),
                    "type_mismatch",
                    format!("Cannot convert {source} to {target}"),
                )
            }
        };
        let value = match x {
            Imm(_) => Imm(folded),
            Reg(_) => {
                let r = self.reg();
                self.code.push(Convert(r, conversion, x));
                Reg(r)
            }
        };
        Ok((target, value))
    }

    pub(super) fn number_text(&mut self, num: Expr, prefix: Option<Val>) -> Res<(Ty, Val)> {
        // A call to text on the right of + is emitted here instead of by expr.
        #[cfg(vela_bootstrap)]
        { self.walk = expr_walk::Walk::Unread; }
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
                    num.pos(),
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
