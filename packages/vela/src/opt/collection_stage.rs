use super::*;

// A plan reads only these five-word rows. Bits 8..10 distinguish immediate
// operands from registers, including a literal equal to the loop index.
#[repr(transparent)]
#[derive(Clone, Copy, Default)]
struct Row([u64; 5]);

impl Row {
    fn encode(inst: &Inst) -> Option<Self> {
        let zero = Reg(0);
        let (tag, result, x, y, z) = match *inst {
            Bin(r, op, x, y) => (op.bootstrap_tag(), r as u64, x, y, zero),
            Copy(r, x) => (36, r as u64, x, zero, zero),
            Push(ptr, x, stride) => (40, stride, ptr, x, zero),
            Pop(r, ptr, stride, _) => (41, r as u64, ptr, zero, Imm(stride)),
            Guard(Gt, x, y, _) => (42, 0, x, y, zero),
            Call(dst, ref name, ref args) => match (dst, name.as_str(), args.as_slice()) {
                (Some(r), "vx_word_get", &[ptr, i]) => (43, r as u64, ptr, i, zero),
                (Some(r), "vx_dict_key", &[ptr, i]) => (44, r as u64, ptr, i, zero),
                (None, "vx_dict_set", &[ptr, key, value]) => (45, 0, ptr, key, value),
                (None, "vx_release", &[key]) => (46, 0, key, zero, zero),
                _ => return None,
            },
            _ => return None,
        };
        let mut row = [tag, result, 0, 0, 0];
        for (i, operand) in [x, y, z].into_iter().enumerate() {
            row[2 + i] = match operand {
                Reg(r) => r as u64,
                Imm(n) => {
                    row[0] |= 256 << i;
                    n
                }
            };
        }
        Some(Self(row))
    }

    fn arg(&self, n: usize) -> Val {
        let value = self.0[2 + n];
        if self.0[0] & (256 << n) == 0 {
            Reg(value as R)
        } else {
            Imm(value)
        }
    }
}

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_map_range")]
    fn vela_map_range(rows: *const Row, words: usize, index: R, start: R, stop: R) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_vector_range")]
    fn vela_vector_range(rows: *const Row, words: usize, index: R) -> u64;
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_reserve_append")]
    fn vela_reserve_append(rows: *const Row, words: usize, index: R) -> usize;
}

// A map and a vector traversal have distinct sites in the lowering order.
fn map_range(ops: &[Inst], index: R, start: Val, stop: Val) -> Option<Inst> {
    let mut rows = [Row::default(); 4];
    for (row, op) in rows.get_mut(..ops.len())?.iter_mut().zip(ops) {
        *row = Row::encode(op)?;
    }
    let register = |v| if let Reg(r) = v { r } else { R::MAX };
    // SAFETY: the initialized prefix spans ops.len() five-word rows. Vela
    // borrows the slice only for this call and does not retain its address.
    let plan = unsafe {
        vela_map_range(
            rows.as_ptr(),
            ops.len() * 5,
            index,
            register(start),
            register(stop),
        )
    };
    match u8::try_from(plan).expect("invalid map plan") {
        0 => None,
        b'S' => {
            let dst = rows[1].0[1] as R;
            Some(Call(
                Some(dst),
                "vx_word_sum".into(),
                vec![rows[0].arg(0), start, stop, Reg(dst)],
            ))
        }
        b'K' => Some(Call(
            None,
            "vx_dict_index_range".into(),
            vec![rows[2].arg(0), rows[0].arg(0), start, stop],
        )),
        _ => unreachable!("invalid map plan"),
    }
}

pub fn word_sum(ops: &[Inst], index: R, start: Val, stop: Val) -> Option<Inst> {
    if ops.len() != 2 {
        return None;
    }
    map_range(ops, index, start, stop)
}

pub fn index_range(ops: &[Inst], index: R, start: Val, stop: Val) -> Option<Inst> {
    if ops.len() != 4 {
        return None;
    }
    map_range(ops, index, start, stop)
}

pub fn vector_range(ops: &[Inst], index: R, start: Val, stop: Val) -> Option<Inst> {
    let mut rows = [Row::default(); 5];
    let input = rows.get_mut(..ops.len())?;
    for (row, op) in input.iter_mut().zip(ops) {
        *row = Row::encode(op)?;
    }
    let tail = input.last()?;
    // SAFETY: the slice has exactly five initialized words per instruction.
    let plan = unsafe { vela_vector_range(input.as_ptr(), input.len() * 5, index) };
    let ptr = tail.arg(0);
    let op = u8::try_from(plan).expect("invalid vector plan");
    Some(match op {
        0 => return None,
        b'I' | b'M' => {
            let mask = if op == b'I' {
                Imm(u64::MAX)
            } else {
                input[0].arg(1)
            };
            Call(
                None,
                "vx_vector_append_range".into(),
                vec![ptr, Imm(tail.0[1]), start, stop, mask],
            )
        }
        b'X' => Call(
            None,
            "vx_vector_xor_range".into(),
            vec![ptr, start, stop, input[0].arg(1), input[1].arg(0)],
        ),
        b'L' | b'R' => {
            let bias = input[2].arg(usize::from(op == b'R'));
            Call(
                None,
                "vx_vector_byte_range".into(),
                vec![ptr, start, stop, input[0].arg(0), input[1].arg(1), bias],
            )
        }
        b'D' => {
            let dst = tail.0[1] as R;
            Call(
                Some(dst),
                "vx_vector_drain_sum".into(),
                vec![input[0].arg(0), input[0].arg(2), start, stop, Reg(dst)],
            )
        }
        _ => unreachable!("invalid vector plan"),
    })
}

pub(super) fn reserve_prefix(ops: &[Inst], index: R) -> Option<usize> {
    let rows = ops.iter().map(Row::encode).collect::<Option<Vec<_>>>()?;
    // SAFETY: the rows are contiguous and immutable for the duration of the call.
    let remove = unsafe { vela_reserve_append(rows.as_ptr(), rows.len() * 5, index) };
    match remove {
        0 => None,
        1 | 2 => Some(ops.len() - remove),
        _ => unreachable!("invalid reservation plan"),
    }
}
