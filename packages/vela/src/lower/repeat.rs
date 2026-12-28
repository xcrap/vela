use super::*;

impl Ctx<'_> {
    // A literal push has no side effects other than growing the vector.
    // If its sole observer is an exact length test, materialize a run up to
    // the first possible observation. The original checked test and body run
    // with the last appended index. They may change the vector or the bound.
    pub(super) fn repeat_push(
        &mut self,
        body: &[Stmt],
        ops: &[Inst],
        index: R,
        stop: Val,
    ) -> Option<(Inst, Val, usize)> {
        let [Stmt(_, S::Eval(Expr(_, E::Call(name, args)))), rest @ ..] = body else {
            return None;
        };
        let [(true, Expr(_, E::Var(id))), (false, Expr(_, E::Str(s)))] = args.as_slice() else {
            return None;
        };
        if name != "push" || s.is_empty() {
            return None;
        }
        let Binding::Vector(Ty::ByteVector, ptr, true) = *self.vars.get(id)? else {
            return None;
        };
        let (limit, skip) = match rest {
            [] => (0, ops.len()),
            [Stmt(_, S::If(Expr(_, E::Binary(op, lhs, rhs)), _, no))]
                if no.is_empty() && op == "==" =>
            {
                let (E::Len(target), E::Num(n)) = (&lhs.1, &rhs.1) else {
                    return None;
                };
                if target != id {
                    return None;
                }
                let Mark(end) = ops.last()? else { return None };
                let guard = ops.windows(2).position(|pair| {
                    matches!(pair, [LoadWord(r, p, Imm(1)), Branch(Ne, Reg(x), Imm(k), l)]
                        if p == &ptr && r == x && k == n && l == end)
                })?;
                (*n, guard)
            }
            _ => return None,
        };
        let bound = self.reg();
        self.code.push(Copy(bound, stop));
        let literal = self.reg();
        self.code.push(Literal(literal, s.clone()));
        let call = Call(
            Some(index),
            "vx_vector_repeat".into(),
            vec![ptr, Reg(literal), Reg(index), Reg(bound), Imm(limit)],
        );
        Some((call, Reg(bound), skip))
    }
}
