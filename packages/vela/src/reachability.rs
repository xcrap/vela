use crate::ir::{Function, Inst};
use std::collections::HashMap;

#[derive(Clone, Copy)]
#[repr(u8)]
pub enum Roots {
    Main = b'M',
    PortableJson = b'J',
    OutsideHttp = b'A',
    WasmExports = b'W',
}

pub fn retain_used(functions: &mut Vec<Function>, roots: Roots) {
    let ids: HashMap<_, _> = functions.iter().enumerate()
        .map(|(i, f)| (f.name.as_str(), i)).collect();
    let keep = mark(functions, &ids, roots);
    let mut flags = keep.into_iter();
    functions.retain(|_| flags.next().unwrap() != 0);
}

// A direct call already carries its emitted symbol. A callback keeps its
// source name until assembly emission and may need a host-specific prefix.
fn target(inst: &Inst, ids: &HashMap<&str, usize>) -> Option<usize> {
    match inst {
        Inst::Call(_, name, _) | Inst::Invoke(_, name, _) => ids.get(name.as_str()),
        Inst::FunctionAddress(_, name) => ids.get(crate::runtime::symbol(name).as_str()),
        _ => None,
    }.copied()
}

#[cfg(not(vela_bootstrap))]
fn mark(functions: &[Function], ids: &HashMap<&str, usize>, roots: Roots) -> Vec<u8> {
    let mut pending = Vec::new();
    for (i, f) in functions.iter().enumerate() {
        let name = f.name.as_str();
        #[cfg(target_os = "linux")]
        let name = name.strip_prefix("vx_user.").unwrap_or(name);
        let root = match roots {
            Roots::Main => name == "main",
            Roots::PortableJson => name == "main" || name.starts_with("json.portable"),
            Roots::OutsideHttp => !name.starts_with("http."),
            Roots::WasmExports => !name.strip_prefix("vx_user.").unwrap_or(name).contains('.'),
        };
        if root {
            pending.push(i);
        }
    }
    walk(functions, ids, pending)
}

// Private runtime helpers are lowered in isolation. Their roots are the
// service names used by this program, independent of the public policies
// shared by the seed and the staged Vela planner.
pub fn retain_services(functions: &mut Vec<Function>, root: impl Fn(&str) -> bool) {
    let ids = functions.iter().enumerate().map(|(i, f)| (f.name.as_str(), i)).collect();
    let pending = functions.iter().enumerate().filter_map(|(i, f)| {
        let name = f.name.strip_prefix("vx_user.").unwrap_or(&f.name);
        root(name).then_some(i)
    }).collect();
    let mut flags = walk(functions, &ids, pending).into_iter();
    functions.retain(|_| flags.next().unwrap() != 0);
}

fn walk(functions: &[Function], ids: &HashMap<&str, usize>, mut pending: Vec<usize>) -> Vec<u8> {
    let mut keep = vec![0; functions.len()];
    while let Some(i) = pending.pop() {
        if keep[i] == 0 {
            keep[i] = 1;
            pending.extend(functions[i].code.iter().filter_map(|inst| target(inst, ids)));
        }
    }
    keep
}

#[cfg(vela_bootstrap)]
fn mark(functions: &[Function], ids: &HashMap<&str, usize>, roots: Roots) -> Vec<u8> {
    extern "C" {
        #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_reachable")]
        fn vela_reachable(
            names: *const u8, bytes: usize,
            rows: *const usize, words: usize,
            edges: *const usize, links: usize,
            keep: *mut u8, capacity: usize,
            queue: *mut usize, slots: usize,
            policy: u64, linux: u64,
        ) -> usize;
    }
    let mut names = Vec::new();
    let mut rows = Vec::with_capacity(functions.len() + 1);
    let mut edges = Vec::new();
    for f in functions {
        rows.push([names.len(), edges.len()]);
        names.extend_from_slice(f.name.as_bytes());
        edges.extend(f.code.iter().filter_map(|inst| target(inst, ids)));
    }
    rows.push([names.len(), edges.len()]);
    let mut keep = vec![0; functions.len()];
    let mut queue = vec![0; functions.len()];
    // SAFETY: all five buffers stay live and disjoint. Rows are contiguous
    // pairs of 64-bit offsets. Vela borrows the buffers only for this call.
    let used = unsafe {
        vela_reachable(
            names.as_ptr(), names.len(),
            rows.as_ptr().cast(), rows.len() * 2,
            edges.as_ptr(), edges.len(),
            keep.as_mut_ptr(), keep.len(),
            queue.as_mut_ptr(), queue.len(),
            roots as u64, cfg!(target_os = "linux") as u64,
        )
    };
    assert!(used <= functions.len(), "invalid reachability graph");
    keep
}
