// Encode only the operands relevant to policy. Rust remains responsible for
// copying the full IR, preserving guards, snapshots and return destinations.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_inline_template")]
    fn vela_inline_template(storage: u64, regs: u64, ops: *const u8, len: usize) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_inline_budget")]
    fn vela_inline_budget() -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_inline_reserve")]
    fn vela_inline_reserve(left: u64, cost: u64, recursive: u64, same: u64) -> u64;
}

pub(super) fn classify(f: &Function) -> Option<bool> {
    // Keep this bridge allocation-free. A body too large for the scratch
    // space keeps its ordinary call. The actual policy limit lives in Vela.
    let mut buffer = [0; 128];
    let tags = buffer.get_mut(..f.code.len())?;
    for (tag, op) in tags.iter_mut().zip(&f.code) {
        *tag = match op {
            Arg(..) | Copy(..) | Literal(..) | Bin(..) | Madd(..) | Mark(..) | Jump(..)
            | Branch(..) | Return(Some(_)) | Yield(..) => b'.',
            Guard(..) => b'G',
            Call(None, name, _) if name == "vx_fail" => b'!',
            Load(..) => b'L',
            Store(..) => b'S',
            Invoke(_, name, _) if name == &f.name => b'R',
            _ => return None,
        };
    }
    // SAFETY: the Vela helper only borrows the initialized prefix during this call.
    let class =
        unsafe { vela_inline_template(f.storage as u64, f.regs as u64, tags.as_ptr(), tags.len()) };
    match class {
        1 => Some(false),
        2 => Some(true),
        _ => None,
    }
}

pub(super) fn budget() -> usize {
    // SAFETY: the Vela helper takes no arguments and returns a word.
    unsafe { vela_inline_budget() as usize }
}

pub(super) fn reserve(left: usize, t: &Template, same: bool) -> Option<usize> {
    // SAFETY: only scalar words cross the ABI.
    let next = unsafe {
        vela_inline_reserve(
            left as u64,
            t.code.len() as u64,
            t.recursive.into(),
            same.into(),
        )
    };
    (next != u64::MAX).then_some(next as usize)
}
