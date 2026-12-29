// Stage 1. bootstrap/names.vel reads the flat tree as borrowed words. This
// side packs the import scope, appends the new names and owns the buffers.
use crate::ast::*;
use std::collections::HashMap;

// Two integer words, returned in registers on both ARM64 targets.
#[repr(C)]
struct CallNames {
    changes: usize,
    failed: usize,
}

#[repr(C)]
struct TreeCheck {
    problem: u64,
    node: usize,
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_call_names")]
    fn vela_call_names(
        nodes: *const u64,
        words: usize,
        source: *const u8,
        source_len: usize,
        decoded: *const u8,
        decoded_len: usize,
        prefix: *const u8,
        prefix_len: usize,
        imports: *const u8,
        imports_len: usize,
        plan: *mut u64,
        capacity: usize,
    ) -> CallNames;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_tree_check")]
    fn vela_tree_check(
        nodes: *const u64,
        words: usize,
        source: *const u8,
        source_len: usize,
        decoded: *const u8,
        decoded_len: usize,
        roots: *const u64,
        count: usize,
        work: *mut u64,
        capacity: usize,
    ) -> TreeCheck;
}

// Give every call in a file its project-wide name and return 0, or return the
// first call in source order whose module is not imported and leave the tree
// alone. None if the names do not fit in the tree.
pub fn qualify_calls(tree: &mut Tree, prefix: &str, imports: &[String]) -> Option<Id> {
    // Names cannot contain a period, so it can end each one.
    let imports: String = imports
        .iter()
        .flat_map(|name| [name.as_str(), "."])
        .collect();
    let mut plan = vec![0u64; tree.len()];
    // SAFETY: Vela reads five live slices and writes only within plan, which
    // no other slice overlaps. It keeps no pointer after the call.
    let names = unsafe {
        vela_call_names(
            tree.words.as_ptr(),
            tree.words.len(),
            tree.source.as_ptr(),
            tree.source.len(),
            tree.text.as_ptr(),
            tree.text.len(),
            prefix.as_ptr(),
            prefix.len(),
            imports.as_ptr(),
            imports.len(),
            plan.as_mut_ptr(),
            plan.len(),
        )
    };
    assert!(
        names.changes <= plan.len(),
        "invalid call name in the syntax tree"
    );
    if names.failed != 0 {
        // The run starts at the reserved node, so an index is a node ID.
        return Some(Id::try_from(names.failed - 1).expect("tree size"));
    }
    let mut known = HashMap::new();
    for change in &plan[..names.changes] {
        let before = match change & 3 {
            1 => prefix,
            2 => "http.",
            form => unreachable!("invalid Vela name form {form}"),
        };
        if !tree.qualify((change >> 2) as Id, before, &mut known) {
            return None;
        }
    }
    Some(0)
}

// Check a tree written through raw buffers before any view follows its links.
// Returns how many nodes the function bodies and the values of constants
// reach. All of them were used if that is one less than tree.len(), which
// counts the reserved node.
pub fn check_tree(
    tree: &Tree,
    bodies: impl Iterator<Item = Id>,
    values: impl Iterator<Item = Id>,
) -> Result<usize, String> {
    let values = values.map(|id| u64::from(id) | 1 << 63);
    let roots: Vec<u64> = bodies.map(u64::from).chain(values).collect();
    let mut work = vec![0u64; tree.len()];
    // SAFETY: Vela reads four live slices and writes only within work, which
    // no other slice overlaps. It keeps no pointer after the call.
    let check = unsafe {
        vela_tree_check(
            tree.words.as_ptr(),
            tree.words.len(),
            tree.source.as_ptr(),
            tree.source.len(),
            tree.text.as_ptr(),
            tree.text.len(),
            roots.as_ptr(),
            roots.len(),
            work.as_mut_ptr(),
            work.len(),
        )
    };
    let problem = match check.problem {
        0 => return Ok(check.node),
        1 => "the reserved node is in use",
        2 => "unknown kind or operator",
        3 => "link outside the tree",
        4 => "text outside its buffer",
        5 => "reached twice",
        6 => "wrong kind for its place",
        7 => "wrong number of children",
        _ => return Err("the syntax tree has a partial node".into()),
    };
    Err(format!("syntax tree node {}: {problem}", check.node))
}
