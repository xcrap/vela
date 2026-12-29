// Fuse a pairwise operation into the immediately following count of set
// bits when the output is a fresh, private array that dies at that count.
// Keep allocation and all three bounds checks, including the original loop
// for short inputs. The fast edge alone bypasses the intermediate stores.
use super::*;

struct Fusion {
    release: usize,
    reduction: Inst,
    scratch: Option<(R, R)>,
}

fn candidate(code: &[Inst], at: usize) -> Option<Fusion> {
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
    // The fresh destination cannot escape between allocation and this
    // loop. Neither input may read it: in particular, c[i] = a[i] ^ c[i]
    // observes the initial zeros. The slow loop writes every element before
    // reducing it or stops at the original bounds fault. For an empty array
    // the reduction reads nothing. Keep calloc unless the byte count is safe.
    let max = isize::MAX as u64 / 8;
    let bounded = match n {
        Imm(words) => *words <= max,
        Reg(_) => matches!(
            at.checked_sub(9).and_then(|i| code.get(i)),
            Some(Guard(Gt, value, Imm(cap), _)) if value == n && *cap <= max
        ),
    };
    Some(Fusion {
        release: exit + 3,
        reduction: Call(
            Some(*total),
            fused.into(),
            vec![*a, *b, *words, Imm(*start)],
        ),
        scratch: (bounded && a != base && b != base).then_some((*size, *ptr)),
    })
}

pub fn fuse(code: &mut Vec<Inst>, labels: &mut usize) {
    for at in (0..code.len()).rev() {
        if !matches!(&code[at], Call(None, name, _) if name.starts_with("vx_words_")) {
            continue;
        }
        if let Some(plan) = candidate(code, at) {
            let done = fresh(labels);
            code[at] = plan.reduction;
            code[at + 1] = Jump(done);
            code.insert(plan.release, Mark(done));
            if let Some((size, ptr)) = plan.scratch {
                // Reuse the private allocation temporary. Its select still
                // reserves one word for an empty array. Preserve both the
                // null guard and the free, even when no storage is touched.
                let alloc = at - 6;
                code[alloc] = Call(Some(ptr), "malloc".into(), vec![Reg(size)]);
                code.insert(alloc, Bin(size, Mul, Reg(size), Imm(8)));
            }
        }
    }
}
