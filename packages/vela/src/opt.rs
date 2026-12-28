// Optimizations work on typed instructions and have no knowledge of source names.
use crate::ir::{Inst::*, Op::*, Val::*, *};
use std::collections::{BTreeMap, BTreeSet};

mod bytes;
mod small_calls;
mod shallow;
pub use small_calls::{refusal, small_calls, Refusal};
mod pairs;
mod fixed;
pub use fixed::{fixed_rows, repeat_fixed};
mod bitsets;
pub use bitsets::fuse as fuse_bitsets;
mod word_loops;
pub use bytes::{byte_span, progression};
pub use word_loops::{rows, sweep, word_zip};
mod collections;
mod dictionaries;
pub use dictionaries::{index_range, word_sum};
mod vectors;
pub use collections::{buffer_sum, overwrite_period};
pub use vectors::{cache_append, reserve_append, vector_range};
mod loops;
pub use loops::{batch_affine, byte_count, sum_cycles, unroll_induction};

fn fresh(next: &mut usize) -> usize {
    let x = *next;
    *next += 1;
    x
}

// For a masked arithmetic reduction, feed the two identity values to
// the accumulator on skipped iterations. Both selections can be made
// independently of the previous result. Keep effectful or trapping arms.
pub fn masked_fold(code: &mut Vec<Inst>, branch: usize, limit: R, regs: &mut usize) {
    let [Branch(op, x, y, skip), prefix @ .., Bin(tmp, reduce, Reg(acc), data), Bin(dest, Mul, Reg(input), factor), Mark(end)] =
        &code[branch..]
    else {
        return;
    };
    if skip != end || acc != dest || input != tmp || *tmp < limit || *acc >= limit
        || !matches!(reduce, Add | Xor | Or | Sub) || *factor == Reg(*tmp)
        || prefix.len() > 3 || !prefix.iter().all(|i| {
            matches!(i, Bin(r, op, _, _) if *r >= limit && !matches!(op, Div | Rem | SDiv | SRem))
        }) {
        return;
    }
    let left = fresh(regs);
    let right = fresh(regs);
    let tail = [
        Select(left, *op, *x, *y, Imm(0), *data),
        Select(right, *op, *x, *y, Imm(1), *factor),
        Bin(*tmp, *reduce, Reg(*acc), Reg(left)),
        Bin(*dest, Mul, Reg(*tmp), Reg(right)),
    ];
    code.remove(branch);
    code.truncate(code.len() - 3);
    code.extend(tail);
}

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

// A register seen exactly twice at a definition/use pair cannot have other
// readers or writers. Only combine adjacent operations, preserving order.
pub fn combine(code: &mut Vec<Inst>, regs: usize) {
    // Neither map pass can invent the other's input. Avoid rebuilding
    // the whole instruction vector in functions without these operations.
    let mut updates = false;
    let mut keys = false;
    let mut count = vec![0usize; regs];
    for ins in code.iter() {
        ins.visit(|r| count[r] += 1);
        if let Call(Some(_), name, _) = ins {
            match name.as_str() {
                "vx_dict_get" | "vx_word_get" => updates = true,
                "vx_dict_key" => keys = true,
                _ => {}
            }
        }
    }
    if updates && collections::increments(code, &count) {
        count.fill(0);
        for ins in code.iter() {
            ins.visit(|r| count[r] += 1);
        }
    }
    if keys {
        dictionaries::forward_keys(code, &count);
    }
    let mut out = Vec::with_capacity(code.len());
    for inst in code.drain(..) {
        // A conditional replacement and independent increment can both
        // select on the original comparison. Increment first only if it
        // cannot change the comparison or the copied value.
        if let ([.., Branch(c, x, y, skip), Copy(d, v), Bin(n, Add, Reg(old), Imm(1))], Mark(end)) =
            (out.as_slice(), &inst)
        {
            if skip == end && n == old && n != d && ![*x, *y, *v].contains(&Reg(*n)) {
                let inc = SelectInc(*n, *c, *x, *y, Reg(*n), Reg(*n));
                let choose = Select(*d, *c, *x, *y, Reg(*d), *v);
                out.truncate(out.len() - 3);
                out.extend([inc, choose]);
            }
        }
        // A branch over one wrapping counter increment has no observable
        // effects besides the updated counter. Keep the label intact for
        // other predecessors. Checked loads or extra updates never match.
        if let ([.., Branch(op, x, y, skip), Bin(r, Add, Reg(old), Imm(1))], Mark(end)) =
            (out.as_slice(), &inst)
        {
            if skip == end && r == old {
                let update = SelectInc(*r, *op, *x, *y, Reg(*r), Reg(*r));
                out.truncate(out.len() - 2);
                out.push(update);
            }
        }
        let merged = match (out.last(), &inst) {
            (Some(Bin(r, Add, a, Imm(1))), Select(d, op, x, y, t, f))
                if count[*r] == 2 && *f == Reg(*r) =>
            {
                Some(SelectInc(*d, *op, *x, *y, *t, *a))
            }
            (Some(Bin(r, Add, a, Imm(1))), Select(d, op, x, y, t, f))
                if count[*r] == 2 && *t == Reg(*r) =>
            {
                Some(SelectInc(*d, op.invert(), *x, *y, *f, *a))
            }
            // Preserve a shifted add for a following conditional increment.
            (Some(Bin(_, Mul, _, Imm(k))), Bin(_, Add, _, Imm(1)))
                if *k >= 3 && (k - 1).is_power_of_two() =>
            {
                None
            }
            (Some(Bin(r, Mul, a, b)), Bin(d, Add, c, e)) if count[*r] == 2 && *c == Reg(*r) => {
                Some(Madd(*d, *a, *b, *e))
            }
            (Some(Bin(r, Mul, a, b)), Bin(d, Add, c, e)) if count[*r] == 2 && *e == Reg(*r) => {
                Some(Madd(*d, *a, *b, *c))
            }
            (Some(SelectInc(r, o, x, y, t, f)), Copy(d, Reg(s))) if r == s && count[*r] == 2 => {
                Some(SelectInc(*d, *o, *x, *y, *t, *f))
            }
            (Some(Select(r, o, x, y, t, f)), Copy(d, Reg(s))) if r == s && count[*r] == 2 => {
                Some(Select(*d, *o, *x, *y, *t, *f))
            }
            _ => None,
        };
        if let Some(new) = merged {
            out.pop();
            out.push(new)
        } else {
            out.push(inst)
        }
    }
    *code = out;
}

// A small joined string may also use a temporary slot. Its runtime
// size is unknown, so retain every release for the owned fallback.
const JOIN_LIMIT: usize = 128 - 16 - 1; // Header and trailing NUL share the slot.

#[cfg(vela_bootstrap)]
mod text_stage;

// An immutable local initialized with a literal prefix plus an unsigned
// integer needs at most prefix.len + 20 payload bytes. Allocate a private
// scratch slot only when *every* use is a non-escaping read or a release.
// References passed to ordinary functions, reassigned, copied, packaged
// into a return value, or captured by a record keep the heap representation.
#[cfg(not(vela_bootstrap))]
fn text_plan(
    code: &[Inst],
    regs: &mut usize,
    storage: &mut usize,
) -> BTreeMap<usize, Option<(usize, R)>> {
    // With no call-result copy, no scratch text can be introduced.
    if !code.windows(2).any(|pair| matches!(pair,
        [Call(Some(r), _, _), Copy(_, Reg(src))] if r == src
    )) {
        return BTreeMap::new();
    }
    let mut uses = vec![Vec::<usize>::new(); *regs];
    let mut literals = BTreeMap::new();
    for (i, op) in code.iter().enumerate() {
        op.visit(|r| uses[r].push(i));
        if let Literal(r, text) = op {
            literals.insert(*r, text.len());
        }
    }
    let mut edits = BTreeMap::new();
    for (i, pair) in code.windows(2).enumerate() {
        let [Call(Some(result), name, args), Copy(local, Reg(src))] = pair else {
            continue;
        };
        if result != src || uses[*result].len() != 2 {
            continue;
        }
        let size = match (name.as_str(), args.as_slice()) {
            ("vx_text", [_]) => 20,
            ("vx_strings_join", [_, _]) => JOIN_LIMIT,
            ("vx_append_num", [Reg(prefix), _]) => match literals.get(prefix) {
                Some(&n) => n + 20,
                None => continue,
            },
            _ => continue,
        };
        let offset = storage.next_multiple_of(8);
        let required = offset + 16 + size + 1;
        if required > 16384
            || !uses[*local].iter().all(|&user| {
                if user == i + 1 {
                    return true;
                }
                match &code[user] {
                    Length(d, Reg(s)) | Load(d, Reg(s), _) => d != local && s == local,
                    Call(d, name, _) => {
                        *d != Some(*local)
                            && matches!(
                                name.as_str(),
                                "puts"
                                    | "vx_contains"
                                    | "vx_equal"
                                    | "vx_dict_get"
                                    | "vx_dict_has"
                                    | "vx_dict_set"
                                    | "vx_release"
                                    | "vx_concat"
                                    | "vx_append_num"
                            )
                    }
                    _ => false,
                }
            })
        {
            continue;
        }
        edits.insert(i, Some((offset, fresh(regs))));
        *storage = required;
        if name == "vx_strings_join" {
            continue;
        }
        for &idx in &uses[*local] {
            if matches!(&code[idx],Call(_,name,_) if name=="vx_release") {
                edits.insert(idx, None);
            }
        }
    }
    edits
}

pub fn local_text(code: &mut Vec<Inst>, regs: &mut usize, storage: &mut usize) {
    #[cfg(vela_bootstrap)]
    use text_stage::text_plan;
    let edits = text_plan(code, regs, storage);
    if edits.is_empty() {
        return;
    }
    let mut out = Vec::new();
    for (i, mut op) in code.drain(..).enumerate() {
        match edits.get(&i).copied() {
            Some(None) => continue,
            Some(Some((offset, r))) => {
                out.push(Address(r, offset));
                if let Call(_, name, args) = &mut op {
                    if name == "vx_text" {
                        args.insert(0, Imm(0))
                    }
                    args.push(Reg(r));
                    if name == "vx_strings_join" {
                        *name = "vx_strings_join_into".into();
                        args.push(Imm(JOIN_LIMIT as u64));
                    } else {
                        *name = "vx_format_into".into();
                    }
                }
            }
            None => {}
        }
        out.push(op)
    }
    *code = out;
}
