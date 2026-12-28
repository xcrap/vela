// Vela decides which call-site rule failed; the host keeps names and spans.

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_callcheck")]
    fn vela_callcheck(stage: u64, a: u64, b: u64) -> u64;
}

pub(super) fn verdict(stage: u64, a: u64, b: u64) -> u64 {
    // Scalar arguments only, so no memory is shared with Vela.
    let code = unsafe { vela_callcheck(stage, a, b) };
    assert!(code <= 5, "invalid call check");
    code
}
