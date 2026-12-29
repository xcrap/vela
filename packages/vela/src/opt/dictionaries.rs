use super::*;

// An indexed key used only by an immediate update can stay in its source
// dictionary. The native helpers perform the original index check first and
// share immutable owned keys on insertion. Never retain an entry pointer.
pub(super) fn forward_keys(code: &mut Vec<Inst>, uses: &[usize]) {
    let mut out = Vec::with_capacity(code.len());
    for inst in code.drain(..) {
        let Call(None, release, args) = &inst else {
            out.push(inst);
            continue;
        };
        if release != "vx_release" {
            out.push(inst);
            continue;
        }
        let end = out.len() - usize::from(matches!(out.last(), Some(Bin(..))));
        if let [.., Call(Some(tmp), key, source), Copy(local, Reg(input)), Call(dst, name, op)] =
            &out[..end]
        {
            if key == "vx_dict_key"
                && tmp == input
                && uses[*tmp] == 2
                && uses[*local] == 3
                && args.as_slice() == [Reg(*local)]
                && matches!(
                    name.as_str(),
                    "vx_dict_intern" | "vx_dict_set" | "vx_dict_add"
                )
                && op[1] == Reg(*local)
            {
                let mut words = vec![op[0], source[0], source[1]];
                words.extend_from_slice(&op[2..]);
                let merged = Call(*dst, format!("{name}_at"), words);
                out.splice(end - 3..end, [merged]);
                continue;
            }
        }
        out.push(inst);
    }
    *code = out;
}

// An ordered range of independent map reads can use one call with the same
// probe semantics. An additional operation or changed bound keeps the loop.
#[cfg(not(vela_bootstrap))]
pub fn word_sum(ops: &[Inst], index: R, start: Val, stop: Val) -> Option<Inst> {
    let [Call(Some(value), name, args), Bin(dst, Add, a, b)] = ops else {
        return None;
    };
    let &[ptr, Reg(i)] = args.as_slice() else {
        return None;
    };
    if name != "vx_word_get"
        || i != index
        || *value <= index
        || *dst >= index
        || [start, stop].contains(&Reg(*dst))
        || !((*a, *b) == (Reg(*dst), Reg(*value)) || (*b, *a) == (Reg(*dst), Reg(*value)))
    {
        return None;
    }
    Some(Call(
        Some(*dst),
        "vx_word_sum".into(),
        vec![ptr, start, stop, Reg(*dst)],
    ))
}

// Number a contiguous sequence of keys in a second dictionary. Match the
// complete body, including cleanup of the iteration-local key. The helper
// still checks each index if it cannot prove the whole interval safe.
#[cfg(not(vela_bootstrap))]
pub fn index_range(ops: &[Inst], index: R, start: Val, stop: Val) -> Option<Inst> {
    let [Call(Some(tmp), key, from), Copy(local, Reg(input)), Call(None, set, to), Call(None, drop, args)] =
        ops
    else {
        return None;
    };
    let &[Reg(source), Reg(i)] = from.as_slice() else {
        return None;
    };
    let &[Reg(target), Reg(k), Reg(v)] = to.as_slice() else {
        return None;
    };
    if key != "vx_dict_key"
        || set != "vx_dict_set"
        || drop != "vx_release"
        || source >= index
        || target >= index
        || i != index
        || v != index
        || *tmp <= index
        || *local <= index
        || tmp != input
        || k != *local
        || args.as_slice() != [Reg(k)]
    {
        return None;
    }
    Some(Call(
        None,
        "vx_dict_index_range".into(),
        vec![Reg(target), Reg(source), start, stop],
    ))
}
