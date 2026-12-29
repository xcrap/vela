//! Batch pure parity-controlled recurrences in small counted loops.
//! The low bits choose the path. On each path the remaining high bits
//! enter only through an affine expression. The scalar loop handles any
//! possible wrap, short suffix or side effect outside the matched step.
use super::*;

struct Table {
    bits: u32,
    limit: u64,
    rows: String,
}

fn table(bits: u32, factor: u64, bias: u64, guard: Option<u64>) -> Option<Table> {
    let width = 1u64 << bits;
    let mut limit = u64::MAX / width;
    let mut rows = String::new();
    for low in 0..width {
        // With state = high * width + low, each successive state is
        // high * scale + offset. While scale is even we know its parity.
        // An odd update is always followed by an even state.
        let (mut scale, mut offset) = (width, low);
        let mut steps = 0;
        while scale & 1 == 0 {
            // The first step has already passed the test. Stop before a
            // subsequent step if *any* high part might take the other arm.
            if steps > 0 && guard.is_some_and(|g| g >= offset && (g - offset) % scale == 0) {
                break;
            }
            if offset & 1 == 0 {
                scale /= 2;
                offset /= 2;
            } else {
                scale = scale.checked_mul(factor)?;
                offset = offset.checked_mul(factor)?.checked_add(bias)?;
                // Check every intermediate, including the value just
                // before each shift. Modular wrapping needs the scalar path.
                limit = limit.min((u64::MAX - offset) / scale);
            }
            steps += 1;
        }
        // Keep the table to at most 64 eight-byte records. The original
        // loop latch will still advance the counter by one.
        if scale > u32::MAX as u64 || offset > u16::MAX as u64 {
            return None;
        }
        writeln!(rows, "{{{scale}U,{offset}, {}}},", steps - 1).unwrap();
    }
    Some(Table { bits, limit, rows })
}

// Emit a fast arm followed by an open scalar fallback. Only the matched
// four instructions are replaced. All original labels remain available.
pub(super) fn batch(
    unit: &mut Unit<'_>,
    f: &Function,
    code: &[Inst],
    state: R,
    factor: u64,
    bias: u64,
) -> Option<()> {
    if factor & 1 == 0 || bias & 1 == 0 {
        return None;
    }
    let tail = match &code[4..] {
        [Mark(_), tail @ ..] => tail,
        tail => tail,
    };
    let (cursor, head, up_to) = match *tail {
        [Bin(i, Add, Reg(j), Imm(1)), Branch(Lt, Reg(k), stop, head), ..]
            if i == j && i == k && stop != Reg(i) && stop != Reg(state) =>
        {
            (i, head, Some(stop))
        }
        [Bin(i, Sub, Reg(j), Imm(1)), Branch(Ne, Reg(k), Imm(0), head), ..]
            if i == j && i == k =>
        {
            (i, head, None)
        }
        _ => return None,
    };
    if cursor == state {
        return None;
    }
    // A back edge must enter the step directly, or jump straight to
    // it after one equality exception. The skipped arm can have arbitrary
    // effects, so no batch is allowed to cross an exception.
    let before = &f.code[..f.code.len() - code.len()];
    let at = before.iter().rposition(|op| matches!(op, Mark(l) if *l == head))?;
    let guard = match before[at..] {
        [Mark(_)] => None,
        [Mark(_), Branch(Ne, Reg(x), Imm(g), to), .., Mark(step)] if x == state && to == step => Some(g),
        _ => return None,
    };
    let Table { bits, limit, rows } = (4..=6).rev().find_map(|b| table(b, factor, bias, guard))?;
    let trips = bits * 2;
    let enough = if let Some(stop) = up_to {
        let n = val(stop);
        format!("r{cursor} < {n} && {n} - r{cursor} >= {trips}")
    } else {
        format!("r{cursor} >= {trips}")
    };
    let advance = if up_to.is_some() { "+=" } else { "-=" };
    line!(unit, "if ((r{state} >> {bits}) <= {limit}UL && {enough}) {{");
    line!(unit, "static const struct {{ uint32_t m; uint16_t b; uint8_t extra; }} parity[] = {{{rows}}};");
    line!(unit, "W low = r{state} & {}UL;", (1u64 << bits) - 1);
    line!(unit, "r{state} = (r{state} >> {bits}) * parity[low].m + parity[low].b;");
    line!(unit, "r{cursor} {advance} parity[low].extra;");
    line!(unit, "}} else {{");
    Some(())
}
