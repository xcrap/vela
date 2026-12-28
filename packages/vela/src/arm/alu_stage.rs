// Select the ARM64 form of an integer operation with an immediate operand.
// The bootstrap build asks the checked Vela policy. The ordinary build and any
// unknown answer use the seed rules in `seed_form`. Both yield the same form.
use super::*;

#[derive(Clone, Copy, PartialEq, Debug)]
pub(super) enum Form {
    AddSub(u64),
    AddSubHigh(u64),
    Shift(u64),
    Zero,
    Mask(u64),
    Lsr(u64),
    Lsl(u64),
    AddShift(u64),
    Not,
    Logic(u64),
    // Shift and optional small bias for signed power-of-two division.
    Signed(u64, Option<u64>),
}

#[cfg(vela_bootstrap)]
fn code(op: Op) -> u64 {
    match op {
        Add => 1,
        Sub => 2,
        Mul => 3,
        Div => 4,
        SDiv => 5,
        Rem => 6,
        SRem => 7,
        Shl => 8,
        Shr => 9,
        AShr => 10,
        And => 11,
        Or => 12,
        Xor => 13,
        _ => 0,
    }
}

#[cfg(vela_bootstrap)]
pub(super) fn form(op: Op, k: u64) -> Option<Form> {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arm_alu")]
        fn vela_arm_alu(op: u64, k: u64, out: *mut u64, len: usize) -> u64;
    }
    let mut out = [0u64; 2];
    // SAFETY: Vela borrows this two-word buffer only for the call.
    let kind = unsafe { vela_arm_alu(code(op), k, out.as_mut_ptr(), out.len()) };
    let [a, b] = out;
    Some(match kind {
        0 => return None,
        1 => Form::AddSub(a),
        2 => Form::AddSubHigh(a),
        3 => Form::Shift(a),
        4 => Form::Zero,
        5 => Form::Mask(a),
        6 => Form::Lsr(a),
        7 => Form::Lsl(a),
        8 => Form::AddShift(a),
        9 => Form::Not,
        10 => Form::Logic(a),
        11 => Form::Signed(a, (b != 0).then_some(b)),
        _ => unreachable!("invalid Vela ALU form"),
    })
}

#[cfg(not(vela_bootstrap))]
pub(super) fn form(op: Op, k: u64) -> Option<Form> {
    seed_form(op, k)
}

#[cfg(not(vela_bootstrap))]
pub(super) fn seed_form(op: Op, k: u64) -> Option<Form> {
    let pow2 = k.is_power_of_two();
    let tz = u64::from(k.trailing_zeros());
    Some(match (op, k) {
        (Add | Sub, 0..=4095) => Form::AddSub(k),
        (Shl | Shr | AShr, _) => Form::Shift(k & 63),
        (Add | Sub, _) if k < (1 << 24) && k & 4095 == 0 => Form::AddSubHigh(k >> 12),
        (Rem, 1) => Form::Zero,
        (Rem, _) if pow2 => Form::Mask(k - 1),
        (Div, _) if pow2 => Form::Lsr(tz),
        (Mul, _) if pow2 => Form::Lsl(tz),
        (Mul, _) if k >= 3 && (k - 1).is_power_of_two() => {
            Form::AddShift(u64::from((k - 1).trailing_zeros()))
        }
        (Xor, u64::MAX) => Form::Not,
        (And | Or | Xor, _) if k != 0 && (k.wrapping_add(1).is_power_of_two() || pow2) => {
            Form::Logic(k)
        }
        (SDiv | SRem, _) if pow2 && k > 1 && k <= i64::MAX as u64 => {
            Form::Signed(tz, (k <= 4096).then_some(k - 1))
        }
        _ => return None,
    })
}
