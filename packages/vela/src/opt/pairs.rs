// Superword parallelism on the private, versioned temporaries of fixed.rs.
// Start at adjacent stores, walk backwards through pairs of aligned expression
// trees and require every scalar use of either lane to be accounted for.
use super::*;

fn address(v: Val, k: Val, offsets: &BTreeMap<R, (R, u64)>) -> Option<(R, u64)> {
    let (Reg(r), Imm(slot)) = (v, k) else {
        return None;
    };
    let (base, offset) = offsets.get(&r).copied().unwrap_or((r, 0));
    let slot = offset.checked_add(slot)?;
    (slot <= 4095).then_some((base, slot))
}

// Canonicalize constant-offset row cursors. Reject multiple bases, dynamic
// offsets and non-arithmetic effects so alias checks are exact.
fn flatten(body: &[Inst]) -> Option<Vec<Inst>> {
    let mut offsets = BTreeMap::new();
    let mut bases = BTreeSet::new();
    let mut output = vec![];
    for op in body {
        output.push(match *op {
            Madd(d, Imm(i), Imm(bytes), Reg(base)) if bytes % 8 == 0 => {
                offsets.insert(
                    d,
                    address(Reg(base), Imm(i.checked_mul(bytes)? / 8), &offsets)?,
                );
                continue;
            }
            Bin(d, Add, Reg(r), Imm(bytes)) if offsets.contains_key(&r) && bytes % 8 == 0 => {
                offsets.insert(d, address(Reg(r), Imm(bytes / 8), &offsets)?);
                continue;
            }
            LoadWord(d, base, k) => {
                let (p, j) = address(base, k, &offsets)?;
                bases.insert(p);
                LoadWord(d, Reg(p), Imm(j))
            }
            StoreWord(base, k, x) => {
                let (p, j) = address(base, k, &offsets)?;
                bases.insert(p);
                StoreWord(Reg(p), Imm(j), x)
            }
            FloatBin(..) | Sqrt(..) | Guard(..) | Bin(_, And, ..) => op.clone(),
            _ => return None,
        });
    }
    // Even an unused cursor must never have a surviving non-address user.
    if bases.len() != 1 {
        return None;
    }
    let mut ok = true;
    for op in &output {
        op.visit(|r| ok &= !offsets.contains_key(&r));
    }
    ok.then_some(output)
}

#[derive(Default, Clone)]
struct Plan {
    // Program counters of low and high lane definitions, including stores.
    linked: BTreeMap<usize, usize>,
    skip: BTreeSet<usize>,
}

// A paired operation is issued at its low lane's original position. We can
// move a load or store earlier only when the final access order for each
// address is unchanged. No operation crosses a guard.
fn pair(
    block: &[Inst],
    defs: &BTreeMap<R, usize>,
    plan: &mut Plan,
    a: usize,
    b: usize,
) -> Option<()> {
    if let Some(&j) = plan.linked.get(&a) {
        return (j == b).then_some(());
    }
    if a >= b
        || b - a > 16
        || plan.skip.contains(&a)
        || plan.linked.contains_key(&b)
        || !plan.skip.insert(b)
    {
        return None;
    }
    plan.linked.insert(a, b);
    let span = &block[a + 1..b];
    if span.iter().any(|op| matches!(op, Guard(..))) {
        return None;
    }
    let mut link = |x: Val, y: Val| {
        let (Reg(l), Reg(h)) = (x, y) else {
            return None;
        };
        pair(block, defs, plan, *defs.get(&l)?, *defs.get(&h)?)
    };
    match (&block[a], &block[b]) {
        (LoadWord(_, _, Imm(i)), LoadWord(_, _, Imm(j))) if adjacent(*i, *j) => Some(()),
        (StoreWord(_, Imm(i), x), StoreWord(_, Imm(j), y)) if adjacent(*i, *j) => link(*x, *y),
        (FloatBin(_, op @ (Add | Sub | Mul), x, y), FloatBin(_, other, u, v)) if op == other => {
            if *op == Mul && x == u {
                return link(*y, *v);
            }
            if *op == Mul && y == v {
                return link(*x, *u);
            }
            link(*x, *u)?;
            link(*y, *v)
        }
        _ => None,
    }
}

fn adjacent(i: u64, j: u64) -> bool {
    j == i + 1 && (i % 2 == 0 || i <= 31)
}

// The flattened block is straight-line, uses a single checked base and
// constant word offsets, and names each intermediate exactly once. Reuse
// the last value stored to a slot, retaining stores in case of later traps.
fn forward(ops: &[Inst]) -> Option<Vec<Inst>> {
    let mut words = BTreeMap::new();
    let mut aliases = BTreeMap::new();
    let mut out = Vec::new();
    for op in ops {
        let get = |v| match v {
            Reg(r) => aliases.get(&r).copied().unwrap_or(v),
            _ => v,
        };
        out.push(match *op {
            LoadWord(r, _, Imm(k)) => {
                if let Some(&v) = words.get(&k) {
                    aliases.insert(r, v);
                    continue;
                }
                op.clone()
            }
            StoreWord(p, Imm(k), v) => {
                let value = get(v);
                words.insert(k, value);
                StoreWord(p, Imm(k), value)
            }
            FloatBin(d, c, x, y) => FloatBin(d, c, get(x), get(y)),
            Bin(d, c, x, y) => Bin(d, c, get(x), get(y)),
            Guard(c, x, y, e) => Guard(c, get(x), get(y), e),
            Sqrt(d, x) => Sqrt(d, get(x)),
            _ => return None,
        });
    }
    (!aliases.is_empty()).then_some(out)
}

pub fn pack(body: &[Inst]) -> Option<Vec<Inst>> {
    let ops = flatten(body)?;
    // A longer live range can exceed available vectors or mix scalar
    // and packed uses. In that case retain the original checked plan.
    forward(&ops)
        .and_then(|v| plan_pairs(&v))
        .or_else(|| plan_pairs(&ops))
}

fn plan_pairs(ops: &[Inst]) -> Option<Vec<Inst>> {
    let mut defs = BTreeMap::new();
    let mut plan = Plan::default();
    let mut prev = None;
    for (pc, op) in ops.iter().enumerate() {
        match *op {
            LoadWord(r, ..) | FloatBin(r, ..) => {
                defs.insert(r, pc);
            }
            StoreWord(..) => {
                if let Some(first) = prev {
                    let mut candidate = plan.clone();
                    if pair(ops, &defs, &mut candidate, first, pc).is_some() {
                        plan = candidate;
                        prev = None;
                        continue;
                    }
                }
                prev = Some(pc);
            }
            _ => {}
        }
    }
    if plan.linked.len() < 3 {
        return None;
    }
    // A horizontal sum of two independent trees can consume a pair without
    // changing reduction order. Include their producers when possible.
    for op in ops {
        if let FloatBin(_, Add, Reg(x), Reg(y)) = op {
            if let (Some(&a), Some(&b)) = (defs.get(x), defs.get(y)) {
                let mut candidate = plan.clone();
                if pair(ops, &defs, &mut candidate, a, b).is_some() {
                    plan = candidate;
                }
            }
        }
    }
    // Every access to a given slot must remain in source order. The high
    // lane of a packed operation now executes at the low lane's position.
    let moved: BTreeMap<_, _> = plan.linked.iter().map(|(&a, &b)| (b, a)).collect();
    let mut last = BTreeMap::new();
    for (pc, op) in ops.iter().enumerate() {
        if let LoadWord(_, _, Imm(k)) | StoreWord(_, Imm(k), _) = *op {
            let at = moved.get(&pc).copied().unwrap_or(pc);
            if last.insert(k, at).is_some_and(|prev| prev >= at) {
                return None;
            }
        }
    }
    emit(ops, &plan)
}

// Prefer v2..v7. If a forwarded value remains live, reserve additional
// volatile homes from the upper end of the scalar pool. A paired definition
// can reuse its last input's slot.
fn emit(ops: &[Inst], plan: &Plan) -> Option<Vec<Inst>> {
    let mut last = BTreeMap::new();
    let mut mates = BTreeMap::new();
    let mut paired = BTreeSet::new();
    for (pc, op) in ops.iter().enumerate() {
        op.visit(|r| {
            last.insert(r, pc);
        });
        if let Some(&j) = plan.linked.get(&pc) {
            match (op.clone(), &ops[j]) {
                (FloatBin(d, ..), FloatBin(h, ..)) | (LoadWord(d, ..), LoadWord(h, ..)) => {
                    mates.insert(d, *h);
                    paired.extend([d, *h]);
                }
                _ => {}
            }
        }
    }
    let mut slots = BTreeMap::new();
    const POOL: [u8; 12] = [2, 3, 4, 5, 6, 7, 31, 30, 29, 28, 27, 26];
    let mut ends = [0; POOL.len()];
    let mut out = vec![];
    for (pc, op) in ops.iter().enumerate() {
        if plan.skip.contains(&pc) {
            continue;
        }
        let slot = |v: Val| {
            let Reg(r) = v else { return None };
            slots.get(&r).copied()
        };
        let single = |v: Val| !matches!(v, Reg(r) if paired.contains(&r));
        if let Some(&j) = plan.linked.get(&pc) {
            let d = match *op {
                LoadWord(d, ..) | FloatBin(d, ..) => d,
                StoreWord(Reg(base), Imm(i), x) => {
                    out.push(FloatPair(Pair::Store(base, i, slot(x)?)));
                    continue;
                }
                _ => return None,
            };
            let pos = ends.iter().position(|&end| end <= pc)?;
            let q = POOL[pos];
            ends[pos] = last[&d];
            let inst = match (op, &ops[j]) {
                (LoadWord(_, Reg(base), Imm(i)), _) => Pair::Load(q, *base, *i),
                (FloatBin(_, Mul, x, y), FloatBin(_, _, u, _)) if x == u && single(*x) => {
                    Pair::Scale(q, slot(*y)?, *x, true)
                }
                (FloatBin(_, Mul, x, y), FloatBin(_, _, _, v)) if y == v && single(*y) => {
                    Pair::Scale(q, slot(*x)?, *y, false)
                }
                (FloatBin(_, c, x, y), FloatBin(_, _, u, v)) if x != u && y != v => {
                    Pair::Arithmetic(q, *c, slot(*x)?, slot(*y)?)
                }
                _ => return None,
            };
            slots.insert(d, q);
            out.push(FloatPair(inst));
        } else {
            if let FloatBin(d, Add, Reg(x), Reg(y)) = *op {
                if mates.get(&x) == Some(&y) {
                    out.push(FloatPair(Pair::Sum(d, slot(Reg(x))?)));
                    continue;
                }
            }
            let mut ok = true;
            op.visit(|r| ok &= !paired.contains(&r));
            if !ok {
                return None;
            }
            out.push(op.clone());
        }
    }
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    // Adjacent independent products, with room for an intervening operation.
    fn updates() -> Vec<Inst> {
        vec![
            LoadWord(2, Reg(0), Imm(0)),
            FloatBin(3, Mul, Reg(2), Reg(1)),
            StoreWord(Reg(0), Imm(0), Reg(3)),
            LoadWord(4, Reg(0), Imm(1)),
            FloatBin(5, Mul, Reg(4), Reg(1)),
            StoreWord(Reg(0), Imm(1), Reg(5)),
        ]
    }

    #[test]
    fn forward_latest_store_without_dropping_guards() {
        let ops = [
            StoreWord(Reg(0), Imm(0), Reg(1)),
            LoadWord(2, Reg(0), Imm(0)),
            StoreWord(Reg(0), Imm(0), Imm(17)),
            LoadWord(3, Reg(0), Imm(0)),
            Guard(Eq, Reg(2), Reg(3), "fault".into()),
            StoreWord(Reg(0), Imm(1), Reg(2)),
            LoadWord(4, Reg(0), Imm(1)),
            FloatBin(5, Add, Reg(3), Reg(4)),
        ];
        let reduced = forward(&flatten(&ops).unwrap()).unwrap();
        assert!(matches!(
            reduced[..],
            [
                StoreWord(_, _, Reg(1)),
                StoreWord(_, _, Imm(17)),
                Guard(Eq, Reg(1), Imm(17), Fault { why: "fault", .. }),
                StoreWord(_, _, Reg(1)),
                FloatBin(5, Add, Imm(17), Reg(1))
            ]
        ));
    }

    #[test]
    fn folded_reload_cannot_turn_a_vector_into_a_scalar() {
        let mut ops = updates();
        ops.push(LoadWord(6, Reg(0), Imm(0)));
        ops.push(Sqrt(7, Reg(6)));
        // A scalar use of just one lane forces the original reload.
        let packed = pack(&ops).unwrap();
        assert!(matches!(
            packed[3..],
            [LoadWord(6, Reg(0), Imm(0)), Sqrt(7, Reg(6))]
        ));
    }

    #[test]
    fn pair_preconditions() {
        let ops = updates();
        assert_eq!(pack(&ops).unwrap().len(), 3);
        for extra in [
            Guard(Eq, Reg(1), Imm(0), "fault".into()), // possible trap
            StoreWord(Reg(0), Imm(1), Reg(1)),  // clobber of second input
            LoadWord(6, Reg(0), Imm(1)),        // observation of second input
            LoadWord(6, Reg(8), Imm(0)),        // unknown alias
            FloatBin(6, Mul, Reg(3), Reg(1)),   // scalar consumer
        ] {
            let mut changed = ops.clone();
            changed.insert(3, extra);
            assert!(pack(&changed).is_none());
        }
    }
}
