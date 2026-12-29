// One bridge call for the whole argument list, including loan tracking.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_arguments")]
    fn vela_arguments(
        nodes: *const u64,
        nodes_len: usize,
        source: *const u8,
        source_len: usize,
        names: *const u8,
        names_len: usize,
        scope: *const u64,
        scope_len: usize,
        first: u64,
        supplied: usize,
        plan: *mut u64,
        plan_len: usize,
    ) -> usize;
}

pub(super) fn plan(ctx: &Ctx, params: &[Param], args: Args, out: &mut [u64]) -> Option<usize> {
    let (names, scope) = ctx.vars.names.words();
    let (nodes, source, first) = match args.first() {
        Some((_, e)) => (
            e.tree.words.as_slice(),
            e.tree.source.as_bytes(),
            u64::from(e.id),
        ),
        None => (&[][..], &[][..], 0),
    };
    for (param, slot) in params.iter().zip(out.iter_mut()) {
        let special = match &param.ty {
            ty @ (Ty::Struct(_) | Ty::Checked(_)) => layout::of(ty, ctx.records).words as u64,
            _ => 0,
        };
        *slot = u64::from(layout::tag(&param.ty)) | u64::from(param.mutable) << 8 | special << 16;
    }
    // SAFETY: the four inputs remain live and immutable, and out is a
    // disjoint zero-initialized scratch slice used only during this call.
    let words = unsafe {
        vela_arguments(
            nodes.as_ptr(),
            nodes.len(),
            source.as_ptr(),
            source.len(),
            names.as_ptr(),
            names.len(),
            scope.as_ptr(),
            scope.len(),
            first,
            args.len(),
            out.as_mut_ptr(),
            out.len(),
        )
    };
    (words != usize::MAX).then_some(words)
}
