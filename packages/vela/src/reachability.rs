use crate::ir::{Function, Inst};
use std::collections::{HashMap, HashSet};

pub fn retain_used(functions: &mut Vec<Function>, root: impl Fn(&str) -> bool) {
    let ids: HashMap<_, _> = functions
        .iter()
        .enumerate()
        .map(|(i, f)| (f.name.as_str(), i))
        .collect();
    let mut pending: Vec<_> = (0..functions.len())
        .filter(|&i| {
            // Root predicates use source names. The native Linux compiler
            // prefixes user symbols, including the bundled HTTP module.
            let name = functions[i].name.as_str();
            #[cfg(target_os = "linux")]
            let name = name.strip_prefix("vx_user.").unwrap_or(name);
            root(name)
        })
        .collect();
    let mut keep = HashSet::new();
    while let Some(i) = pending.pop() {
        if !keep.insert(i) {
            continue;
        }
        for inst in &functions[i].code {
            // Direct calls already carry their emitted symbol. A callback
            // keeps its source name for inspection until assembly emission.
            let callee = match inst {
                Inst::Call(_, name, _) | Inst::Invoke(_, name, _) => ids.get(name.as_str()),
                Inst::FunctionAddress(_, name) => ids.get(crate::runtime::symbol(name).as_str()),
                _ => None,
            };
            if let Some(&j) = callee {
                pending.push(j);
            }
        }
    }
    let mut index = 0;
    functions.retain(|_| {
        index += 1;
        keep.contains(&(index - 1))
    });
}
