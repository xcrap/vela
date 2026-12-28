use crate::ir::{Function, Inst};
use std::collections::{HashMap, HashSet};

pub fn retain_used(functions: &mut Vec<Function>) {
    let ids: HashMap<_, _> = functions
        .iter()
        .enumerate()
        .map(|(i, f)| (f.name.as_str(), i))
        .collect();
    let mut pending: Vec<_> = (0..functions.len())
        .filter(|&i| !functions[i].name.starts_with("http."))
        .collect();
    let mut keep = HashSet::new();
    while let Some(i) = pending.pop() {
        if !keep.insert(i) {
            continue;
        }
        for inst in &functions[i].code {
            if let Inst::Call(_, name, _)
            | Inst::Invoke(_, name, _)
            | Inst::FunctionAddress(_, name) = inst
            {
                if let Some(&j) = ids.get(name.as_str()) {
                    pending.push(j);
                }
            }
        }
    }
    let mut index = 0;
    functions.retain(|_| {
        index += 1;
        keep.contains(&(index - 1))
    });
}
