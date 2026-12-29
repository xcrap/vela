use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_periodic")]
    fn vela_periodic(
        ops: *const u64,
        words: usize,
        index: R,
        locals: *mut u8,
        capacity: usize,
    ) -> u64;
}

// Preserve register numbers and literal flags. Only registers defined in
// this loop need workspace, so earlier scopes cost no extra space here.
pub(super) fn plan(body: &[Inst], index: R) -> Option<(R, u32)> {
    let Bin(sum, Add, ..) = *body.last()? else {
        return None;
    };
    let mut ops = Vec::with_capacity(body.len());
    let mut top = index;
    for inst in body {
        let (mut tag, dst, args) = match *inst {
            Copy(d, x) => (36, d, [x, Reg(0), Reg(0), Reg(0)]),
            Bin(d, op, x, y) => (op.bootstrap_tag(), d, [x, y, Reg(0), Reg(0)]),
            Select(d, _, x, y, a, b) => (37, d, [x, y, a, b]),
            _ => return None,
        };
        top = top.max(dst);
        let mut row = [0; 6];
        row[1] = dst as u64;
        for (i, operand) in args.into_iter().enumerate() {
            row[2 + i] = match operand {
                Reg(r) => r as u64,
                Imm(n) => {
                    tag |= 256 << i;
                    n
                }
            };
        }
        row[0] = tag;
        ops.push(row);
    }
    let mut locals = vec![0u8; top - index];
    // SAFETY: disjoint contiguous buffers, live for this call. Lengths
    // are in words for instructions and bytes for local dependencies.
    let bits = unsafe {
        vela_periodic(
            ops.as_ptr().cast(),
            ops.len() * 6,
            index,
            locals.as_mut_ptr(),
            locals.len(),
        )
    };
    (bits <= 20).then_some((sum, bits as u32))
}
