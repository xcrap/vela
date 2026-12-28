use super::*;

// Small checked byte helpers frequently sit inside a loop. Inline one
// generation only. Recursive record-returning arithmetic helpers can also
// expose one frame, retaining a normal call for the next depth.
struct Template {
    code: Vec<Inst>,
    regs: usize,
    labels: usize,
    recursive: bool,
}

fn next_label(code: &[Inst]) -> usize {
    code.iter()
        .filter_map(|op| match op {
            Mark(l) => Some(l + 1),
            _ => None,
        })
        .max()
        .unwrap_or_default()
}

#[cfg(vela_bootstrap)]
#[path = "inline_stage.rs"]
mod policy;

#[cfg(not(vela_bootstrap))]
mod policy {
    use super::*;

    pub(super) fn classify(f: &Function) -> Option<bool> {
        if f.storage != 0 || f.code.len() > 72 || f.regs > 128 {
            return None;
        }
        let mut bytes = false;
        let mut recursive = false;
        for op in &f.code {
            match op {
                Arg(..) | Copy(..) | Literal(..) | Bin(..) | Madd(..) | Mark(..) | Jump(..)
                | Branch(..) | Guard(..) | Return(Some(_)) | Yield(..) => {}
                Call(None, name, _) if name == "vx_fail" => {}
                Load(..) | Store(..) => bytes = true,
                Invoke(_, name, _) if name == &f.name && !recursive => recursive = true,
                _ => return None,
            }
        }
        (bytes || recursive).then_some(recursive)
    }

    pub(super) fn budget() -> usize {
        256
    }

    pub(super) fn reserve(left: usize, t: &Template, same: bool) -> Option<usize> {
        if t.recursive && !same {
            return None;
        }
        left.checked_sub(t.code.len())
    }
}

#[path = "refusal.rs"]
mod refusal;
pub use refusal::{refusal, Refusal};

fn eligible(f: &Function) -> Option<Template> {
    let recursive = policy::classify(f)?;
    Some(Template {
        code: f.code.clone(),
        regs: f.regs,
        labels: next_label(&f.code),
        recursive,
    })
}

pub fn small_calls(functions: &mut [Function]) {
    let templates: BTreeMap<_, _> = functions
        .iter()
        .filter_map(|f| eligible(f).map(|t| (f.name.clone(), t)))
        .collect();
    if templates.is_empty() {
        return;
    }
    for f in functions {
        // Preserve the original code allocation for the common case of
        // functions with no candidate callees (including external calls).
        if !f.code.iter().any(|op| match op {
            Call(Some(_), n, _) | Invoke(_, n, _) => templates.contains_key(n),
            _ => false,
        }) {
            continue;
        }
        let mut label = next_label(&f.code);
        if templates.get(&f.name).is_some_and(|t| t.recursive)
            && super::shallow::peel(f, label).is_some()
        {
            continue;
        }
        let mut budget = policy::budget();
        let mut out = Vec::with_capacity(f.code.len());
        for op in f.code.drain(..) {
            let site = match &op {
                Call(Some(r), name, args) => Some((std::slice::from_ref(r), name, args)),
                Invoke(dest, name, args) => Some((dest.as_slice(), name, args)),
                _ => None,
            };
            let Some((dest, name, args)) = site else {
                out.push(op);
                continue;
            };
            let Some((t, remaining)) = templates.get(name).and_then(|t| {
                let left = policy::reserve(budget, t, name == &f.name)?;
                Some((t, left))
            }) else {
                out.push(op);
                continue;
            };
            let base = f.regs;
            let done = label + t.labels;
            // All parameters are snapshotted in private registers
            // before the call can overwrite any caller destination.
            let reg = |r: R| r + base;
            let val = |v| if let Reg(r) = v { Reg(reg(r)) } else { v };
            for op in &t.code {
                let inst = match op {
                    Arg(r, i) => Copy(reg(*r), args[*i]),
                    Copy(r, v) => Copy(reg(*r), val(*v)),
                    Literal(r, s) => Literal(reg(*r), s.clone()),
                    Bin(r, c, x, y) => Bin(reg(*r), *c, val(*x), val(*y)),
                    Madd(r, x, y, z) => Madd(reg(*r), val(*x), val(*y), val(*z)),
                    Mark(l) => Mark(label + l),
                    Jump(l) => Jump(label + l),
                    Branch(c, x, y, l) => Branch(*c, val(*x), val(*y), label + l),
                    Guard(c, x, y, why) => Guard(*c, val(*x), val(*y), *why),
                    Load(r, p, k) => Load(reg(*r), val(*p), val(*k)),
                    Store(p, k, x) => Store(val(*p), val(*k), val(*x)),
                    Call(None, n, a) => Call(None, n.clone(), a.iter().copied().map(val).collect()),
                    Invoke(d, n, a) => Invoke(
                        d.iter().copied().map(reg).collect(),
                        n.clone(),
                        a.iter().copied().map(val).collect(),
                    ),
                    Return(Some(v)) => {
                        out.push(Copy(dest[0], val(*v)));
                        Jump(done)
                    }
                    Yield(values) => {
                        for (&r, &v) in dest.iter().zip(values) {
                            out.push(Copy(r, val(v)));
                        }
                        Jump(done)
                    }
                    _ => unreachable!(),
                };
                out.push(inst);
            }
            out.push(Mark(done));
            label = done + 1;
            f.regs += t.regs;
            budget = remaining;
        }
        f.code = out;
    }
}
