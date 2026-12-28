use super::*;

// Specialize small, nested numeric ranges. Only follow known edges. Unknown
// minimum lengths become preconditions for the whole straight-line path.
// On short inputs the original checked loop still performs the exact prefix
// of stores and raises the first trap. Keep all floating operations in order.
pub fn fixed_rows(
    ops: &[Inst],
    index: R,
    start: Val,
    stop: Val,
    end: Label,
    regs: &mut usize,
    labels: &mut usize,
) -> Option<Vec<Inst>> {
    let (Imm(start), Imm(stop)) = (start, stop) else {
        return None;
    };
    if !(2..=8).contains(&stop.checked_sub(start)?)
        || ops.len() > 256
        || !ops.iter().any(|op| matches!(op, FloatBin(..)))
        || !ops.iter().any(|op| matches!(op, Branch(..)))
    {
        return None;
    }
    let marks: BTreeMap<_, _> = ops
        .iter()
        .enumerate()
        .filter_map(|(i, op)| {
            if let Mark(l) = op {
                Some((*l, i))
            } else {
                None
            }
        })
        .collect();
    let mut next = *regs;
    let mut lengths = BTreeMap::new();
    let mut body = vec![];
    let mut fuel = 1536;
    for i in start..stop {
        // Registers preceding the index are immutable live-ins. Version
        // every temporary so later iterations cannot clobber earlier inputs.
        let mut values = BTreeMap::from([(index, Imm(i))]);
        let mut pc = 0;
        while let Some(op) = ops.get(pc) {
            if fuel == 0 || body.len() > 640 {
                return None;
            }
            fuel -= 1;
            pc += 1;
            let get = |v| match v {
                Reg(r) if r >= index => values.get(&r).copied(),
                _ => Some(v),
            };
            let d = next;
            let mut emit = |inst: Inst| {
                body.push(inst);
                Reg(fresh(&mut next))
            };
            let (r, value) = match *op {
                Mark(_) => continue,
                Jump(l) => {
                    pc = *marks.get(&l)?;
                    continue;
                }
                Branch(c, x, y, l) => {
                    match (get(x)?, get(y)?) {
                        (Imm(a), Imm(b)) => {
                            if c.fold(a, b) != 0 {
                                pc = *marks.get(&l)?;
                            }
                        }
                        (Reg(len), Imm(n)) if c == Lt && len < index => {
                            require(&mut lengths, len, n);
                        }
                        _ => return None,
                    }
                    continue;
                }
                Guard(c, x, y, why) => {
                    match (c, get(x)?, get(y)?) {
                        (Ge, Imm(k), Reg(len))
                            if len < index && why.why == "array index out of bounds" =>
                        {
                            require(&mut lengths, len, k.checked_add(1)?);
                        }
                        (_, a, b) => body.push(Guard(c, a, b, why)),
                    }
                    continue;
                }
                StoreWord(p, k, v) => {
                    body.push(StoreWord(get(p)?, get(k)?, get(v)?));
                    continue;
                }
                LoadWord(r, p, k) => (r, emit(LoadWord(d, get(p)?, get(k)?))),
                Copy(r, x) => (r, get(x)?),
                Bin(r, c, x, y) => {
                    let v = match (get(x)?, get(y)?) {
                        // Retain the checked dynamic path for a zero divisor.
                        (_, Imm(0)) if matches!(c, Div | SDiv | Rem | SRem) => return None,
                        (Imm(a), Imm(b)) if !matches!(c, Div | SDiv | Rem | SRem) => {
                            Imm(c.fold(a, b))
                        }
                        (a, b) => emit(Bin(d, c, a, b)),
                    };
                    (r, v)
                }
                Madd(r, a, b, c) => (r, emit(Madd(d, get(a)?, get(b)?, get(c)?))),
                FloatBin(r, c, x, y) => (r, emit(FloatBin(d, c, get(x)?, get(y)?))),
                Sqrt(r, x) => (r, emit(Sqrt(d, get(x)?))),
                _ => return None,
            };
            if r <= index {
                return None;
            }
            values.insert(r, value);
        }
    }
    if lengths.is_empty() {
        return None;
    }
    let slow = fresh(labels);
    let mut out: Vec<_> = lengths
        .into_iter()
        .map(|(r, n)| Branch(Lt, Reg(r), Imm(n), slow))
        .collect();
    out.extend(pairs::pack(&body).unwrap_or(body));
    out.push(Jump(end));
    out.push(Mark(slow));
    *regs = next;
    Some(out)
}

fn require(lengths: &mut BTreeMap<R, u64>, r: R, n: u64) {
    let cap = lengths.entry(r).or_default();
    *cap = (*cap).max(n);
}

// A repeated fixed-range traversal consists of the checked length prelude,
// the private versioned fast body, and its original scalar fallback. The
// caller has ruled out exits and uses of the outer index. Only bypass the
// slow loop when success jumps directly to the end of the outer body.
pub fn repeat_fixed(ops: &[Inst], local: R, steps: Val, end: Label) -> Option<Inst> {
    let [Branch(Ge, Imm(a), Imm(b), inner), Branch(Lt, Reg(len), Imm(words), slow), rest @ .., Mark(last)] =
        ops
    else {
        return None;
    };
    if a >= b || inner != last || *len >= local || *words > 4096 {
        return None;
    }
    let split = rest.windows(2).position(
        |pair| matches!(pair, [Jump(to), Mark(fallback)] if to == inner && fallback == slow),
    )?;
    let body = &rest[..split];
    if !body.iter().any(|op| matches!(op, FloatPair(..))) {
        return None;
    }
    let mut inputs = BTreeSet::new();
    for op in body {
        op.visit(|r| {
            if r < local {
                inputs.insert(r);
            }
        });
    }
    Some(FloatRepeat {
        inputs: inputs.into_iter().collect(),
        local,
        steps,
        len: *len,
        words: *words,
        body: body.to_vec(),
        end,
    })
}
