use super::*;

// Inline arithmetic leaves across module boundaries. Only speculate pure,
// non-trapping operations. The rule is identical for local and imported calls.
fn plain(e: &Expr) -> bool {
    match &e.1 {
        E::Num(_) | E::Bool(_) | E::Var(_) => true,
        E::Unary(_, a) => plain(a),
        E::Binary(op, a, b) => {
            !matches!(op.as_str(), "&&" | "||")
                && (!matches!(op.as_str(), "/" | "%") || matches!(b.1, E::Num(1..)))
                && plain(a)
                && plain(b)
        }
        _ => false,
    }
}
impl Ctx<'_> {
    pub(super) fn inline_leaf(&mut self, f: &Func, args: &[Val]) -> Res<Option<Val>> {
        if !matches!(f.ret, Ty::Bool | Ty::U64)
            || f.params.iter().any(|a| !matches!(a.ty, Ty::U64 | Ty::Bool))
        {
            return Ok(None);
        }
        // Pure local bindings can stay in virtual registers. Require fresh
        // names so mutating a parameter never writes through a caller alias.
        let mut body = f.body.as_slice();
        let mut locals = Vec::new();
        while let [Stmt(_, S::Assign(name, expr)), rest @ ..] = body {
            if locals.len() >= 3
                || !plain(expr)
                || f.params.iter().any(|p| p.name == *name)
                || locals.iter().any(|(local, _)| local == &name)
            {
                return Ok(None);
            }
            locals.push((name, expr));
            body = rest;
        }
        let (yes, branch) = match body {
            [Stmt(_, S::Return(Some(a)))] if plain(a) => (a, None),
            [Stmt(_, S::If(test, yes, no)), Stmt(_, S::Return(Some(b)))]
                if no.is_empty() && plain(test) && plain(b) =>
            {
                let [Stmt(_, S::Return(Some(a)))] = yes.as_slice() else {
                    return Ok(None);
                };
                if !plain(a) {
                    return Ok(None);
                }
                (a, Some((test, b)))
            }
            _ => return Ok(None),
        };
        let outer = std::mem::take(&mut self.vars);
        for (p, &a) in f.params.iter().zip(args) {
            let r = match a {
                Reg(r) => r,
                Imm(_) => {
                    let r = self.reg();
                    self.code.push(Copy(r, a));
                    r
                }
            };
            self.vars
                .insert(p.name.clone(), Binding::Scalar(p.ty.clone(), r, false));
        }
        for (name, expr) in locals {
            let (ty, value) = self.expr(expr)?;
            let r = match value {
                Reg(r) => r,
                Imm(_) => {
                    let r = self.reg();
                    self.code.push(Copy(r, value));
                    r
                }
            };
            self.vars
                .insert(name.clone(), Binding::Scalar(ty, r, false));
        }
        let v = if let Some((test, no)) = branch {
            let c = self.value(test, Ty::Bool)?;
            let a = self.value(yes, f.ret.clone())?;
            let b = self.value(no, f.ret.clone())?;
            let r = self.reg();
            self.code.push(Select(r, Ne, c, Imm(0), a, b));
            Reg(r)
        } else {
            self.value(yes, f.ret.clone())?
        };
        self.vars = outer;
        Ok(Some(v))
    }
}
