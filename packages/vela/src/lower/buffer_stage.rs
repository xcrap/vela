// Ask the Vela rule engine whether a buffer bind or return is allowed.
// The host gathers facts; the rule returns the diagnostic class.
extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_buffer")]
    fn vela_buffer(facts: *const u8, len: usize) -> usize;
}

pub(super) fn verdict(facts: &[u8]) -> usize {
    // Vela borrows the slice for this call only.
    let v = unsafe { vela_buffer(facts.as_ptr(), facts.len()) };
    assert!(v <= 4, "invalid buffer verdict");
    v
}
