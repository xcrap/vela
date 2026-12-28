// Ask the inliner why it left a call in place. Every answer is the policy's own
// verdict on the same body without some of its operations, so it cannot drift
// from the rule. Large bodies get no answer, since a call costs them little.
use super::{policy, Function, Inst, Inst::*, Val::Imm};

pub enum Refusal {
    // The policy accepts this helper, but its caller has used up the budget.
    Budget,
    // Without byte access only the leaf rule in `lower/inline.rs` applies.
    Arithmetic,
    // The policy accepts this helper once these operations are gone.
    Operations(Vec<&'static str>),
}

fn operation(op: &Inst) -> Option<&'static str> {
    Some(match op {
        LoadWord(..) | StoreWord(..) => "reads or writes a u64[] or a vector",
        FloatBin(..) | Sqrt(..) | Convert(..) => "uses f64 or a conversion",
        Popcount(..) => "uses popcount",
        Length(..) => "reads the length of a string",
        Select(..) | SelectInc(..) => "selects one of two values",
        Return(None) => "returns nothing",
        _ => return None,
    })
}

fn accepts(f: &Function, keep: impl Fn(&Inst) -> bool, bytes: bool) -> bool {
    let mut code: Vec<_> = f.code.iter().filter(|op| keep(op)).cloned().collect();
    if bytes {
        code.push(Load(0, Imm(0), Imm(0)));
    }
    policy::classify(&Function { name: f.name.clone(), code, regs: f.regs, storage: f.storage }).is_some()
}

pub fn refusal(f: &Function) -> Option<Refusal> {
    if accepts(f, |_| true, false) {
        return Some(Refusal::Budget);
    }
    if !accepts(f, |op| operation(op).is_none(), true) {
        return None;
    }
    let mut found = Vec::new();
    for why in f.code.iter().filter_map(operation) {
        if !found.contains(&why) {
            found.push(why);
        }
    }
    Some(if found.is_empty() { Refusal::Arithmetic } else { Refusal::Operations(found) })
}
