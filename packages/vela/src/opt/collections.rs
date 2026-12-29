use super::*;
use std::collections::HashMap;

// An exact read-add-write triple can use a single probe. The addend is
// already computed, and no intervening instruction can mutate the table.
pub(super) fn increments(code: &mut Vec<Inst>, uses: &[usize]) -> bool {
    let before = code.len();
    let mut out = Vec::with_capacity(code.len());
    for inst in code.drain(..) {
        if let ([.., Call(Some(old), get, a), Bin(dst, Add, Reg(src), delta)], Call(None, set, b)) =
            (out.as_slice(), &inst)
        {
            if ((get == "vx_dict_get" && set == "vx_dict_set")
                || (get == "vx_word_get" && set == "vx_word_set"))
                && old == src
                && uses[*old] == 2
                // Assignment can reuse the key register for the sum.
                // The following set would then address a different entry.
                && !a.contains(&Reg(*dst))
                && a.as_slice() == &b[..2]
                && b[2] == Reg(*dst)
            {
                let add = if get == "vx_word_get" {
                    "vx_word_add"
                } else {
                    "vx_dict_add"
                };
                let merged = Call(Some(*dst), add.into(), vec![a[0], a[1], *delta]);
                out.truncate(out.len() - 2);
                out.push(merged);
                continue;
            }
        }
        out.push(inst);
    }
    *code = out;
    code.len() != before
}

// Only full, read-only reductions over a proven extent can replace their
// per-element guards. For narrower/wider ranges preserve the checked loop.
#[cfg(not(vela_bootstrap))]
pub fn buffer_sum(ops: &[Inst], index: R, stop: Val, iter: Option<Val>) -> Option<Inst> {
    let body = match ops {
        [Guard(Ge, Reg(i), length, _), rest @ ..] if *i == index && *length == stop => rest,
        _ if iter.is_some() => ops,
        _ => return None,
    };
    let [read, rest @ ..] = body else {
        return None;
    };
    let (loaded, base, i, helper) = match read {
        LoadWord(r, base, Reg(i)) => (r, base, i, "vx_sum_words"),
        Load(r, base, Reg(i)) => (r, base, i, "vx_sum_bytes"),
        _ => return None,
    };
    let (symbol, value, add) = match rest {
        [add] => (helper, *loaded, add),
        [Popcount(r, Reg(src)), add]
            if matches!(read, LoadWord(..)) && src == loaded && *r > index =>
        {
            ("vx_sum_bits", *r, add)
        }
        _ => return None,
    };
    let Bin(dst, Add, a, b) = *add else {
        return None;
    };
    if *i != index
        || iter.is_some_and(|p| p != *base)
        || dst >= index
        || *loaded <= index
        || !((a == Reg(dst) && b == Reg(value)) || (b == Reg(dst) && a == Reg(value)))
    {
        return None;
    }
    Some(Call(Some(dst), symbol.into(), vec![*base, stop, Reg(dst)]))
}

// A pure loop that only overwrites an array need only execute the final
// period of its address sequence. Track dependencies on the index through
// operations whose low bits are determined by the low bits of their inputs.
// Every skipped store has a later store to the same location. No iteration
// reads memory or changes any other live state. Retain the checked loop for
// all other cases, including masks that could reach outside the allocation.
#[cfg(not(vela_bootstrap))]
pub fn overwrite_period(ops: &[Inst], index: R, sizes: &HashMap<R, (R, u64)>) -> Option<u64> {
    let (store, body) = ops.split_last()?;
    let (base, slot) = match store {
        Store(Reg(base), Reg(slot), _) | StoreWord(Reg(base), Reg(slot), _) => (*base, *slot),
        _ => return None,
    };
    if base >= index || slot <= index {
        return None;
    }
    let mut mask = None;
    for op in body {
        match *op {
            Bin(d, o @ (Add | Sub | Mul | And | Or | Xor), x, y) if d > index => {
                if d == slot {
                    mask = match (o, x, y) {
                        (And, _, Imm(m)) | (And, Imm(m), _) => Some(m),
                        _ => None,
                    }
                }
            }
            Copy(d, _) if d > index && d != slot => {}
            Guard(Ge, Reg(i), Reg(length), _) if i == slot => {
                let (ptr, n) = *sizes.get(&length)?;
                if ptr != base || mask? >= n {
                    return None;
                }
            }
            _ => return None,
        }
    }
    1u64.checked_shl(64 - mask?.leading_zeros())
}

#[cfg(vela_bootstrap)]
pub fn overwrite_period(ops: &[Inst], index: R, sizes: &HashMap<R, (R, u64)>) -> Option<u64> {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_overwrite_period")]
        fn vela_overwrite_period(ops: *const u64, words: usize, index: R, base: R, slot: R) -> u64;
    }

    let (store, body) = ops.split_last()?;
    let (base, slot) = match *store {
        Store(Reg(base), Reg(slot), _) | StoreWord(Reg(base), Reg(slot), _) => (base, slot),
        _ => return None,
    };
    let mut rows = vec![[0; 5]; body.len()];
    let words = loops::encode(body, &mut rows)?;
    // The encoder omits guard predicates. Only an unsigned bounds check
    // against a known allocation can be represented in this plan.
    for (inst, row) in body.iter().zip(&mut rows) {
        if let Guard(op, _, len, _) = *inst {
            let (Ge, Reg(length)) = (op, len) else {
                return None;
            };
            let &(ptr, n) = sizes.get(&length)?;
            row[1] = ptr as u64;
            row[3] = n;
        }
    }
    // SAFETY: the initialized five-word rows stay live and read-only during this call.
    let period = unsafe { vela_overwrite_period(rows.as_ptr().cast(), words, index, base, slot) };
    (period != 0).then_some(period)
}
