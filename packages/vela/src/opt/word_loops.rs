use super::*;

#[cfg(not(vela_bootstrap))]
fn zip_helper(ops: &[Inst], index: R) -> Option<&'static str> {
    let [Guard(Ge, i, out_len, _), Guard(Ge, j, a_len, _), LoadWord(x, a, k), Guard(Ge, l, b_len, _), LoadWord(y, b, m), Bin(t, op, Reg(u), Reg(v)), StoreWord(out, n, Reg(w))] =
        *ops
    else {
        return None;
    };
    if [i, j, k, l, m, n] != [Reg(index); 6]
        || x <= index
        || y <= index
        || t <= index
        || (x, y, t) != (u, v, w)
        || [out, a, b, out_len, a_len, b_len]
            .iter()
            .any(|r| !matches!(r, Reg(id) if *id < index))
    {
        return None;
    }
    Some(match op {
        And => "vx_words_and",
        Or => "vx_words_or",
        Xor => "vx_words_xor",
        Add => "vx_words_add",
        Sub => "vx_words_sub",
        _ => return None,
    })
}

#[cfg(vela_bootstrap)]
use super::bulk_stage::zip_helper;

// A pure pairwise operation writes exactly out[0..stop]. Preserve the checked
// loop on short input, including its partial writes and original trap order.
pub fn word_zip(ops: &[Inst], index: R, stop: Val, slow: Label, end: Label) -> Option<Vec<Inst>> {
    let symbol = zip_helper(ops, index)?;
    let [Guard(_, _, out_len, _), Guard(_, _, a_len, _), LoadWord(_, a, _), Guard(_, _, b_len, _), LoadWord(_, b, _), _, StoreWord(out, _, _)] = *ops else {
        unreachable!("invalid pairwise operation")
    };
    Some(vec![
        Branch(Gt, stop, out_len, slow),
        Branch(Gt, stop, a_len, slow),
        Branch(Gt, stop, b_len, slow),
        Call(None, symbol.into(), vec![out, a, b, stop]),
        Jump(end),
        Mark(slow),
    ])
}

// A row is addressed as i * stride + field. If stop <= len / stride,
// every accessed field fits without wrapping. Otherwise the checked loop
// still executes in source order. Never speculate a trap or a load.
pub fn rows(
    ops: &[Inst],
    index: R,
    start: Val,
    stop: Val,
    end: Label,
    regs: &mut usize,
    labels: &mut usize,
) -> Option<Vec<Inst>> {
    let [Bin(row, Mul, Reg(i), Imm(stride @ 2..=256)), rest @ ..] = ops else {
        return None;
    };
    if *i != index || *row <= index || rest.len() > 96 {
        return None;
    }
    let stride = *stride;
    let mut fields = BTreeMap::from([(*row, 0)]);
    let mut definitions = BTreeSet::new();
    let mut marks = BTreeMap::new();
    let mut next = *labels;
    for (pos, inst) in rest.iter().enumerate() {
        match *inst {
            Bin(r, Add, Reg(j), Imm(k)) if j == *row && k < stride && r > index => {
                if fields.insert(r, k).is_some() {
                    return None;
                }
                definitions.insert(pos);
            }
            Mark(label) => {
                marks.insert(label, fresh(&mut next));
            }
            _ => {}
        }
    }
    // Duplicate only local temporaries. Outer accumulators keep their homes.
    // Index and field registers must have no other reads or assignments.
    let mut slots = *regs;
    let cursor = fresh(&mut slots);
    let mut locals = BTreeMap::new();
    let mut remap = |r: R| {
        if r == index || fields.contains_key(&r) {
            return None;
        }
        Some(if r < index {
            r
        } else {
            *locals.entry(r).or_insert_with(|| fresh(&mut slots))
        })
    };
    let mut val = |v| match v {
        Reg(r) => remap(r).map(Reg),
        Imm(_) => Some(v),
    };
    let mut addresses = BTreeSet::new();
    let mut lengths = BTreeSet::new();
    let mut body = Vec::new();
    let mut accesses = 0;
    for (pos, inst) in rest.iter().enumerate() {
        if definitions.contains(&pos) {
            continue;
        }
        let mut dst = |r| {
            if let Reg(s) = val(Reg(r))? {
                Some(s)
            } else {
                None
            }
        };
        let inst = match *inst {
            Guard(Ge, Reg(j), Reg(len), Fault { why: "array index out of bounds", .. })
                if fields.contains_key(&j) && len < index =>
            {
                lengths.insert(len);
                continue;
            }
            Guard(op, a, b, why) => Guard(op, val(a)?, val(b)?, why),
            LoadWord(r, Reg(base), Reg(j)) if base < index => {
                addresses.insert(base);
                accesses += 1;
                LoadWord(dst(r)?, Reg(cursor), Imm(*fields.get(&j)?))
            }
            StoreWord(Reg(base), Reg(j), v) if base < index => {
                addresses.insert(base);
                accesses += 1;
                StoreWord(Reg(cursor), Imm(*fields.get(&j)?), val(v)?)
            }
            Bin(r, op, a, b) => Bin(dst(r)?, op, val(a)?, val(b)?),
            FloatBin(r, op, a, b) => FloatBin(dst(r)?, op, val(a)?, val(b)?),
            Sqrt(r, a) => Sqrt(dst(r)?, val(a)?),
            Copy(r, a) => Copy(dst(r)?, val(a)?),
            Mark(l) => Mark(marks[&l]),
            Branch(op, a, b, l) => Branch(op, val(a)?, val(b)?, *marks.get(&l)?),
            _ => return None,
        };
        body.push(inst);
    }
    if addresses.len() != 1 || lengths.len() != 1 || accesses < 4 {
        return None;
    }
    let base = Reg(*addresses.first()?);
    let len = Reg(*lengths.first()?);
    let slow = fresh(&mut next);
    let top = fresh(&mut next);
    let count = fresh(&mut slots);
    let bytes = stride * 8;
    let mut out = vec![];
    if let Imm(n) = stop {
        out.push(Branch(Lt, len, Imm(n.checked_mul(stride)?), slow));
    } else {
        out.push(Bin(count, Div, len, Imm(stride)));
        out.push(Branch(Gt, stop, Reg(count), slow));
    }
    if start == Imm(0) {
        out.push(Copy(cursor, base));
        out.push(Copy(count, stop));
    } else {
        out.push(Madd(cursor, start, Imm(bytes), base));
        out.push(Bin(count, Sub, stop, start));
    }
    // Never vectorize a loop carrying a scalar between rows. Remapped
    // temporaries start at the incoming register count and are private.
    if stride <= 4 && body.len() <= 64 {
        let mut private = true;
        for op in &body {
            op.visit(|r| private &= r >= *regs);
        }
        if private {
            out.push(PackedRows(cursor, count, stride, body.clone(), end));
        }
    }
    out.push(Mark(top));
    out.extend(body);
    out.push(Bin(cursor, Add, Reg(cursor), Imm(bytes)));
    out.push(Bin(count, Sub, Reg(count), Imm(1)));
    out.push(Branch(Ne, Reg(count), Imm(0), top));
    out.push(Jump(end));
    out.push(Mark(slow));
    *regs = slots;
    *labels = next;
    Some(out)
}

// Interchange the outer repetition with pairs of independent rows. The
// packed prefix already proves all temporaries private. Require the entire
// outer body to be just this traversal (including its original fallback).
// For dynamic row counts, match the preflight emitted by rows above. Bounds
// and address must all be loop-invariant and precede the outer induction.
pub fn sweep(ops: &[Inst], index: R, steps: Val, end: Label) -> Option<Inst> {
    let [Branch(Ge, Imm(0), rows, done), Bin(capacity, Div, len, Imm(stride)), Branch(Gt, limit, Reg(cap), _), Copy(dst, base), Copy(counter, size), PackedRows(cursor, count, fields, body, exit), .., Mark(last)] =
        ops
    else {
        return None;
    };
    if done != exit
        || done != last
        || rows != limit
        || rows != size
        || capacity != cap
        || cursor != dst
        || count != counter
        || stride != fields
        || ![base, len, rows]
            .iter()
            .all(|v| matches!(v, Reg(r) if *r < index))
    {
        return None;
    }
    Some(SweepRows {
        base: *base,
        len: *len,
        rows: *rows,
        steps,
        fields: *fields,
        cursor: *cursor,
        body: body.clone(),
        end,
    })
}
