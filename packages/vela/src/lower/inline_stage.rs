// Each id borrows the same flat tree. No expression is copied into the host.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_plain")]
    fn vela_plain(nodes: *const u64, len: usize, id: u64) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_leaf")]
    fn vela_leaf(nodes: *const u64, len: usize, first: u64, reused: u64,
                 out: *mut u64, capacity: usize) -> u64;
}

pub(super) fn plain(e: Expr) -> bool {
    let nodes = &e.tree.words;
    // SAFETY: the tree and all of its nodes are immutable for this call.
    unsafe { vela_plain(nodes.as_ptr(), nodes.len(), e.id.into()) != 0 }
}

pub(super) fn leaf(body: Block<'_>, reused: bool) -> Result<(Expr<'_>, Option<(Expr<'_>, Expr<'_>)>), Stays> {
    let (first, _) = body.split_first().ok_or(Stays::Shape)?;
    let tree = first.tree;
    let nodes = &tree.words;
    let mut ids = [0; 3];
    // SAFETY: the immutable tree and the exclusive output slice are disjoint.
    let verdict = unsafe {
        vela_leaf(nodes.as_ptr(), nodes.len(), first.id.into(), reused.into(),
                  ids.as_mut_ptr(), ids.len())
    };
    match u8::try_from(verdict).expect("invalid Vela leaf tag") {
        0 => {
            let [yes, test, no] = ids.map(|id| Id::try_from(id).expect("invalid leaf id"));
            Ok((tree.expr(yes), (test != 0).then(|| (tree.expr(test), tree.expr(no)))))
        }
        b'S' => Err(Stays::Shape),
        b'E' => Err(Stays::Expression),
        b'&' => Err(Stays::And),
        b'|' => Err(Stays::Or),
        _ => unreachable!("invalid Vela inline decision"),
    }
}
