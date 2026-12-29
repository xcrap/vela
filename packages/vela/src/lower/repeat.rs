use super::*;

impl Ctx<'_> {
    // A literal push has no side effects other than growing the vector.
    // If its sole observer is an exact length test, materialize a run up to
    // the first possible observation. The original checked test and body run
    // with the last appended index. They may change the vector or the bound.
    pub(super) fn repeat_push(
        &mut self,
        body: Block<'_>,
        ops: &[Inst],
        index: R,
        stop: Val,
    ) -> Option<(Inst, Val, usize)> {
        let (first, rest) = body.split_first()?;
        let S::Eval(call) = first.node() else {
            return None;
        };
        let E::Call("push", args) = call.node() else {
            return None;
        };
        let [(true, target), (false, text)] = args.exact()? else {
            return None;
        };
        let (E::Var(id), E::Str(s)) = (target.node(), text.node()) else {
            return None;
        };
        if s.is_empty() {
            return None;
        }
        let Binding::Vector(Ty::ByteVector, ptr, true) = *self.vars.get(id)? else {
            return None;
        };
        let (limit, skip) = if rest.is_empty() {
            (0, ops.len())
        } else {
            let [only] = rest.exact()?;
            let S::If(test, _, no) = only.node() else {
                return None;
            };
            let E::Binary(op, lhs, rhs) = test.node() else {
                return None;
            };
            if !no.is_empty() || op.as_str() != "==" {
                return None;
            }
            let (E::Len(target), E::Num(n)) = (lhs.node(), rhs.node()) else {
                return None;
            };
            if target != id {
                return None;
            }
            let Mark(end) = ops.last()? else { return None };
            let guard = ops.windows(2).position(|pair| {
                matches!(pair, [LoadWord(r, p, Imm(1)), Branch(Ne, Reg(x), Imm(k), l)]
                    if p == &ptr && r == x && *k == n && l == end)
            })?;
            (n, guard)
        };
        let bound = self.reg();
        self.code.push(Copy(bound, stop));
        let literal = self.reg();
        self.code.push(Literal(literal, s.to_string()));
        let call = Call(
            Some(index),
            "vx_vector_repeat".into(),
            vec![ptr, Reg(literal), Reg(index), Reg(bound), Imm(limit)],
        );
        Some((call, Reg(bound), skip))
    }
}
