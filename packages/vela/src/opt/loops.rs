use super::*;

// Combine blocks of 64 iterations for index-independent linear recurrences.
// Each assignment is an affine form over the *original* state plus a constant.
// Composition is matrix multiplication modulo 2^64. Only +, -, copying, and
// multiplication by constants are admitted. Everything else uses the scalar loop.
pub fn batch_affine(
    code: &mut Vec<Inst>,
    body: &[Inst],
    limit: R,
    count: R,
    regs: &mut usize,
    labels: &mut usize,
    end: Label,
) {
    if body.is_empty() || body.len() > 20 {
        return;
    }
    let mut state = BTreeSet::new();
    for ins in body {
        ins.visit(|r| {
            if r < limit {
                state.insert(r);
            }
        })
    }
    if state.is_empty() || state.len() > 3 {
        return;
    }
    let dim = state.len() + 1;
    let mut forms = BTreeMap::new();
    for (i, &r) in state.iter().enumerate() {
        let mut v = vec![0u64; dim];
        v[i] = 1;
        forms.insert(r, v);
    }
    let mut changed = BTreeSet::new();
    for ins in body {
        let form = |v| match v {
            Reg(r) => forms.get(&r).cloned(),
            Imm(n) => {
                let mut f = vec![0; dim];
                f[dim - 1] = n;
                Some(f)
            }
        };
        let (r, f) = match *ins {
            Copy(d, a) => {
                let Some(f) = form(a) else { return };
                (d, f)
            }
            Bin(d, o @ (Add | Sub), a, b) => {
                let (Some(a), Some(b)) = (form(a), form(b)) else {
                    return;
                };
                (d, a.into_iter().zip(b).map(|(x, y)| o.fold(x, y)).collect())
            }
            Bin(d, Mul, a, Imm(k)) | Bin(d, Mul, Imm(k), a) => {
                let Some(f) = form(a) else { return };
                (d, f.into_iter().map(|x| x.wrapping_mul(k)).collect())
            }
            _ => return,
        };
        forms.insert(r, f);
        if r < limit {
            changed.insert(r);
        }
    }
    if changed.is_empty() {
        return;
    }
    let mut m: Vec<_> = state.iter().map(|r| forms[r].clone()).collect();
    let mut one = vec![0; dim];
    one[dim - 1] = 1;
    m.push(one);
    for _ in 0..6 {
        let mut square = vec![vec![0u64; dim]; dim];
        for i in 0..dim {
            for j in 0..dim {
                for k in 0..dim {
                    square[i][j] = square[i][j].wrapping_add(m[i][k].wrapping_mul(m[k][j]));
                }
            }
        }
        m = square;
    }
    let tail = fresh(labels);
    let top = fresh(labels);
    code.push(Branch(Lt, Reg(count), Imm(64), tail));
    let mut constants = BTreeMap::new();
    let mut product = Vec::new();
    let mut copies = Vec::new();
    for (&dst, row) in state.iter().zip(&m) {
        if !changed.contains(&dst) {
            continue;
        }
        let offset = row[dim - 1];
        let mut acc = if offset == 0 {
            Imm(0)
        } else {
            *constants.entry(offset).or_insert_with(|| {
                let r = fresh(regs);
                code.push(Copy(r, Imm(offset)));
                Reg(r)
            })
        };
        for (&src, &weight) in state.iter().zip(row) {
            if weight == 0 {
                continue;
            }
            let k = *constants.entry(weight).or_insert_with(|| {
                let r = fresh(regs);
                code.push(Copy(r, Imm(weight)));
                Reg(r)
            });
            let r = fresh(regs);
            if acc == Imm(0) {
                product.push(Bin(r, Mul, Reg(src), k))
            } else {
                product.push(Madd(r, Reg(src), k, acc))
            }
            acc = Reg(r);
        }
        // Even a pure constant or an identity must see the old state.
        copies.push(Copy(dst, acc));
    }
    code.push(Mark(top));
    code.extend(product);
    code.extend(copies);
    code.push(Bin(count, Sub, Reg(count), Imm(64)));
    code.push(Branch(Ge, Reg(count), Imm(64), top));
    code.push(Branch(Eq, Reg(count), Imm(0), end));
    code.push(Mark(tail));
}

// Recognize a pure sum of a periodic function of the range index. Track how
// many low index bits can affect each intermediate. Before a mask, only
// operations preserving low-bit congruence (e.g. wrapping multiplication) may
// depend on the full index. Once bounded, any pure arithmetic preserves the
// period. Effects, potentially trapping instructions, and other loop-carried
// changes all disqualify a loop.
#[derive(Clone, Copy)]
enum Dependence {
    Fixed,
    Full,
    Low(u32),
}
impl Dependence {
    fn union(self, other: Self) -> Self {
        use Dependence::*;
        match (self, other) {
            (Fixed, x) | (x, Fixed) => x,
            (Low(a), Low(b)) => Low(a.max(b)),
            _ => Full,
        }
    }
}
fn periodic_sum(body: &[Inst], index: R, first_local: R) -> Option<(R, u32)> {
    use Dependence::*;
    let (last, ops) = body.split_last()?;
    let Bin(sum, Add, a, b) = *last else {
        return None;
    };
    if sum >= first_local || sum == index {
        return None;
    }
    let term = if a == Reg(sum) {
        b
    } else if b == Reg(sum) {
        a
    } else {
        return None;
    };
    let mut vars = BTreeMap::new();
    vars.insert(index, Full);
    for inst in ops {
        let mut reads_sum = false;
        inst.visit(|r| reads_sum |= r == sum);
        if reads_sum {
            return None;
        }
        let input = |val| match val {
            Reg(r) => vars.get(&r).copied().unwrap_or(Fixed),
            Imm(_) => Fixed,
        };
        let (r, dep) = match *inst {
            Copy(d, v) => (d, input(v)),
            Bin(d, o, x, y) => {
                // A previously bounded operand may have shifted high index
                // bits down. A later mask on the mixed expression cannot
                // discard that dependence, so leave this loop untouched.
                let (left, right) = (input(x), input(y));
                if matches!((left, right), (Full, Low(_)) | (Low(_), Full)) {
                    return None;
                }
                let mut dep = left.union(right);
                if matches!(dep, Full) {
                    if !matches!(o, Add | Sub | Mul | And | Or | Xor) {
                        return None;
                    }
                    if o == And {
                        if let Imm(mask) = y {
                            dep = Low(64 - mask.leading_zeros())
                        }
                    }
                }
                (d, dep)
            }
            Select(d, _, x, y, t, f) => {
                let dep = input(x).union(input(y)).union(input(t)).union(input(f));
                if matches!(dep, Full) {
                    return None;
                }
                (d, dep)
            }
            _ => return None,
        };
        if r < first_local {
            return None;
        }
        vars.insert(r, dep);
    }
    let Reg(r) = term else { return None };
    let Low(bits) = *vars.get(&r)? else {
        return None;
    };
    (bits <= 20).then_some((sum, bits))
}
pub fn sum_cycles(
    code: &mut Vec<Inst>,
    body: &[Inst],
    index: R,
    bound: Val,
    regs: &mut usize,
    labels: &mut usize,
    end: Label,
) -> bool {
    let Some((sum, bits)) = periodic_sum(body, index, index + 1) else {
        return false;
    };
    let period = 1u64 << bits;
    let start = fresh(regs);
    let whole = fresh(regs);
    let extra = fresh(regs);
    let loop_head = fresh(labels);
    let tail = fresh(labels);
    let remainder = fresh(labels);
    code.push(Copy(start, Reg(sum)));
    code.push(Bin(whole, Shr, bound, Imm(bits as u64)));
    code.push(Bin(extra, And, bound, Imm(period - 1)));
    code.push(Branch(Eq, Reg(whole), Imm(0), tail));
    code.push(Copy(index, Imm(0)));
    code.push(Mark(loop_head));
    code.extend_from_slice(body);
    code.push(Bin(index, Add, Reg(index), Imm(1)));
    code.push(Branch(Lt, Reg(index), Imm(period), loop_head));
    code.push(Bin(sum, Sub, Reg(sum), Reg(start)));
    code.push(Madd(sum, Reg(sum), Reg(whole), Reg(start)));
    code.push(Mark(tail));
    code.push(Branch(Eq, Reg(extra), Imm(0), end));
    code.push(Copy(index, Imm(0)));
    code.push(Mark(remainder));
    code.extend_from_slice(body);
    code.push(Bin(index, Add, Reg(index), Imm(1)));
    code.push(Branch(Lt, Reg(index), Reg(extra), remainder));
    true
}

// Shorten the dependency chain of a multiply-add induction variable followed
// by ordered reads and writes. Derive multiple transitions from one snapshot.
// Keep every access, guard, and store in source order. The scalar tail handles
// short counts and non-multiples. Other loop-carried scalar writes are OK
// only when they leave the induction variable and its temporary untouched.
pub fn unroll_induction(
    code: &mut Vec<Inst>,
    body: &[Inst],
    index: R,
    bound: Option<Val>,
    limit: R,
    regs: &mut usize,
    labels: &mut usize,
    end: Label,
) {
    let [Bin(t, Mul, Reg(state), Imm(k)), Bin(d, Add, Reg(arg), Imm(b)), rest @ ..] = body else {
        return;
    };
    if state != d || t != arg || *t < limit || *state >= limit || rest.is_empty() || rest.len() > 24
    {
        return;
    }
    if *state == index {
        return;
    }
    let mut memory = false;
    for inst in rest {
        let mut used = false;
        inst.visit(|r| used |= r == *t);
        if used {
            return;
        }
        match inst {
            Load(r, ..) | LoadWord(r, ..) if r != state && *r != index => memory = true,
            Store(..) | StoreWord(..) => memory = true,
            Bin(r, ..) | Copy(r, ..) if r != state && *r != index => {}
            Guard(..) => {}
            _ => return,
        }
    }
    if !memory {
        return;
    }
    // When the source reads its index, preserve that register and advance
    // it after every lane. The captured upper bound cannot change in the
    // body. The caller has already checked that the range is nonempty.
    // Two lanes leave room for a live index and its bound without
    // spilling the memory operands and the affine coefficients.
    let lanes = if bound.is_some() { 2 } else { 4 };
    let count = if let Some(stop) = bound {
        let remaining = fresh(regs);
        code.push(Bin(remaining, Sub, stop, Reg(index)));
        remaining
    } else {
        index
    };
    let head = fresh(labels);
    let tail = fresh(labels);
    let original = fresh(regs);
    code.push(Branch(Lt, Reg(count), Imm(lanes), tail));
    let mut a = 1u64;
    let mut c = 0u64;
    let mut out = vec![];
    for _ in 0..lanes {
        a = a.wrapping_mul(*k);
        c = c.wrapping_mul(*k).wrapping_add(*b);
        let mul = fresh(regs);
        let add = fresh(regs);
        code.push(Copy(mul, Imm(a)));
        code.push(Copy(add, Imm(c)));
        out.push(Madd(*state, Reg(original), Reg(mul), Reg(add)));
        // Each unrolled lane has fresh temporaries. Outer registers remain
        // shared, just as when control jumps back for the next iteration.
        let mut lane = BTreeMap::new();
        for op in rest {
            op.visit(|r| {
                if r >= limit {
                    lane.entry(r).or_insert_with(|| fresh(regs));
                }
            });
        }
        let reg = |r| lane.get(&r).copied().unwrap_or(r);
        let val = |v| if let Reg(r) = v { Reg(reg(r)) } else { v };
        out.extend(rest.iter().map(|ins| match *ins {
            Bin(r, o, a, b) => Bin(reg(r), o, val(a), val(b)),
            Copy(r, a) => Copy(reg(r), val(a)),
            Load(r, a, b) => Load(reg(r), val(a), val(b)),
            LoadWord(r, a, b) => LoadWord(reg(r), val(a), val(b)),
            StoreWord(a, b, c) => StoreWord(val(a), val(b), val(c)),
            Store(a, b, c) => Store(val(a), val(b), val(c)),
            Guard(o, a, b, msg) => Guard(o, val(a), val(b), msg),
            _ => unreachable!(),
        }));
        if bound.is_some() {
            out.push(Bin(index, Add, Reg(index), Imm(1)));
        }
    }
    code.push(Mark(head));
    code.push(Copy(original, Reg(*state)));
    code.extend(out);
    code.push(Bin(count, Sub, Reg(count), Imm(lanes)));
    code.push(Branch(Ge, Reg(count), Imm(lanes), head));
    code.push(Branch(Eq, Reg(count), Imm(0), end));
    code.push(Mark(tail));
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
