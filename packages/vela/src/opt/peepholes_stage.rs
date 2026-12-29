use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_merge_pair")]
    fn vela_merge_pair(
        first: u64,
        dest: R,
        mentions: usize,
        literal: u64,
        second: u64,
        left: R,
        right: R,
        addend: u64,
    ) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_counter_update")]
    fn vela_counter_update(
        skip: Label,
        end: Label,
        dest: R,
        old: R,
        step: u64,
        x: R,
        y: R,
        target: R,
        value: R,
    ) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_masked_fold")]
    fn vela_masked_fold(
        prefix: *const u64,
        words: usize,
        limit: R,
        skip: Label,
        end: Label,
        temp: R,
        reduce: u64,
        acc: R,
        dest: R,
        input: R,
        factor: R,
    ) -> u64;
}

fn register(v: Val) -> R {
    match v {
        Reg(r) => r,
        Imm(_) => R::MAX,
    }
}

fn literal(v: Val) -> u64 {
    match v {
        Imm(n) => n,
        Reg(_) => 0,
    }
}

pub(super) fn masked(code: &[Inst], limit: R) -> bool {
    let [Branch(_, _, _, skip), prefix @ .., Bin(tmp, reduce, Reg(acc), _), Bin(dest, Mul, Reg(input), factor), Mark(end)] =
        code
    else {
        return false;
    };
    let mut ops = [0; 6];
    if prefix.len() > ops.len() / 2 {
        return false;
    }
    for (row, op) in ops.chunks_exact_mut(2).zip(prefix) {
        let Bin(r, tag, ..) = op else { return false };
        row.copy_from_slice(&[tag.bootstrap_tag(), *r as u64]);
    }
    // SAFETY: the initialized prefix is borrowed only during this call.
    unsafe {
        vela_masked_fold(
            ops.as_ptr(),
            prefix.len() * 2,
            limit,
            *skip,
            *end,
            *tmp,
            reduce.bootstrap_tag(),
            *acc,
            *dest,
            *input,
            register(*factor),
        ) == 1
    }
}

pub(super) fn counter(code: &[Inst], end: Label) -> usize {
    let [before @ .., Bin(dest, Add, old, step)] = code else {
        return 0;
    };
    let (skip, x, y, target, value) = match before {
        [.., Branch(_, x, y, skip)] => (*skip, *x, *y, R::MAX, R::MAX),
        [.., Branch(_, x, y, skip), Copy(d, v)] => (*skip, *x, *y, *d, register(*v)),
        _ => return 0,
    };
    // SAFETY: all arguments and the result are words.
    unsafe {
        vela_counter_update(
            skip,
            end,
            *dest,
            register(*old),
            literal(*step),
            register(x),
            register(y),
            target,
            value,
        )
    }
}

pub(super) fn pair(first: &Inst, second: &Inst, count: &[usize]) -> u8 {
    let (a, r, k) = match *first {
        Bin(r, Add, _, y) => (b'+', r, literal(y)),
        Bin(r, Mul, _, y) => (b'*', r, literal(y)),
        Select(r, ..) => (b'?', r, 0),
        SelectInc(r, ..) => (b'I', r, 0),
        _ => return 0,
    };
    let (b, x, y) = match *second {
        Bin(_, Add, x, y) => (b'+', x, y),
        Select(_, _, _, _, t, f) => (b'?', t, f),
        Copy(_, v) => (b'C', v, Imm(0)),
        _ => return 0,
    };
    // SAFETY: all arguments and the result are words.
    let action = unsafe {
        vela_merge_pair(
            a.into(),
            r,
            count[r],
            k,
            b.into(),
            register(x),
            register(y),
            literal(y),
        )
    };
    u8::try_from(action).expect("invalid instruction merge action")
}
