// Ask the Vela rule engine whether a buffer bind or return is allowed.
// The host gathers facts; the rule returns the diagnostic class.
use super::{layout, Args, Func, Origin, Ty};

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_buffer_origin")]
    fn vela_buffer_origin(
        name: *const u8,
        len: usize,
        callback: u64,
        declared: u64,
        native: u64,
        count: usize,
        marker: u64,
        maximum: u64,
    ) -> Origin;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_buffer")]
    fn vela_buffer(facts: *const u8, len: usize) -> usize;
}

pub(super) fn verdict(facts: &[u8]) -> usize {
    // Vela borrows the slice for this call only.
    let v = unsafe { vela_buffer(facts.as_ptr(), facts.len()) };
    assert!(v <= 3, "invalid buffer verdict");
    v
}

// A type-only query assumes one unmarked argument. Allocation lowering
// supplies the actual shape so the Vela planner also decides arity errors.
pub(super) fn origin(
    name: &str,
    callback: Option<&Ty>,
    direct: Option<&Func>,
    args: Option<Args>,
) -> Origin {
    let tag = |ty: &Ty| u64::from(layout::tag(ty));
    let count = args.map_or(1, |a| a.len());
    let marked = args.and_then(|a| a.first()).is_some_and(|(m, _)| m);
    // SAFETY: name is borrowed for this call only. Origin is two ABI words.
    unsafe {
        vela_buffer_origin(
            name.as_ptr(),
            name.len(),
            callback.map_or(0, tag),
            direct.map_or(0, |f| tag(&f.ret)),
            direct.is_some_and(|f| f.external).into(),
            count,
            marked.into(),
            isize::MAX as u64,
        )
    }
}
