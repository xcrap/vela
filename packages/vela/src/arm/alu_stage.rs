// Independent Rust seed for the immediate policy in bootstrap/alu.vel.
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
