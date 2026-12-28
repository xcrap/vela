// Ask the Vela flow stage how a statement may proceed. The host keeps the
// bindings, cleanup and diagnostics; Vela supplies only the classification.
extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_flow")]
    fn vela_flow(mode: u64, a: u64, b: u64) -> usize;
}

pub(super) fn flow(mode: u8, a: u64, b: u64) -> u8 {
    // Vela receives scalars only and touches no host memory.
    let code = unsafe { vela_flow(mode.into(), a, b) };
    assert!(code < 128, "invalid Vela flow code");
    code as u8
}
