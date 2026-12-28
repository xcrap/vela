// Initial rules for compiling the Vela numeric module itself.
use super::*;

pub(super) fn literal(n: u64, negative: bool) -> Option<u64> {
    if negative {
        (n <= 1u64 << 63).then(|| n.wrapping_neg())
    } else {
        (n <= i64::MAX as u64).then_some(n)
    }
}

pub(super) fn unary(op: &str, ty: &Ty) -> Unary {
    match (op, ty) {
        ("-", Ty::I64) => Unary::Negate,
        ("-", Ty::F64) => Unary::Toggle(1 << 63),
        ("-", Ty::U64) => Unary::Unsigned,
        ("!", Ty::Bool) => Unary::Toggle(1),
        ("~", Ty::I64 | Ty::U64) => Unary::Toggle(u64::MAX),
        _ => Unary::Invalid,
    }
}

pub(super) fn binary(ty: &Ty, op: Op) -> Option<(Rule, Op)> {
    if ty == &Ty::I64 {
        return Some(match op {
            Div => (Rule::Division, SDiv),
            Rem => (Rule::Division, SRem),
            Shl => (Rule::Shift, Shl),
            Shr => (Rule::Shift, AShr),
            Lt => (Rule::Comparison, SLt),
            Le => (Rule::Comparison, SLe),
            Gt => (Rule::Comparison, SGt),
            Ge => (Rule::Comparison, SGe),
            _ if op.comparison() => (Rule::Comparison, op),
            _ => (Rule::Same, op),
        });
    }
    match op {
        Add | Sub | Mul => Some((Rule::Same, op)),
        Div => Some((Rule::Division, op)),
        _ if op.comparison() => Some((Rule::Comparison, op)),
        _ => None,
    }
}

pub(super) fn cast(source: &Ty, target: &Ty, bits: u64) -> Cast {
    use Conversion::*;
    match (source, target) {
        (Ty::I64, Ty::F64) => Cast::Convert(SignedToFloat, (bits as i64 as f64).to_bits()),
        (Ty::U64, Ty::F64) => Cast::Convert(UnsignedToFloat, (bits as f64).to_bits()),
        (Ty::F64, Ty::I64) => Cast::Convert(FloatToSigned, f64::from_bits(bits) as i64 as u64),
        (Ty::F64, Ty::U64) => Cast::Convert(FloatToUnsigned, f64::from_bits(bits) as u64),
        (Ty::I64 | Ty::U64 | Ty::F64, _) => Cast::Identity,
        _ => Cast::Invalid,
    }
}
