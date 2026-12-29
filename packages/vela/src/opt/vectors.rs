use super::*;

// Replace only complete ranges without intervening calls, traps or extra
// writes. The runtime snapshots both bounds and checks the combined extent
// before touching storage. Every appended value is still materialized.
#[cfg(not(vela_bootstrap))]
pub fn vector_range(ops: &[Inst], index: R, start: Val, stop: Val) -> Option<Inst> {
    let (ptr, stride, mask) = match *ops {
        [Push(ptr, Reg(i), 8)] if i == index => (ptr, 8, u64::MAX),
        [Bin(d, And, Reg(i), Imm(mask)), Push(ptr, Reg(src), stride)]
            if i == index && d > index && d == src && (stride == 8 || mask <= 255) =>
        {
            (ptr, stride, mask)
        }
        // Both multiplications and additions wrap. Only immutable operands
        // from before the loop may be read by the fill helpers.
        [Bin(p, Mul, Reg(i), scale), Bin(q, Xor, seed, Reg(s)), Push(ptr, Reg(v), 8)]
            if i == index
                && p > index
                && p == s
                && q > index
                && q == v
                && [seed, scale]
                    .iter()
                    .all(|x| !matches!(x, Reg(r) if *r >= index)) =>
        {
            return Some(Call(
                None,
                "vx_vector_xor_range".into(),
                vec![ptr, start, stop, scale, seed],
            ));
        }
        [Bin(a, Add, seed, Reg(i)), Bin(b, And, Reg(x), Imm(mask)), Bin(c, Add, lhs, rhs), Guard(Gt, Reg(y), Imm(255), _), Push(ptr, Reg(z), 1)]
            if i == index
                && a > index
                && a == x
                && b > index
                && c > index
                && y == c
                && z == c
                && !matches!(seed, Reg(r) if r >= index)
                && mask <= 255 =>
        {
            let bias = match (lhs, rhs) {
                (Imm(k), Reg(v)) | (Reg(v), Imm(k)) if v == b && k <= 255 - mask => k,
                _ => return None,
            };
            return Some(Call(
                None,
                "vx_vector_byte_range".into(),
                vec![ptr, start, stop, seed, Imm(mask), Imm(bias)],
            ));
        }
        // Wrapping addition is associative and commutative. The exact popped
        // suffix may be summed in forward order, with a single underflow check.
        [Pop(r, ptr, stride, _), Bin(dst, Add, a, b)]
            if r > index
                && dst < index
                && ((a, b) == (Reg(dst), Reg(r)) || (a, b) == (Reg(r), Reg(dst))) =>
        {
            return Some(Call(
                Some(dst),
                "vx_vector_drain_sum".into(),
                vec![ptr, Imm(stride), start, stop, Reg(dst)],
            ));
        }
        _ => return None,
    };
    Some(Call(
        None,
        "vx_vector_append_range".into(),
        vec![ptr, Imm(stride), start, stop, Imm(mask)],
    ))
}

// A mutable vector has an exclusive, stable header. Keep it in registers
// only across loops whose sole observer is the growth helper. Publish the
// length before growth and on exit, and reload relocated storage after growth.
pub fn cache_append(
    out: &mut Vec<Inst>,
    ops: &mut Vec<Inst>,
    index: R,
    regs: &mut usize,
) -> Option<Inst> {
    let mut vector = None;
    for op in ops.iter() {
        match op {
            Call(None, name, args) if name == "vx_vector_reserve" => {
                let [ptr @ Reg(r), Imm(1), Imm(_)] = args.as_slice() else {
                    return None;
                };
                if *r >= index || vector.is_some_and(|p| p != *ptr) {
                    return None;
                }
                vector = Some(*ptr);
            }
            Mark(_) | Jump(_) | Branch(..) | Bin(..) | Copy(..) | Guard(..) | Load(..)
            | LoadWord(..) | Store(..) | StoreWord(..) => {}
            _ => return None,
        }
    }
    let ptr = vector?;
    // No pointer reassignment, escape, or unrecognized access to the header.
    for op in ops.iter() {
        match op {
            Call(..) => {}
            LoadWord(r, p, Imm(0..=2)) if *p == ptr && Reg(*r) != ptr => {}
            StoreWord(p, Imm(1), value) if *p == ptr && *value != ptr => {}
            _ => {
                let mut touches = false;
                op.visit(|r| touches |= Reg(r) == ptr);
                if touches {
                    return None;
                }
            }
        }
    }
    let slots = [fresh(regs), fresh(regs), fresh(regs)];
    for (i, &r) in slots.iter().enumerate() {
        out.push(LoadWord(r, ptr, Imm(i as u64)));
    }
    let mut words = 0;
    for op in std::mem::take(ops) {
        match op {
            LoadWord(r, p, Imm(i @ 0..=2)) if p == ptr => ops.push(Copy(r, Reg(slots[i as usize]))),
            StoreWord(p, Imm(1), value) if p == ptr => ops.push(Copy(slots[1], value)),
            Call(..) => {
                ops.push(StoreWord(ptr, Imm(1), Reg(slots[1])));
                ops.push(op);
                ops.push(LoadWord(slots[0], ptr, Imm(0)));
                ops.push(LoadWord(slots[2], ptr, Imm(2)));
            }
            StoreWord(p, i, Imm(word)) if word > 65535 && words < 2 => {
                let r = fresh(regs);
                out.push(Copy(r, Imm(word)));
                ops.push(StoreWord(p, i, Reg(r)));
                words += 1;
            }
            _ => ops.push(op),
        }
    }
    Some(StoreWord(ptr, Imm(1), Reg(slots[1])))
}

// A pure zero-based range can reserve a contiguous suffix once. Do not
// speculate calls, loads, fallible operations or writes to outside locals.
// The sole accepted byte guard follows an independently bounded mask + bias.
#[cfg(not(vela_bootstrap))]
fn reserve_prefix(ops: &[Inst], index: R) -> Option<usize> {
    let &Push(_, value, stride) = ops.last()? else { return None };
    let body = &ops[..ops.len() - 1];
    let pure = match body {
        [rest @ .., Guard(Gt, v, Imm(255), _)] if stride == 1 && *v == value => {
            let [.., Bin(a, And, _, Imm(mask)), Bin(b, Add, lhs, rhs)] = rest else {
                return None;
            };
            let bias = match (*lhs, *rhs) {
                (Imm(k), Reg(r)) | (Reg(r), Imm(k)) if r == *a => k,
                _ => return None,
            };
            if Reg(*b) != value || *mask > 255 || bias > 255 - *mask {
                return None;
            }
            rest
        }
        _ => body,
    };
    if !pure.iter().all(
        |op| matches!(op, Bin(r, Add | Sub | Mul | And | Or | Xor | Shl | Shr, ..) if *r > index),
    ) {
        return None;
    }
    Some(pure.len())
}

#[cfg(vela_bootstrap)]
use super::collection_stage::reserve_prefix;

pub fn reserve_append(
    out: &mut Vec<Inst>,
    ops: &mut Vec<Inst>,
    index: R,
    count: Val,
    regs: &mut usize,
) {
    let Some(&Push(ptr, value, stride)) = ops.last() else {
        return;
    };
    let Some(keep) = reserve_prefix(ops, index) else { return; };
    let base = fresh(regs);
    out.push(Call(
        Some(base),
        "vx_vector_extend".into(),
        vec![ptr, Imm(stride), count],
    ));
    ops.truncate(keep);
    ops.push(if stride == 1 {
        Store(Reg(base), Reg(index), value)
    } else {
        StoreWord(Reg(base), Reg(index), value)
    });
}
