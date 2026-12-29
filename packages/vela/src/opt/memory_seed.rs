use super::*;

pub(super) fn induction(body: &[Inst], index: R, limit: R, indexed: bool) -> Option<Induction> {
    let [Bin(t, Mul, Reg(state), Imm(k)), Bin(d, Add, Reg(arg), Imm(b)), rest @ ..] = body else {
        return None;
    };
    if state != d || t != arg || *t < limit || *state >= limit || rest.is_empty() || rest.len() > 24
    {
        return None;
    }
    if *state == index {
        return None;
    }
    let mut memory = false;
    for inst in rest {
        let mut used = false;
        inst.visit(|r| used |= r == *t);
        if used {
            return None;
        }
        match inst {
            Load(r, ..) | LoadWord(r, ..) if r != state && *r != index => memory = true,
            Store(..) | StoreWord(..) => memory = true,
            Bin(r, ..) | Copy(r, ..) if r != state && *r != index => {}
            Guard(..) => {}
            _ => return None,
        }
    }
    if !memory {
        return None;
    }
    // When the source reads its index, preserve that register and advance
    // it after every lane. The captured upper bound cannot change in the
    // body. The caller has already checked that the range is nonempty.
    // Two lanes leave room for a live index and its bound without
    // spilling the memory operands and the affine coefficients.
    let lanes = if indexed { 2 } else { 4 };
    let mut coefficients = [[0; 2]; 4];
    let mut a = 1u64;
    let mut c = 0u64;
    for pair in &mut coefficients[..lanes as usize] {
        a = a.wrapping_mul(*k);
        c = c.wrapping_mul(*k).wrapping_add(*b);
        *pair = [a, c];
    }
    Some(Induction {
        state: *state,
        lanes,
        coefficients,
    })
}

// Only inspect a complete, checked, read-only byte traversal. Require a single
// load from the loop element and one conditional increment of an outer scalar.
// Extra actions, guard checks and any live-out temporaries retain the usual loop.
pub fn byte_count(body: &[Inst], index: R, base: Val, len: Val) -> Option<Inst> {
    let [Load(byte, source, Reg(i)), rest @ ..] = body else {
        return None;
    };
    if *source != base || *i != index || *byte <= index {
        return None;
    }
    let (observed, mask, rest) = match rest {
        [Bin(d, And, Reg(src), Imm(k)), tail @ ..] if src == byte && *d > index => {
            (*d, u8::try_from(*k).ok()?, tail)
        }
        _ => (*byte, u8::MAX, rest),
    };
    let [Branch(op, Reg(src), Imm(value), skip), Bin(count, Add, Reg(old), Imm(1)), Mark(after)] =
        rest
    else {
        return None;
    };
    if *src != observed
        || skip != after
        || *count >= index
        || old != count
        || base == Reg(*count)
        || len == Reg(*count)
    {
        return None;
    }
    // The branch skips the increment, hence the reversed predicate.
    let equal = match op {
        Ne => true,
        Eq => false,
        _ => return None,
    };
    Some(CountBytes(
        *count,
        base,
        len,
        mask,
        u8::try_from(*value).ok()?,
        equal,
    ))
}
