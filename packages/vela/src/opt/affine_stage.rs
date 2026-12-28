use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_affine")]
    fn vela_affine(
        ops: *const u64,
        words: usize,
        limit: usize,
        names: *mut usize,
        name_words: usize,
        rows: *mut u64,
        row_words: usize,
    ) -> usize;
}

// Pass the complete arithmetic body in one call. The fixed workspace holds
// up to four matrix rows, two literals and one temporary per instruction.
pub(super) fn plan(body: &[Inst], limit: R) -> Option<Affine> {
    let mut buffer = [[0u64; 4]; 20];
    let ops = buffer.get_mut(..body.len())?;
    for (slot, inst) in ops.iter_mut().zip(body) {
        let (dst, op, x, y) = match *inst {
            Copy(d, x) => (d, Add, x, Imm(0)),
            Bin(d, op, x, y) => (d, op, x, y),
            _ => return None,
        };
        let mut tag = op.bootstrap_tag();
        let mut operand = |v, bit: u64| match v {
            Reg(r) => r as u64,
            Imm(n) => {
                tag |= bit;
                n
            }
        };
        let a = operand(x, 256);
        let b = operand(y, 512);
        *slot = [tag, dst as u64, a, b];
    }
    let mut names = [0usize; 4];
    let mut rows = [[0u64; 4]; 26];
    // SAFETY: all three initialized slices are disjoint, contiguous word
    // arrays borrowed only for this call. Lengths are in words, not rows.
    let len = unsafe {
        vela_affine(
            ops.as_ptr().cast(),
            ops.len() * 4,
            limit,
            names.as_mut_ptr(),
            names.len(),
            rows.as_mut_ptr().cast(),
            rows.len() * 4,
        )
    };
    let written = names[3];
    if !(1..=3).contains(&len)
        || !(1..1 << len).contains(&written)
        || names[len - 1] >= limit
        || names[..len].windows(2).any(|p| p[0] >= p[1])
    {
        return None;
    }
    Some(Affine {
        len,
        state: [names[0], names[1], names[2]],
        written,
        rows: [rows[0], rows[1], rows[2]],
    })
}
