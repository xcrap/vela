use super::*;

// All four planners use the five-word memory instruction encoding. This
// subset requires unsigned >= guards. The original Fault stays in Rust.
fn rows(ops: &[Inst], out: &mut [[u64; 5]]) -> Option<usize> {
    if ops.len() > out.len() || ops.iter().any(|op| matches!(op, Guard(c, ..) if *c != Ge)) {
        return None;
    }
    loops::encode(ops, out)
}

fn operand(value: Val) -> (u64, u64) {
    match value {
        Imm(n) => (n, 1),
        Reg(r) => (r as u64, 0),
    }
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_buffer_sum")]
    fn vela_buffer_sum(
        ops: *const u64,
        words: usize,
        index: R,
        stop: u64,
        literal: u64,
        base: u64,
        kind: u64,
    ) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_byte_span")]
    fn vela_byte_span(ops: *const u64, words: usize, index: R, start: R, stop: R) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_progression")]
    fn vela_progression(ops: *const u64, words: usize, index: R, base: u64, literal: u64) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_word_zip")]
    fn vela_word_zip(ops: *const u64, words: usize, index: R) -> u64;
}

pub fn buffer_sum(ops: &[Inst], index: R, stop: Val, iter: Option<Val>) -> Option<Inst> {
    let mut buffer = [[0; 5]; 4];
    let words = rows(ops, &mut buffer)?;
    let (end, literal) = operand(stop);
    let (base, kind) = iter.map_or((0, 0), |v| {
        let (n, k) = operand(v);
        (n, k + 1)
    });
    // SAFETY: the initialized prefix spans exactly words u64s. Vela only reads it.
    let plan = unsafe {
        vela_buffer_sum(
            buffer.as_ptr().cast(),
            words,
            index,
            end,
            literal,
            base,
            kind,
        )
    };
    let symbol = match u8::try_from(plan).expect("invalid buffer reduction") {
        0 => return None,
        b'B' => "vx_sum_bytes",
        b'W' => "vx_sum_words",
        b'P' => "vx_sum_bits",
        _ => unreachable!("invalid buffer reduction"),
    };
    let read = usize::from(matches!(ops[0], Guard(..)));
    let (Load(_, base, _) | LoadWord(_, base, _)) = ops[read] else {
        unreachable!()
    };
    let Bin(dst, ..) = *ops.last()? else {
        unreachable!()
    };
    Some(Call(Some(dst), symbol.into(), vec![base, stop, Reg(dst)]))
}

pub fn byte_span(ops: &[Inst], index: R, start: Val, stop: Val) -> Option<(Val, Val, R, Fault)> {
    let [Guard(_, _, len, why), Load(_, base, _), Bin(acc, ..)] = *ops else {
        return None;
    };
    let register = |v| if let Reg(r) = v { r } else { R::MAX };
    let mut buffer = [[0; 5]; 3];
    let words = rows(ops, &mut buffer)?;
    // SAFETY: buffer lives for this call and contains exactly three rows.
    let ok = unsafe {
        vela_byte_span(
            buffer.as_ptr().cast(),
            words,
            index,
            register(start),
            register(stop),
        )
    };
    (ok != 0).then_some((base, len, acc, why))
}

pub fn progression(ops: &[Inst], index: R, base: Val, len: Val) -> Option<Inst> {
    let [Bin(_, _, _, a), Bin(state, _, _, b), Bin(_, _, _, shift), Bin(_, _, _, mask), _] = *ops
    else {
        return None;
    };
    let (address, literal) = operand(base);
    let mut buffer = [[0; 5]; 5];
    let words = rows(ops, &mut buffer)?;
    // SAFETY: five initialized rows borrowed only until the planner returns.
    let ok = unsafe { vela_progression(buffer.as_ptr().cast(), words, index, address, literal) };
    (ok != 0).then(|| {
        Call(
            Some(state),
            "vx_byte_progression".into(),
            vec![base, len, Reg(state), a, b, shift, mask],
        )
    })
}

pub(super) fn zip_helper(ops: &[Inst], index: R) -> Option<&'static str> {
    if ops.len() != 7 {
        return None;
    }
    let mut buffer = [[0; 5]; 7];
    let words = rows(ops, &mut buffer)?;
    // SAFETY: seven initialized rows borrowed only for this call.
    let plan = unsafe { vela_word_zip(buffer.as_ptr().cast(), words, index) };
    match u8::try_from(plan).expect("invalid pairwise operation") {
        0 => None,
        b'&' => Some("vx_words_and"),
        b'|' => Some("vx_words_or"),
        b'^' => Some("vx_words_xor"),
        b'+' => Some("vx_words_add"),
        b'-' => Some("vx_words_sub"),
        _ => unreachable!("invalid pairwise operation"),
    }
}
