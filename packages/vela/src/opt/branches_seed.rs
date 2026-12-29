use super::*;

// Small, side-effect-free diamonds can use conditional selects. Never speculate a
// call, memory access, division guard, or anything else that might trap.
pub fn select_diamond(
    code: &mut Vec<Inst>,
    branch: usize,
    split: usize,
    limit: R,
    regs: &mut usize,
) -> bool {
    let Some(&Branch(op, x, y, _)) = code.get(branch) else {
        return false;
    };
    if code.len() - branch > 18 || split < branch + 2 {
        return false;
    }
    let mut arms = [BTreeMap::new(), BTreeMap::new()];
    let mut output = Vec::new();
    let mut next = *regs;
    for (arm, ins) in arms
        .iter_mut()
        .zip([&code[branch + 1..split - 1], &code[split + 1..]])
    {
        for inst in ins {
            let resolve = |v: Val| match v {
                Reg(r) => *arm.get(&r).unwrap_or(&v),
                _ => v,
            };
            let (r, value) = match *inst {
                Copy(r, a) => (r, resolve(a)),
                Bin(r, o, a, b) => {
                    let t = fresh(&mut next);
                    output.push(Bin(t, o, resolve(a), resolve(b)));
                    (r, Reg(t))
                }
                _ => return false,
            };
            arm.insert(r, value);
        }
    }
    let written: BTreeSet<_> = arms
        .iter()
        .flat_map(|m| m.keys().copied())
        .filter(|&r| r < limit)
        .collect();
    let mut copies = vec![];
    for r in written {
        let v = Reg(r);
        let a = *arms[0].get(&r).unwrap_or(&v);
        let b = *arms[1].get(&r).unwrap_or(&v);
        let dst = fresh(&mut next);
        output.push(Select(dst, op.invert(), x, y, a, b));
        copies.push(Copy(r, Reg(dst)));
    }
    *regs = next;
    code.truncate(branch);
    code.extend(output);
    code.extend(copies);
    true
}
