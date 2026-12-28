// Independent reference for the checked Vela recurrence planner.
use super::*;

pub(super) fn plan(body: &[Inst], limit: R) -> Option<Affine> {
    if body.is_empty() || body.len() > 20 {
        return None;
    }
    let mut state = BTreeSet::new();
    for ins in body {
        ins.visit(|r| {
            if r < limit {
                state.insert(r);
            }
        })
    }
    if state.is_empty() || state.len() > 3 {
        return None;
    }
    let dim = state.len() + 1;
    let mut forms = BTreeMap::new();
    for (i, &r) in state.iter().enumerate() {
        let mut v = vec![0u64; dim];
        v[i] = 1;
        forms.insert(r, v);
    }
    let mut changed = BTreeSet::new();
    for ins in body {
        let form = |v| match v {
            Reg(r) => forms.get(&r).cloned(),
            Imm(n) => {
                let mut f = vec![0; dim];
                f[dim - 1] = n;
                Some(f)
            }
        };
        let (r, f) = match *ins {
            Copy(d, a) => (d, form(a)?),
            Bin(d, o @ (Add | Sub), a, b) => {
                let (a, b) = (form(a)?, form(b)?);
                (d, a.into_iter().zip(b).map(|(x, y)| o.fold(x, y)).collect())
            }
            Bin(d, Mul, a, Imm(k)) | Bin(d, Mul, Imm(k), a) => {
                let f = form(a)?;
                (d, f.into_iter().map(|x| x.wrapping_mul(k)).collect())
            }
            _ => return None,
        };
        forms.insert(r, f);
        if r < limit {
            changed.insert(r);
        }
    }
    if changed.is_empty() {
        return None;
    }
    let mut m: Vec<_> = state.iter().map(|r| forms[r].clone()).collect();
    let mut one = vec![0; dim];
    one[dim - 1] = 1;
    m.push(one);
    for _ in 0..6 {
        let mut square = vec![vec![0u64; dim]; dim];
        for i in 0..dim {
            for j in 0..dim {
                for k in 0..dim {
                    square[i][j] = square[i][j].wrapping_add(m[i][k].wrapping_mul(m[k][j]));
                }
            }
        }
        m = square;
    }
    let mut plan = Affine {
        len: state.len(),
        state: [0; 3],
        written: 0,
        rows: [[0; 4]; 3],
    };
    for (i, &r) in state.iter().enumerate() {
        plan.state[i] = r;
        plan.rows[i][..dim].copy_from_slice(&m[i]);
        if changed.contains(&r) {
            plan.written |= 1 << i;
        }
    }
    Some(plan)
}
