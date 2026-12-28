// Fuse a pairwise operation into the immediately following count of set
// bits when the output is a fresh, private array that dies at that count.
// Keep allocation and all three bounds checks, including the original loop
// for short inputs. The fast edge alone bypasses the intermediate stores.
use super::*;

fn candidate(code: &[Inst], at: usize) -> Option<(usize, Inst)> {
    let head = code.get(at.checked_sub(8)?..at + 3)?;
    let [Copy(length, n), Select(size, Eq, count, Imm(0), Imm(1), default)] = &head[..2] else {
        return None;
    };
    let [Call(Some(ptr), allocator, shape), Guard(Eq, allocation, Imm(0), _)] = &head[2..4] else {
        return None;
    };
    let [Branch(Ge, Imm(0), steps, end), Branch(Gt, limit, extent, slow)] = &head[4..6] else {
        return None;
    };
    let [Branch(Gt, left, _, first), Branch(Gt, right, _, second)] = &head[6..8] else {
        return None;
    };
    let [Call(None, zip, operands), Jump(join), Mark(fallback)] = &head[8..] else {
        return None;
    };
    let [base, a, b, words] = operands.as_slice() else {
        return None;
    };
    if allocator != "calloc"
        || shape != &[Reg(*size), Imm(8)]
        || *base != Reg(*ptr)
        || base != allocation
        || *extent != Reg(*length)
        || [count, default, steps, limit, left, right, words] != [n; 7]
        || end != join
        || [first, second, fallback] != [slow; 3]
    {
        return None;
    }
    let fused = match zip.as_str() {
        "vx_words_and" => "vx_bits_and",
        "vx_words_or" => "vx_bits_or",
        "vx_words_xor" => "vx_bits_xor",
        _ => return None,
    };
    let exit = at
        + code[at..]
            .iter()
            .position(|op| matches!(op, Mark(l) if l==join))?;
    let [Copy(seed, Imm(start)), Call(Some(total), sum, args), Call(None, release, storage)] =
        code.get(exit + 1..exit + 4)?
    else {
        return None;
    };
    if total != seed
        || sum != "vx_sum_bits"
        || args != &[*base, *extent, Reg(*seed)]
        || release != "free"
        || storage != &[*base]
    {
        return None;
    }
    Some((
        exit + 3,
        Call(
            Some(*total),
            fused.into(),
            vec![*a, *b, *words, Imm(*start)],
        ),
    ))
}

pub fn fuse(code: &mut Vec<Inst>, labels: &mut usize) {
    for at in (0..code.len()).rev() {
        if !matches!(&code[at], Call(None, name, _) if name.starts_with("vx_words_")) {
            continue;
        }
        if let Some((free, replacement)) = candidate(code, at) {
            let done = fresh(labels);
            code[at] = replacement;
            code[at + 1] = Jump(done);
            code.insert(free, Mark(done));
        }
    }
}
