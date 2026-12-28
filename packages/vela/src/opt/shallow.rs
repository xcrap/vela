// Peel a bounded prefix of pure countdown recursion. A frame computes a
// new state, recurses, then either propagates a tagged failure unchanged
// or combines one scalar with its saved values. Dispatch on the actual
// depth. Larger depths still make the original recursive call.
use super::*;

// A tiny straight-line evaluator with renaming. Unmapped operands (for
// example a changed parameter needed after the call) reject this path.
type Slots = BTreeMap<R, Val>;

fn get(env: &Slots, value: Val) -> Option<Val> {
    match value {
        Imm(_) => Some(value),
        Reg(r) => env.get(&r).copied(),
    }
}

fn region(ops: &[Inst], env: &mut Slots, out: &mut Vec<Inst>, regs: &mut R) -> Option<()> {
    for op in ops {
        let v = |x| get(env, x);
        let (r, value) = match *op {
            Copy(r, a) => (r, v(a)?),
            Bin(r, o, a, b) if !matches!(o, Div | SDiv | Rem | SRem) => {
                let (x, y) = (v(a)?, v(b)?);
                if let (Imm(i), Imm(j)) = (x, y) {
                    (r, Imm(o.fold(i, j)))
                } else {
                    let t = fresh(regs);
                    out.push(Bin(t, o, x, y));
                    (r, Reg(t))
                }
            }
            Madd(r, a, b, c) => {
                let (x, y, z) = (v(a)?, v(b)?, v(c)?);
                let t = fresh(regs);
                out.push(if let (Imm(i), Imm(j)) = (x, y) {
                    Bin(t, Add, z, Imm(i.wrapping_mul(j)))
                } else {
                    Madd(t, x, y, z)
                });
                (r, Reg(t))
            }
            _ => return None,
        };
        if env.insert(r, value).is_some() {
            return None;
        }
    }
    Some(())
}

pub(super) fn peel(f: &mut Function, mut label: Label) -> Option<()> {
    let code = &f.code;
    let argc = code.iter().take_while(|i| matches!(i, Arg(..))).count();
    let [Branch(Ne, Reg(depth), Imm(0), recurse), rest @ ..] = &code[argc..] else {
        return None;
    };
    let mark = rest
        .iter()
        .position(|i| matches!(i, Mark(l) if l == recurse))?;
    let (base, body) = rest.split_at(mark);
    let at = body.iter().position(|op| matches!(op, Invoke(..)))?;
    let Invoke(dest, name, args) = &body[at] else {
        return None;
    };
    if name != &f.name || args.len() != argc || dest.len() != 2 || argc < 2 {
        return None;
    }
    let [pre @ .., Bin(dec, Sub, Reg(d), Imm(1))] = &body[1..at] else {
        return None;
    };
    let [Copy(tag, Reg(a)), Copy(payload, Reg(b)), Branch(Eq, Reg(test), Imm(0), ok), Yield(error), Mark(success), post @ .., Yield(values)] =
        &body[at + 1..]
    else {
        return None;
    };
    if depth != d
        || *test != *tag
        || success != ok
        || [*a, *b] != dest[..]
        || error[..] != [Reg(*tag), Reg(*payload)]
        || values.len() != 2
        || tag == payload
        || !matches!(base.last(), Some(Yield(_)))
        || pre.len() + post.len() > 12
    {
        return None;
    }
    let mut params = Slots::new();
    let mut change = None;
    for op in &code[..argc] {
        let Arg(r, i) = *op else { return None };
        let next = *args.get(i)?;
        if r == *depth {
            if next != Reg(*dec) {
                return None;
            }
        } else if next != Reg(r) && change.replace((r, next)).is_some() {
            return None;
        }
        params.insert(r, Reg(r));
    }
    let (state, update) = change?;
    if !params.contains_key(depth) || params.contains_key(dec) {
        return None;
    }
    let mut regs = f.regs;
    let mut out = code[..argc].to_vec();
    const LIMIT: u64 = 8; // bound live frame values on ARM64
    out.push(Branch(Gt, Reg(*depth), Imm(LIMIT), *recurse));
    let mut frames = Vec::new();
    for k in (1..=LIMIT).rev() {
        let skip = fresh(&mut label);
        out.push(Branch(Lt, Reg(*depth), Imm(k), skip));
        let mut env = params.clone();
        env.insert(*depth, Imm(k));
        region(pre, &mut env, &mut out, &mut regs)?;
        // The decrement is used only as the depth argument. Reassignment
        // of a live local to the counter would require a snapshot.
        if env.contains_key(dec) {
            return None;
        }
        out.push(Copy(state, get(&env, update)?));
        out.push(Mark(skip));
        env.retain(|_, v| !matches!(v,Reg(r) if params.contains_key(r)));
        frames.push((k, env));
    }

    // Only the base case can introduce a nonzero tag. Every successful
    // frame returns zero, so check the tag once before unwinding.
    let saved = fresh(&mut regs);
    let value = fresh(&mut regs);
    let unwind = fresh(&mut label);
    let done = fresh(&mut label);
    out.push(Copy(saved, Reg(*depth)));
    out.push(Copy(*depth, Imm(0)));
    for op in base {
        match op {
            Yield(v) if v.len() == 2 => {
                if v[0] != Imm(0) {
                    out.push(Branch(Ne, v[0], Imm(0), label));
                }
                out.push(Copy(value, v[1]));
                out.push(Jump(unwind));
                if v[0] != Imm(0) {
                    out.push(Mark(fresh(&mut label)));
                    out.push(op.clone());
                }
            }
            Mark(_) | Copy(..) | Bin(..) | Madd(..) | Guard(..) => out.push(op.clone()),
            Branch(_, _, _, l) | Jump(l)
                if base.iter().any(|i| matches!(i,Mark(target) if target==l)) =>
            {
                out.push(op.clone())
            }
            _ => return None,
        }
    }
    out.push(Mark(unwind));
    for (k, mut env) in frames.into_iter().rev() {
        out.push(Branch(Lt, Reg(saved), Imm(k), done));
        if env.insert(*tag, Imm(0)).is_some() || env.insert(*payload, Reg(value)).is_some() {
            return None;
        }
        region(post, &mut env, &mut out, &mut regs)?;
        if get(&env, values[0])? != Imm(0) {
            return None;
        }
        out.push(Copy(value, get(&env, values[1])?));
    }
    out.push(Mark(done));
    out.push(Yield(vec![Imm(0), Reg(value)]));
    out.extend_from_slice(body);
    f.code = out;
    f.regs = regs;
    Some(())
}
