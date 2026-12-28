use super::*;

// A mutable byte iterator covers the declared extent exactly once. Recognize
// state = state * a + b; byte = (state >> shift) & mask. No extra reads,
// calls, guards or observable writes can be present in this transformation.
pub fn progression(ops: &[Inst], index: R, base: Val, len: Val) -> Option<Inst> {
    let [Bin(product, Mul, Reg(old), Imm(a)), Bin(state, Add, Reg(input), Imm(b)), Bin(shifted, Shr, Reg(current), Imm(shift)), Bin(byte, And, Reg(source), Imm(mask)), Store(dst, Reg(i), Reg(value))] =
        *ops
    else {
        return None;
    };
    if state >= index
        || old != state
        || product <= index
        || input != product
        || shifted <= index
        || current != state
        || source != shifted
        || byte <= index
        || value != byte
        || dst != base
        || i != index
        || mask > 255
        || shift > 24
    {
        return None;
    }
    Some(Call(
        Some(state),
        "vx_byte_progression".into(),
        vec![base, len, Reg(state), Imm(a), Imm(b), Imm(shift), Imm(mask)],
    ))
}

// A pure sum over a subrange can check the upper bound once on the
// nonempty edge. Keep any loop that changes either bound in scalar form.
pub fn byte_span(
    ops: &[Inst],
    index: R,
    start: Val,
    stop: Val,
) -> Option<(Val, Val, R, &'static str)> {
    let [Guard(Ge, Reg(i), len, why), Load(value, base, Reg(j)), Bin(acc, Add, a, b)] = *ops else {
        return None;
    };
    if i != index
        || j != index
        || value <= index
        || acc >= index
        || [start, stop, len, base].contains(&Reg(acc))
        || !((a == Reg(acc) && b == Reg(value)) || (a == Reg(value) && b == Reg(acc)))
    {
        return None;
    }
    Some((base, len, acc, why))
}
