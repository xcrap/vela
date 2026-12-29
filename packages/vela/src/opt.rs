// Optimizations work on typed instructions and have no knowledge of source names.
use crate::ir::{Inst::*, Op::*, Val::*, *};
use std::collections::{BTreeMap, BTreeSet};

#[cfg(not(vela_bootstrap))]
mod bytes;
#[cfg(vela_bootstrap)]
mod bulk_stage;
#[cfg(vela_bootstrap)]
pub use bulk_stage::{buffer_sum, byte_span, progression};
mod small_calls;
mod shallow;
pub use small_calls::{refusal, small_calls, Refusal};
mod pairs;
mod fixed;
pub use fixed::{fixed_rows, repeat_fixed};
mod bitsets;
pub use bitsets::fuse as fuse_bitsets;
mod word_loops;
#[cfg(not(vela_bootstrap))]
pub use bytes::{byte_span, progression};
pub use word_loops::{rows, sweep, word_zip};
mod collections;
mod dictionaries;
#[cfg(vela_bootstrap)]
mod collection_stage;
#[cfg(vela_bootstrap)]
pub use collection_stage::{index_range, vector_range, word_sum};
#[cfg(not(vela_bootstrap))]
pub use dictionaries::{index_range, word_sum};
mod vectors;
#[cfg(not(vela_bootstrap))]
pub use collections::buffer_sum;
pub use collections::overwrite_period;
pub use vectors::{cache_append, reserve_append};
#[cfg(not(vela_bootstrap))]
pub use vectors::vector_range;
mod loops;
pub use loops::{batch_affine, byte_count, sum_cycles, unroll_induction};

fn fresh(next: &mut usize) -> usize {
    let x = *next;
    *next += 1;
    x
}

#[cfg_attr(vela_bootstrap, path = "opt/peepholes_stage.rs")]
#[cfg_attr(not(vela_bootstrap), path = "opt/peepholes_seed.rs")]
mod peepholes;

// Feed the two identities to a masked reduction on skipped iterations.
// Keep effectful or trapping arms in the original branch.
pub fn masked_fold(code: &mut Vec<Inst>, branch: usize, limit: R, regs: &mut usize) {
    if !peepholes::masked(&code[branch..], limit) {
        return;
    }
    let [Branch(op, x, y, _), .., Bin(tmp, reduce, Reg(acc), data), Bin(dest, Mul, _, factor), Mark(_)] =
        &code[branch..]
    else {
        unreachable!("invalid masked reduction plan");
    };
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

#[cfg(not(vela_bootstrap))]
mod branches_seed;
#[cfg(not(vela_bootstrap))]
pub use branches_seed::select_diamond;
#[cfg(vela_bootstrap)]
mod branches_stage;
#[cfg(vela_bootstrap)]
pub use branches_stage::select_diamond;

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
        if let Mark(end) = &inst {
            // Keep the label for other incoming branches. Both selects
            // still see the original comparison when a copy is present.
            match (peepholes::counter(&out, *end), out.as_slice()) {
                (2, [.., Branch(c, x, y, _), Copy(d, v), Bin(n, ..)]) => {
                    let inc = SelectInc(*n, *c, *x, *y, Reg(*n), Reg(*n));
                    let choose = Select(*d, *c, *x, *y, Reg(*d), *v);
                    out.truncate(out.len() - 3);
                    out.extend([inc, choose]);
                }
                (1, [.., Branch(op, x, y, _), Bin(r, ..)]) => {
                    let update = SelectInc(*r, *op, *x, *y, Reg(*r), Reg(*r));
                    out.truncate(out.len() - 2);
                    out.push(update);
                }
                (0, _) => {}
                _ => unreachable!("invalid counter update plan"),
            }
        }
        let merged = out.last().and_then(|prev| {
            match (peepholes::pair(prev, &inst, &count), prev, &inst) {
                (b'F', Bin(_, Add, a, _), Select(d, op, x, y, t, _)) => {
                    Some(SelectInc(*d, *op, *x, *y, *t, *a))
                }
                (b'T', Bin(_, Add, a, _), Select(d, op, x, y, _, f)) => {
                    Some(SelectInc(*d, op.invert(), *x, *y, *f, *a))
                }
                (b'L', Bin(_, Mul, a, b), Bin(d, Add, _, e))
                | (b'R', Bin(_, Mul, a, b), Bin(d, Add, e, _)) => Some(Madd(*d, *a, *b, *e)),
                (b'C', SelectInc(_, o, x, y, t, f), Copy(d, _)) => {
                    Some(SelectInc(*d, *o, *x, *y, *t, *f))
                }
                (b'C', Select(_, o, x, y, t, f), Copy(d, _)) => {
                    Some(Select(*d, *o, *x, *y, *t, *f))
                }
                (0, _, _) => None,
                _ => unreachable!("invalid instruction merge plan"),
            }
        });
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
