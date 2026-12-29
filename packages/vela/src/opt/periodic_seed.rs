use super::*;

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
pub(super) fn plan(body: &[Inst], index: R) -> Option<(R, u32)> {
    let first_local = index + 1;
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
