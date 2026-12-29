// The Vela stage selects the statement plan directly from the tree and the
// same scope as the expression walk. The host owns both for the entire call.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_flow")]
    fn vela_flow(mode: u64, a: u64, b: u64) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_statement")]
    fn vela_statement(
        tree: *const u64,
        tree_len: usize,
        source: *const u8,
        source_len: usize,
        names: *const u8,
        names_len: usize,
        scope: *const u64,
        scope_len: usize,
        id: u64,
        depth: usize,
    ) -> u64;
}

pub(super) fn target(s: Stmt<'_>, vars: &Scope) -> u8 {
    let (names, scope) = vars.names.words();
    // SAFETY: all four slices are live and read-only during this call.
    let code = unsafe {
        vela_statement(
            s.tree.words.as_ptr(),
            s.tree.words.len(),
            s.tree.source.as_ptr(),
            s.tree.source.len(),
            names.as_ptr(),
            names.len(),
            scope.as_ptr(),
            scope.len(),
            s.id.into(),
            vars.depth,
        )
    };
    u8::try_from(code).expect("invalid Vela statement plan")
}

pub(super) fn flow(mode: u8, a: u64, b: u64) -> u8 {
    // Vela receives scalars only and touches no host memory.
    let code = unsafe { vela_flow(mode.into(), a, b) };
    assert!(code < 128, "invalid Vela flow code");
    code as u8
}
