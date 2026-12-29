use super::*;

// Keep the seed's rules independent of the Vela stage. The parent
// rewrites the instruction operands only after a plan is selected.
pub(super) fn masked(code: &[Inst], limit: R) -> bool {
    matches!(code,
        [Branch(_, _, _, skip), prefix @ .., Bin(tmp, reduce, Reg(acc), _),
         Bin(dest, Mul, Reg(input), factor), Mark(end)]
        if skip == end && acc == dest && input == tmp && *tmp >= limit && *acc < limit
            && matches!(reduce, Add | Xor | Or | Sub) && *factor != Reg(*tmp)
            && prefix.len() <= 3 && prefix.iter().all(|i| {
                matches!(i, Bin(r, op, _, _) if *r >= limit && !matches!(op, Div | Rem | SDiv | SRem))
            })
    )
}

pub(super) fn counter(code: &[Inst], end: Label) -> usize {
    match code {
        [.., Branch(_, x, y, skip), Copy(d, v), Bin(n, Add, Reg(old), Imm(1))]
            if *skip == end && n == old && n != d && ![*x, *y, *v].contains(&Reg(*n)) =>
        {
            2
        }
        [.., Branch(_, _, _, skip), Bin(r, Add, Reg(old), Imm(1))] if *skip == end && r == old => 1,
        _ => 0,
    }
}

pub(super) fn pair(first: &Inst, second: &Inst, count: &[usize]) -> u8 {
    match (first, second) {
        (Bin(r, Add, _, Imm(1)), Select(_, _, _, _, _, Reg(f))) if count[*r] == 2 && f == r => b'F',
        (Bin(r, Add, _, Imm(1)), Select(_, _, _, _, Reg(t), _)) if count[*r] == 2 && t == r => b'T',
        (Bin(_, Mul, _, Imm(k)), Bin(_, Add, _, Imm(1)))
            if *k >= 3 && (k - 1).is_power_of_two() =>
        {
            0
        }
        (Bin(r, Mul, ..), Bin(_, Add, Reg(c), _)) if count[*r] == 2 && c == r => b'L',
        (Bin(r, Mul, ..), Bin(_, Add, _, Reg(e))) if count[*r] == 2 && e == r => b'R',
        (SelectInc(r, ..) | Select(r, ..), Copy(_, Reg(s))) if r == s && count[*r] == 2 => b'C',
        _ => 0,
    }
}
