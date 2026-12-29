// Expose only copies and integer operations. The Vela planner resolves every
// operand and decides which incoming registers need conditional updates.
use super::*;

extern "C" {
    #[cfg_attr(target_os = "linux", link_name = "vx_user.vela_select_arms")]
    fn vela_select_arms(
        steps: *const u64,
        words: usize,
        split: usize,
        limit: R,
        next: R,
        plan: *mut u64,
        capacity: usize,
    ) -> usize;
}

pub fn select_diamond(
    code: &mut Vec<Inst>,
    branch: usize,
    split: usize,
    limit: R,
    regs: &mut usize,
) -> bool {
    let Some(&Branch(op, x, y, _)) = code.get(branch) else {
        return false;
    };
    if code.len() - branch > 18 || split < branch + 2 || split >= code.len() {
        return false;
    }
    // A branch, a jump and a label leave up to 15 operations. Keep literal
    // bits, including the high bit, in a side table instead of tagging them.
    let mut steps = [0; 4 * 15];
    let mut literals = [0; 2 * 15];
    let first = &code[branch + 1..split - 1];
    let second = &code[split + 1..];
    let n = first.len() + second.len();
    let mut literal = 0;
    let mut encode = |v| match v {
        Reg(r) => r as u64,
        Imm(k) => {
            literals[literal] = k;
            literal += 1;
            !(literal as u64 - 1)
        }
    };
    for (row, inst) in steps.chunks_exact_mut(4).zip(first.iter().chain(second)) {
        let record = match *inst {
            Copy(d, a) => [b'C' as u64, d as u64, encode(a), 0],
            Bin(d, _, a, b) => [b'B' as u64, d as u64, encode(a), encode(b)],
            _ => return false,
        };
        row.copy_from_slice(&record);
    }
    let mut plan = [0; 7 * 15];
    // SAFETY: disjoint fixed arrays, valid for the duration of this call.
    let count = unsafe {
        vela_select_arms(
            steps.as_ptr(),
            n * 4,
            first.len(),
            limit,
            *regs,
            plan.as_mut_ptr(),
            plan.len(),
        )
    };
    if count == usize::MAX {
        return false;
    }
    assert!(count <= n);
    let resolve = |v: u64| {
        if v >> 63 == 0 {
            Reg(v as R)
        } else {
            Imm(literals[!v as usize])
        }
    };
    let mut output = Vec::with_capacity(n + count * 2);
    let mut next = *regs;
    for (inst, row) in first.iter().chain(second).zip(plan.chunks_exact(3)) {
        if let Bin(_, operation, ..) = *inst {
            assert_eq!(row[0] as R, next);
            output.push(Bin(
                fresh(&mut next),
                operation,
                resolve(row[1]),
                resolve(row[2]),
            ));
        }
    }
    let selections = plan[3 * n..3 * n + 4 * count].chunks_exact(4);
    for row in selections.clone() {
        assert_eq!(row[1] as R, next);
        output.push(Select(
            fresh(&mut next),
            op.invert(),
            x,
            y,
            resolve(row[2]),
            resolve(row[3]),
        ));
    }
    for row in selections {
        output.push(Copy(row[0] as R, Reg(row[1] as R)));
    }
    *regs = next;
    code.truncate(branch);
    code.extend(output);
    true
}
