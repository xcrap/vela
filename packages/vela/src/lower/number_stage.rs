// Scalar bridge to bootstrap/numbers.vel. No Rust enum layout or pointers
// cross the ABI. A NumberPlan fits in the two return registers on both hosts.
use super::*;

#[repr(C)]
struct NumberPlan {
    action: u64,
    operand: u64,
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_number_literal")]
    fn vela_number_literal(n: u64, negative: u64) -> NumberPlan;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_number_unary")]
    fn vela_number_unary(op: u64, kind: u64) -> NumberPlan;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_number_binary")]
    fn vela_number_binary(kind: u64, op: u64) -> NumberPlan;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_number_cast")]
    fn vela_number_cast(source: u64, target: u64, bits: u64) -> NumberPlan;
}

fn kind(ty: &Ty) -> u64 {
    match ty {
        Ty::I64 => b'i'.into(),
        Ty::U64 => b'u'.into(),
        Ty::F64 => b'f'.into(),
        Ty::Bool => b'b'.into(),
        _ => 0,
    }
}

pub(super) fn literal(n: u64, negative: bool) -> Option<u64> {
    // SAFETY: word arguments and a two-word return.
    let plan = unsafe { vela_number_literal(n, negative.into()) };
    (plan.action == 1).then_some(plan.operand)
}

pub(super) fn unary(op: &str, ty: &Ty) -> Unary {
    let [token] = op.as_bytes() else {
        return Unary::Invalid;
    };
    // SAFETY: word arguments and a two-word return.
    let plan = unsafe { vela_number_unary((*token).into(), kind(ty)) };
    match u8::try_from(plan.action).expect("invalid numeric action") {
        0 => Unary::Invalid,
        b'-' => Unary::Negate,
        b'^' => Unary::Toggle(plan.operand),
        b'u' => Unary::Unsigned,
        _ => unreachable!("invalid unary rule"),
    }
}

pub(super) fn binary(ty: &Ty, op: Op) -> Option<(Rule, Op)> {
    // SAFETY: word arguments and a two-word return.
    let plan = unsafe { vela_number_binary(kind(ty), op.bootstrap_tag()) };
    let rule = match u8::try_from(plan.action).expect("invalid numeric action") {
        0 => return None,
        b'=' => Rule::Same,
        b'?' => Rule::Comparison,
        b's' => Rule::Shift,
        b'/' => Rule::Division,
        _ => unreachable!("invalid binary rule"),
    };
    Some((rule, Op::from_bootstrap_tag(plan.operand)))
}

pub(super) fn cast(source: &Ty, target: &Ty, bits: u64) -> Cast {
    use Conversion::*;
    // SAFETY: word arguments and a two-word return.
    let plan = unsafe { vela_number_cast(kind(source), kind(target), bits) };
    let op = match u8::try_from(plan.action).expect("invalid numeric action") {
        0 => return Cast::Invalid,
        b'=' => return Cast::Identity,
        b'I' => SignedToFloat,
        b'U' => UnsignedToFloat,
        b'i' => FloatToSigned,
        b'u' => FloatToUnsigned,
        _ => unreachable!("invalid numeric conversion"),
    };
    Cast::Convert(op, plan.operand)
}
