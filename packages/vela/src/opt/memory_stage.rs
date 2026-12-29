use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_induction")]
    fn vela_induction(
        ops: *const u64,
        words: usize,
        index: R,
        limit: R,
        indexed: u64,
        plan: *mut u64,
        capacity: usize,
    ) -> usize;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_byte_count")]
    fn vela_byte_count(
        ops: *const u64,
        words: usize,
        index: R,
        base: u64,
        immediate: u64,
        length_reg: R,
    ) -> u64;
}

// Only serialize the instruction subset shared with memory_loops.vel.
// Unused operands are zero, with their immediate flags unset.
pub(crate) fn encode(body: &[Inst], buffer: &mut [[u64; 5]]) -> Option<usize> {
    let rows = buffer.get_mut(..body.len())?;
    for (row, inst) in rows.iter_mut().zip(body) {
        let (mut tag, dst, x, y, z) = match *inst {
            Bin(d, op, x, y) => (op.bootstrap_tag(), d, x, y, Reg(0)),
            Load(d, x, y) => (32, d, x, y, Reg(0)),
            LoadWord(d, x, y) => (33, d, x, y, Reg(0)),
            Store(x, y, z) => (34, 0, x, y, z),
            StoreWord(x, y, z) => (35, 0, x, y, z),
            Copy(d, x) => (36, d, x, Reg(0), Reg(0)),
            Guard(_, x, y, _) => (37, 0, x, y, Reg(0)),
            Popcount(d, x) => (39, d, x, Reg(0), Reg(0)),
            Mark(label) => (38, label, Reg(0), Reg(0), Reg(0)),
            Branch(op, x, y, label) => (64 + op.bootstrap_tag(), label, x, y, Reg(0)),
            _ => return None,
        };
        let mut operand = |v, flag: u64| match v {
            Reg(r) => r as u64,
            Imm(n) => {
                tag |= flag;
                n
            }
        };
        let (a, b, c) = (operand(x, 256), operand(y, 512), operand(z, 1024));
        *row = [tag, dst as u64, a, b, c];
    }
    Some(rows.len() * 5)
}

pub(super) fn induction(body: &[Inst], index: R, limit: R, indexed: bool) -> Option<Induction> {
    if !matches!(body.first(), Some(Bin(_, Mul, ..))) {
        return None;
    }
    let mut buffer = [[0; 5]; 26];
    let words = encode(body, &mut buffer)?;
    let mut plan = [0; 9];
    // SAFETY: separate contiguous arrays, borrowed for this call only. Both lengths count words.
    let lanes = unsafe {
        vela_induction(
            buffer.as_ptr().cast(),
            words,
            index,
            limit,
            indexed as u64,
            plan.as_mut_ptr(),
            plan.len(),
        )
    };
    if lanes == 0 {
        return None;
    }
    assert!(matches!(lanes, 2 | 4));
    let coefficients = std::array::from_fn(|i| [plan[1 + 2 * i], plan[2 + 2 * i]]);
    Some(Induction {
        state: plan[0] as R,
        lanes: lanes as u64,
        coefficients,
    })
}

pub fn byte_count(body: &[Inst], index: R, base: Val, len: Val) -> Option<Inst> {
    let [.., Bin(count, ..), Mark(_)] = body else {
        return None;
    };
    let mut buffer = [[0; 5]; 5];
    let words = encode(body, &mut buffer)?;
    let (source, immediate) = match base {
        Imm(n) => (n, 1),
        Reg(r) => (r as u64, 0),
    };
    let length_reg = if let Reg(r) = len { r } else { R::MAX };
    // SAFETY: buffer contains exactly 'words' initialized input words followed by unused space.
    let plan = unsafe {
        vela_byte_count(
            buffer.as_ptr().cast(),
            words,
            index,
            source,
            immediate,
            length_reg,
        )
    };
    (plan != u64::MAX).then(|| {
        CountBytes(
            *count,
            base,
            len,
            plan as u8,
            (plan >> 8) as u8,
            plan & (1 << 16) != 0,
        )
    })
}
